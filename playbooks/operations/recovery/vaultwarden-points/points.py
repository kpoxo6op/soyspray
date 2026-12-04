"""Qualify an independent half-hour Vaultwarden backup without changing its Longhorn route."""

import fcntl
import json
import os
import re
import resource
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

import archive
import proof
import watch

sys.path.extend(["/opt/soyspray-vaultwarden-home", "/opt/soyspray-longhorn-bridge"])
import bridge
import operation as vault
import receiver

HERE = Path(__file__).resolve().parent
LEAF = ".soyspray-vaultwarden-logical-v1"
IDS = {"volume_uid": vault.SOURCE_UID, "claim_uid": vault.SOURCE[4:], "image": proof.IMAGE}
UTC = timezone.utc
MIB = 1024**2


def moment(t):
    return datetime.fromtimestamp(t, UTC)


@contextmanager
def storage(leaf=LEAF, identities=IDS):
    with receiver.open_root() as anchor, receiver.fd_open("..", receiver.DIR, anchor) as home:
        archive.need(os.fstat(anchor).st_dev == os.fstat(home).st_dev, "Mounted storage differs")
        try:
            os.mkdir(leaf, 0o700, dir_fd=home)
            os.fsync(home)
        except FileExistsError:
            pass
        with receiver.fd_open(leaf, receiver.DIR, home) as fd:
            archive.need(os.fstat(fd).st_dev == os.fstat(home).st_dev, "Wrong archive filesystem")
            tree = bridge.PrivateTree(fd)
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            marker = json.dumps(identities, sort_keys=True).encode()
            if tree.read("registered.json", 2048) is None:
                archive.need(not os.listdir(fd), "Preexisting unknown archive")
                tree.publish("registered.json", marker)
            archive.need(tree.read("registered.json", 2048) == marker, "Wrong registration")
            yield tree


def source(api):
    archive.need(vault.source(api) == proof.IMAGE, "Pinned production image changed")
    rows = vault.list_resources(api, "Pod", "vaultwarden", "app.kubernetes.io/name=vaultwarden")
    running = [
        p
        for p in rows
        if not p["metadata"].get("deletionTimestamp")
        and any(
            c["name"] == "vaultwarden" and c.get("ready") and c["imageID"] == proof.IMAGE
            for c in p["status"].get("containerStatuses", [])
        )
    ]
    archive.need(len(running) == 1, "Ambiguous source pod")
    p = running[0]
    return p["metadata"]["name"], p["metadata"]["uid"]


def capture(api):
    pod, uid = source(api)
    args = [
        *proof.KUBE,
        "-n",
        "vaultwarden",
        "exec",
        pod,
        "-c",
        "vaultwarden",
        "--",
        "/bin/sh",
        "-ec",
        (HERE / "capture.sh").read_text(),
    ]
    # The producer validates its completed private tmpfs tar before writing stdout.
    with tempfile.TemporaryFile(dir="/dev/shm") as out:
        proc = subprocess.run(args, stdout=out, stderr=subprocess.DEVNULL, timeout=70)
        archive.need(
            proc.returncode == 0 and 0 < out.tell() <= archive.LIMIT,
            "Source SQLite/archive capture failed",
        )
        out.seek(0)
        data = out.read(archive.LIMIT + 1)
    archive.need(source(api) == (pod, uid), "Source changed during capture")
    return data


def inspect_data(data):
    env = {"sqlite3": sqlite3, "closing": closing, "re": re}
    for file, name in (("restore_common.py", "require"), ("check_restore.py", "check_data")):
        exec(vault.code_function((vault.HERE / file).read_text(), name), env)
    with tempfile.TemporaryDirectory(dir="/dev/shm") as d:
        archive.unpack(data, Path(d))
        r = env["check_data"](Path(d))
    archive.need(
        r["sqlite_integrity"] == r["foreign_keys"] == "ok"
        and r["users"] > 0
        and r["encrypted_records"] > 0,
        "Recovered vault failed application checks",
    )
    return {k: r[k] for k in ("users", "encrypted_records", "encrypted_attachments")}


def entries(tree):
    try:
        with receiver.fd_open("receipts", receiver.DIR, tree.fd) as fd:
            files = os.listdir(fd)
    except FileNotFoundError:
        return []
    archive.need(
        len(files) <= 1536 and all(re.fullmatch(r"[0-9]{12}\.json", n) for n in files),
        "Unknown receipt",
    )
    return sorted(n[:-5] for n in files)


def publish_receipt(tree, key, r):
    tree.publish(key, json.dumps(r, sort_keys=True).encode())


def update(api, kind, stamp):
    watch.lease(api, "vaultwarden", kind, moment(stamp))


def main(action):
    archive.need(action in ("capture", "audit", "status"), "Unknown operation")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    archive.need(
        len(Path("/proc/swaps").read_text().splitlines()) == 1
        and receiver.show("findmnt", "-rnT", "/dev/shm", "-o", "FSTYPE") == "tmpfs"
        and os.statvfs("/dev/shm").f_bavail * os.statvfs("/dev/shm").f_frsize > 64 * MIB,
        "Private RAM unavailable",
    )
    api = vault.Api()
    with storage() as tree:
        now = int(time.time())
        slots = entries(tree)
        if action == "status":
            times = [json.loads(tree.read("receipts/" + s + ".json", 2048)) for s in slots]
            recent = [r for r in times if r["checked"] >= now - 7 * 86400 - 3600]
            worst = max(
                [b["checked"] - a["captured"] for a, b in zip(recent, recent[1:], strict=False)]
                + ([now - recent[-1]["captured"]] if recent else [0])
            )
            print(
                json.dumps(
                    {
                        "points": len(slots),
                        "first": slots[:1],
                        "latest": slots[-1:],
                        "worst_recent_age_seconds": worst,
                        "seven_days_below_one_hour": bool(
                            recent and recent[0]["checked"] <= now - 7 * 86400 and worst < 3600
                        ),
                        "allocated": archive.used(tree.fd),
                    }
                )
            )
            return
        slot = moment(now - now % 1800).strftime("%Y%m%d%H%M")
        if action == "audit":
            archive.need(slots, "No registered source points")
            slot = slots[0] if moment(now).day % 2 else slots[-1]
        rkey = "receipts/" + slot + ".json"
        r = tree.read(rkey, 2048)
        if r and action == "capture":
            receipt = json.loads(r)
            update(api, "source", receipt["captured"])
            if receipt.get("stock_http_200"):
                update(api, "audit", receipt["checked"])
            return
        if action == "capture" and tree.read("points/" + slot + ".json", 65536) is None:
            archive.need(
                not slots
                or now - datetime.strptime(slots[0], "%Y%m%d%H%M").replace(tzinfo=UTC).timestamp()
                < 32 * 86400,
                "Qualification horizon reached",
            )
            archive.need(
                len(slots) < 1536 and archive.used(tree.fd) + 18 * MIB < 1024 * MIB,
                "Logical archive allocation reached",
            )
            receiver.capacity(tree.fd, 18 * MIB, receiver.other_staging(), receiver.boys_forecast())
            data = capture(api)
            archive.publish(tree, data, slot, now, IDS)
            del data
        data, m = archive.assemble(tree, slot, IDS)
        counts = inspect_data(data)
        audit = action == "audit" or not slots
        if audit:
            proof.run(api, vault.wait, data, slot)
        checked = int(time.time())
        if action == "capture":
            archive.need(
                checked - m["captured"] < 1800, "Capture completion exceeded its slot allowance"
            )
            publish_receipt(
                tree,
                rkey,
                {"captured": m["captured"], "checked": checked, "stock_http_200": audit, **counts},
            )
            update(api, "source", m["captured"])
        if audit:
            update(api, "audit", checked)
        print(
            json.dumps(
                {
                    "slot": slot,
                    "tar_bytes": len(data),
                    "new_bytes": m["new_bytes"],
                    "stock_http_200": audit,
                    **counts,
                }
            )
        )


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except Exception as exc:
        # Private application data, SQL exceptions and arbitrary subprocess arguments stay out of logs.
        safe = (
            str(exc)
            if isinstance(exc, (archive.Stop, proof.Refused, receiver.Refused, vault.PilotError))
            else type(exc).__name__
        )
        print("Vaultwarden home operation stopped:", safe, file=sys.stderr)
        raise SystemExit(1) from None
