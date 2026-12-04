"""Independent frozen Home Assistant source points and a full standard Restic restore on Seagate."""

import argparse
import fcntl
import importlib
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.extend(["/opt/soyspray-durable-home-proof", "/opt/soyspray-longhorn-bridge"])
repo = importlib.import_module("repository")
scratch = importlib.import_module("scratch")
watch = importlib.import_module("watch")

d = scratch.durable
sc = scratch.schedules
C = scratch.C
CLAIM = scratch.CLAIM
JOB = scratch.JOB
NS = scratch.NS
OWN = scratch.OWN
ACTIVE = "ha-restic-active"


def receipt_keys(tree):
    try:
        with repo.receiver.fd_open("receipts", repo.receiver.DIR, tree.fd) as fd:
            keys = os.listdir(fd)
    except FileNotFoundError:
        return []
    d.require(
        len(keys) <= 34 and all(d.re.fullmatch("[a-f0-9-]{36}.json", k) for k in keys),
        "Unknown receipt",
    )
    return keys


def process(api, ctrl, store, rec, mode):
    tag = "ha-" + rec["point-uid"]
    key = "receipts/" + rec["point-uid"] + ".json"
    prior = ctrl.read(key, 4096)
    if prior:
        r = json.loads(prior)
    else:
        repo.admit(store)
        sid = repo.snapshot(ctrl, store, tag)
        if not sid:
            scratch.source_room(api)
            handle, path = scratch.open_clone(api, rec)
            f = repo.receiver.show(
                "findmnt", "-rnM", path, "-o", "SOURCE,FSTYPE,FSROOT,MAJ:MIN"
            ).split()
            d.require(
                f[:3] == ["/dev/longhorn/" + handle, "ext4", "/"]
                and repo.receiver.devno(path.stat().st_dev) == f[3],
                "Mounted clone differs",
            )
            scratch.snapshot(api, rec)
            repo.cli(
                ctrl,
                store,
                [
                    "backup",
                    "--json",
                    "--one-file-system",
                    "--host",
                    "home-assistant",
                    "--tag",
                    tag,
                    "/data",
                ],
                write=True,
                source=path,
            )
            sid = repo.snapshot(ctrl, store, tag)
            d.require(sid, "Missing newly captured Restic point")
        # Release the exact disposable source before reading from independent encrypted storage.
        scratch.release(api, rec)
        info = repo.check(ctrl, store, sid)
        r = {
            "source": C["source"],
            "point_uid": rec["point-uid"],
            "source_point": rec["point"],
            "capture": rec["captured"],
            "mode": mode,
            "snapshot": sid,
            "checked": int(time.time()),
            **info,
        }
        ctrl.publish(key, json.dumps(r, sort_keys=True).encode())
    d.require(
        r["mode"] == mode
        and r["point_uid"] == rec["point-uid"]
        and r["capture"] == rec["captured"],
        "Receipt mismatch",
    )
    if mode == "daily":
        watch.lease(api, "ha", "source", watch.stamp(r["capture"]))
    else:
        ctrl.publish(
            "qualified.json",
            json.dumps(
                {"point_uid": r["point_uid"], "capture": r["capture"], "snapshot": r["snapshot"]},
                sort_keys=True,
            ).encode(),
        )
    ticket = api.get("ConfigMap", ACTIVE, NS)
    if ticket:
        d.require(
            ticket.get("immutable") and ticket["data"] == {**rec, "mode": mode},
            "Active identity changed",
        )
        api.remove("ConfigMap", ACTIVE, NS, OWN, checked=ticket)
    # The /data source and private registry hashes never leave the protected executor.
    return {
        k: r[k]
        for k in (
            "mode",
            "capture",
            "recorder_states",
            "recorder_events",
            "recorder_bytes",
            "registries",
        )
    }


def main(action):
    d.require(action in ("seed", "enroll", "cycle", "status"), "Unknown action")
    os.umask(0o077)
    with Path("/run/lock/soyspray-durable-small-home.lock").open("a") as lock:
        # The scheduled unit bounds its entire run, including contention for shared scratch.
        flags = fcntl.LOCK_EX if action == "cycle" else fcntl.LOCK_EX | fcntl.LOCK_NB
        fcntl.flock(lock, flags)
        api = d.Api()
        with repo.area(C) as (ctrl, store):
            keys = receipt_keys(ctrl)
            if action == "status":
                return {
                    "verified": len(keys),
                    "allocated_bytes": repo.admit(store),
                    "enrolled": bool(ctrl.read("enrolled.json", 2048)),
                }
            scratch.ensure_namespace(api)
            repo.init(ctrl, store)
            active = api.get("ConfigMap", ACTIVE, NS)
            if active:
                rec = active["data"].copy()
                mode = rec.pop("mode")
                d.require(
                    mode in ("seed", "daily")
                    and d.matches(OWN, active["metadata"]["labels"])
                    and active.get("immutable")
                    and rec["source"] == C["source"]
                    and rec["source-uid"] == C["volume_uid"],
                    "Unrecognized active capture",
                )
                recovered = process(api, ctrl, store, rec, mode)
                if action != "enroll":
                    return recovered
            enrolled = ctrl.read("enrolled.json", 2048)
            if action == "enroll":
                q = json.loads(ctrl.read("qualified.json", 2048))
                d.require(d.age(q["capture"]) < 86400 or enrolled, "Fresh seed required")
                v = scratch.source_room(api)
                repo.admit(store)
                sc.verify_members(JOB, {C["source"]})
                job = sc.job_config(JOB, True)
                if not enrolled:
                    ctrl.publish(
                        "enrolled.json",
                        json.dumps(
                            {"time": int(time.time()), "job": job["metadata"]["uid"]}
                        ).encode(),
                    )
                else:
                    d.require(
                        json.loads(enrolled)["job"] == job["metadata"]["uid"], "Producer changed"
                    )
                sc.member(v, JOB, True)
                return {"enrolled": True, "utc_cron": sc.spec(JOB)["cron"]}
            if action == "seed" and ctrl.read("qualified.json", 2048):
                return {"seed_already_verified": True}
            if action == "cycle":
                d.require(enrolled, "No enrollment")
                e = json.loads(enrolled)
                d.require(
                    sc.job_config(JOB)["metadata"]["uid"] == e["job"], "Producer identity changed"
                )
                try:
                    v = scratch.source_room(api)
                    repo.admit(store)
                    d.require(
                        len(keys) < 33, "Local retention backlog reached its high-water bound"
                    )
                except Exception:
                    v = api.get("Volume", C["source"], d.LH)
                    if (
                        v
                        and v["metadata"]["uid"] == C["volume_uid"]
                        and v["metadata"]["labels"].get(sc.group(JOB)) == "enabled"
                    ):
                        sc.member(v, JOB, False)
                    raise
                if v["metadata"]["labels"].get(sc.group(JOB)) != "enabled":
                    sc.verify_members(JOB, {C["source"]})
                    sc.member(v, JOB, True)
                if not sc.points(C["source"], JOB):
                    return {"awaiting_first_scheduled_point": True}
            rec = d.inspect(api, CLAIM, JOB if action == "cycle" else d.DAILY)
            mode = "daily" if action == "cycle" else "seed"
            if not ctrl.read("receipts/" + rec["point-uid"] + ".json", 4096):
                api.ensure("ConfigMap", ACTIVE, NS, OWN, immutable=True, data={**rec, "mode": mode})
            return process(api, ctrl, store, rec, mode)


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("action", choices=["seed", "enroll", "cycle", "status"])
    try:
        print(json.dumps(main(a.parse_args().action)))
    except Exception as exc:
        safe = (
            str(exc)
            if isinstance(exc, (d.PilotError, repo.receiver.Refused))
            else type(exc).__name__
        )
        print("Home Assistant recovery stopped:", safe, file=sys.stderr)
        sys.exit(1)
