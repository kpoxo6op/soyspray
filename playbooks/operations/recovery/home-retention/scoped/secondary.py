"""Verify a fresh source offer and reconcile the exclusive local receiver. Source hosts keep read-only maintenance access."""

import argparse
import fcntl
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import authority
import handoff as ch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import paired  # noqa: E402
import policy  # noqa: E402

NODE = "s3:https://192.168.20.10:9447/node-backup-home-pilot/node"
ROOT = Path("/var/lib/soyspray-secondary-maintenance")


class NodeRestic(paired.Local):
    def __init__(self, folder, lane):
        self.folder = folder
        self.repo = NODE
        values = {
            "id": lane.creds["AWS_ACCESS_KEY_ID"],
            "key": lane.creds["AWS_SECRET_ACCESS_KEY"],
            "ca.pem": lane.creds["ca.crt"],
            "password": lane.shared.derive(lane.shared.seed(), "restic-password").hex(),
        }
        for k, v in values.items():
            (folder / k).write_text(v)


def node(local, offer, partial, write):
    path = ROOT / "node-repository.json"
    before = offer["rows"]
    deleting = {before[t]["snapshot"] for t in offer["drop"]}
    known = {v["snapshot"]: k for k, v in before.items()}
    cfg = json.loads(local.call("cat", "config"))
    ch.need(
        cfg["version"] == 2 and re.fullmatch(r"[0-9a-f]{64}", cfg["id"]),
        "Foreign Restic repository",
    )

    def read():
        return json.loads(local.call("snapshots", "--json"))

    rows = read()
    ids = set()
    for r in rows:
        # The native node exporter snapshots precisely its staged application roots and manifest.
        paths = [Path(x) for x in r["paths"]]
        ch.need(
            r["hostname"] == "soyspray-node-0"
            and r["tags"] == ["node-local"]
            and len(paths) == 3
            and len({x.parent for x in paths}) == 1
            and {x.name for x in paths}
            == {"jellyfin", "books", "content-manifest.json"}
            and re.fullmatch("[0-9a-f]{64}", r["id"])
            and r["id"] not in ids,
            "Unrecognized Restic snapshot",
        )
        ids.add(r["id"])
    if not path.exists():
        extra = ids - set(known)
        ch.need(
            not offer["drop"] and len(extra) <= 2 and set(known) <= ids,
            "Refusing registration after expiry or unknown seed count",
        )
        ch.atomic(path, {"id": cfg["id"], "seeds": sorted(extra)})
    register = json.loads(ch.private(path))
    seeds = set(register["seeds"])
    ch.need(
        cfg["id"] == register["id"]
        and (set(known) | seeds) - ids <= {before[t]["snapshot"] for t in partial}
        and (bool(partial) or ids <= set(known) | seeds)
        and not seeds & deleting,
        "Unregistered or missing snapshot",
    )
    if write and deleting:
        local.call("check")
        for sid in sorted(deleting & ids):
            local.call("forget", sid, unlocked=False)
        ch.need(
            {r["id"] for r in read()} == ids - deleting,
            "Unexpected retained snapshot set",
        )
        local.call("prune", "--dry-run", "--max-repack-size", "64M", unlocked=False)
        local.call("prune", "--max-repack-size", "64M", unlocked=False)
        local.call("check")
    return {
        "verified": len(ids),
        "seeds": len(seeds),
        "planned": len(deleting),
        "missing": [k for k in partial if before[k]["snapshot"] not in ids],
    }


def couch(folder, lane, offer, partial, write):
    sys.path.append("/opt/soyspray-cnpg-home")
    from pilot import BARMAN_IMAGE

    (folder / "credentials").write_text(
        "[default]\naws_access_key_id="
        + lane.creds["AWS_ACCESS_KEY_ID"]
        + "\naws_secret_access_key="
        + lane.creds["AWS_SECRET_ACCESS_KEY"]
        + "\n"
    )
    (folder / "ca.pem").write_text(lane.creds["ca.crt"])
    data = {
        "rows": offer["rows"],
        "drop": offer["drop"],
        "partial": partial,
        "apply": write,
    }
    cp = subprocess.run(
        [
            "/usr/local/bin/nerdctl",
            "--namespace",
            "k8s.io",
            "run",
            "-i",
            "--rm",
            "--pull=never",
            "--net=host",
            "--read-only",
            "--user=0:0",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--memory=384m",
            "--memory-swap=384m",
            "--pids-limit=48",
            "--ulimit",
            "core=0:0",
            "--log-driver=none",
            "--volume",
            str(folder) + ":/keys:ro",
            "--volume",
            str(HERE / "couch_objects.py") + ":/handler.py:ro",
            "--env",
            "AWS_SHARED_CREDENTIALS_FILE=/keys/credentials",
            "--env",
            "AWS_EC2_METADATA_DISABLED=true",
            "--entrypoint",
            "python3",
            BARMAN_IMAGE,
            "-IB",
            "/handler.py",
        ],
        input=ch.encode(data),
        capture_output=True,
        timeout=480,
    )
    ch.need(cp.returncode == 0, "Scoped CouchDB catalog verification failed")
    return json.loads(cp.stdout)


def run(which, action, now):
    lane = authority.Lane(which)
    lane.live()
    working_mib = 2816 + 64 if which == "node" else 80
    lane.storage(lane.shared.SIZE // 5 + working_mib * 1024**2)
    offer = ch.record(which, "offer")
    ack = ch.record(which, "receipt")
    ch.need(
        offer
        and offer["id"] == ch.offer_id(offer)
        and offer["lane"] == which
        and offer["cluster"]
        == ch.k("get", "namespace", "kube-system", "-o", "json")["metadata"]["uid"]
        and offer["schema"] == 1,
        "Invalid source offer",
    )
    pending = ROOT / (which + "-pending.json")
    old = json.loads(ch.private(pending)) if pending.exists() else {}
    if old and old["id"] == ack.get("id") and action == "apply":
        ch.remove(pending, ch.digest(ch.private(pending)))
        old = {}
    if ack.get("id") == offer["id"]:
        return {"status": "accepted", "source": which}
    ch.need(not old or old["id"] == offer["id"], "Unresolved prior transaction")
    if not old and not 0 <= now - offer["at"] <= 2700:
        if action == "apply" and offer["drop"]:
            ch.record(which, "receipt", {"id": offer["id"], "removed": [], "at": now})
        return {"status": "awaiting-fresh-source", "source": which}
    rows = offer["rows"]
    daily = {
        k: v for k, v in rows.items() if re.fullmatch("daily-" + which + r"-\d{8}", k)
    }
    halves = {
        k: v
        for k, v in rows.items()
        if which == "obsidian" and re.fullmatch(r"half-\d{12}", k)
    }
    ch.need(
        len(daily) + len(halves) == len(rows)
        and len(daily) <= 80
        and len(halves) <= 1536,
        "Unexpected source registry",
    )
    d, _ = policy.select(ch.receipt_times(daily), offer["at"])
    h, _ = policy.select(ch.receipt_times(halves), offer["at"], True)
    hk = {x.key for x in h}
    parents = {v["base"] for k, v in halves.items() if k not in hk}
    expected = hk | {x.key for x in d if x.key not in parents}
    ch.need(
        set(offer["drop"]) == expected, "Source and receiver retention decisions differ"
    )
    partial = offer["drop"] if old else []
    if action == "apply" and expected and not old:
        ch.atomic(pending, {"id": offer["id"]})
    with tempfile.TemporaryDirectory(
        dir="/dev/shm", prefix="soyspray-scoped-maintenance-"
    ) as tmp:
        path = Path(tmp)
        if which == "node":
            info = node(
                NodeRestic(path, lane), offer, partial, action == "apply" and not old
            )
        else:
            info = couch(path, lane, offer, partial, action == "apply" and not old)
            if action == "apply" and expected and not old:
                verified = couch(path, lane, offer, offer["drop"], False)
                ch.need(
                    set(verified["missing"]) == expected,
                    "CouchDB retirement result differs",
                )
    removed = set(info.pop("missing", [])) if old else expected
    if action == "apply":
        if expected:
            ch.record(
                which,
                "receipt",
                {"id": offer["id"], "removed": sorted(removed), "at": now},
            )
        if pending.exists():
            ch.remove(pending, ch.digest(ch.private(pending)))
        sys.path.insert(0, "/opt/soyspray-durable-home-proof")
        # The Barman client in the Couch path has a different module called pilot.
        from importlib.util import module_from_spec, spec_from_file_location

        spec = spec_from_file_location(
            "local_lease_transport", "/opt/soyspray-durable-home-proof/pilot.py"
        )
        mod = module_from_spec(spec)
        spec.loader.exec_module(mod)
        import watch

        watch.lease(
            mod.Api(), which + "-archive", "retention", datetime.now(timezone.utc)
        )
    return {"source": which, **info}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["plan", "apply"])
    p.add_argument("lane", choices=["node", "obsidian"])
    a = p.parse_args()
    try:
        os.umask(0o077)
        ch.need(
            os.geteuid() == 0 and socket.gethostname().split(".")[0] == "node-0",
            "Wrong host",
        )
        with (ROOT / (a.lane + ".lock")).open("a") as guard:
            fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
            print(json.dumps(run(a.lane, a.mode, int(time.time()))))
    except Exception as e:
        print(
            str(e) if type(e) in (ValueError, RuntimeError) else type(e).__name__,
            file=sys.stderr,
        )
        sys.exit(1)
