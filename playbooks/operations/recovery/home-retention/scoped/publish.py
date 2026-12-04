"""Run only on the secondary source executor; release no service credentials."""

import argparse
import fcntl
import importlib.util
import json
import os
import re
import socket
import sys
import time
from contextlib import ExitStack
from pathlib import Path

import handoff as ch

sys.path.extend(["/opt/soyspray-home-retention", "/opt/soyspray-obsidian-points"])
import policy

BASE = Path("/var/lib/soyspray-secondary-steady")
POINTS = Path("/var/lib/soyspray-obsidian-points")


def load(path, name):
    s = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


def publish(lane, now):
    cfg = json.loads(
        ch.private(Path("/etc/soyspray-secondary-steady") / (lane + ".json"))
    )
    rev = cfg["revision"]
    ch.need(
        re.fullmatch(r"[a-f0-9]{40}", rev)
        and Path(sys.executable).parent == BASE / "runtimes" / rev / "bin",
        "Wrong source runtime",
    )
    root = BASE / "releases" / rev
    steady = load(
        root / "playbooks/operations/recovery/secondary-steady/steady.py",
        "secondary_steady",
    )
    ch.need(
        steady.kube("get", "namespace", "kube-system", "-o", "jsonpath={.metadata.uid}")
        == cfg["cluster_uid"],
        "Cluster identity differs",
    )
    env = steady.environment(root, lane, cfg)
    directory = BASE / "records" / lane
    auditmark = directory / "local-retention-ack.json"
    with ExitStack() as cleanup:
        for path in ([POINTS / "lock"] if lane == "obsidian" else []) + [
            directory / "lock"
        ]:
            lock = cleanup.enter_context(path.open("a"))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        previous = ch.record(lane, "offer")
        ack = ch.record(lane, "receipt")
        finalized = json.loads(ch.private(auditmark)) if auditmark.exists() else {}
        if previous.get("drop") and previous["id"] != finalized.get("id"):
            if ack.get("id") != previous["id"]:
                # The receiver can recover the same registered transaction after any interruption.
                return {
                    "status": "awaiting-registered-receipt",
                    "requested": len(previous["drop"]),
                }
            ch.need(
                ch.offer_id(previous) == previous["id"]
                and set(ack["removed"]) <= set(previous["drop"]),
                "Unrecognized maintenance receipt",
            )
            for key in ack["removed"]:
                ch.remove(ch.path_for(lane, key), previous["rows"][key]["receipt_sha"])
            ch.atomic(auditmark, {"id": previous["id"], "at": now})
        rows = {}
        for f in sorted(directory.glob("receipt-*.json")):
            raw = ch.private(f)
            r = json.loads(raw)
            key = r["run"]
            ch.need(
                f == ch.path_for(lane, key) and r["verified"] >= r["point"],
                "Foreign daily source evidence",
            )
            v = {
                "at": r["point"],
                "checked": r["verified"],
                "receipt_sha": ch.digest(raw),
            }
            if lane == "node":
                ch.need(
                    r["verified_files"] > 0
                    and r["sqlite_tables"] > 0
                    and re.fullmatch("[a-f0-9]{64}", r["snapshot"]),
                    "Unverified Restic source",
                )
                v["snapshot"] = r["snapshot"]
            else:
                ch.need(
                    r["documents"] > 0 and r["verified_attachment_bytes"] > 0,
                    "Unverified CouchDB daily base",
                )
            rows[key] = v
        daily = ch.receipt_times(rows)
        drop, why = policy.select(daily, now)
        ch.need(
            why not in ("missing-week", "recovery-age-gap"),
            "Daily recovery evidence gap",
        )
        base_ends = policy.boundaries(daily, drop) if drop else []
        delta_ends = []
        delta_drop = []
        if lane == "obsidian":
            obs = load(
                Path("/opt/soyspray-obsidian-points/points.py"), "obsidian_points"
            )
            _, p = obs.components()
            reader = p.store(p.credentials("reader"))
            halves = {}
            for f in sorted(POINTS.glob("point-*.json")):
                raw = ch.private(f)
                r = json.loads(raw)
                key = "half-" + f.stem[6:]
                ch.need(
                    f == ch.path_for(lane, key)
                    and r["binary_bytes"] > 0
                    and r["documents"] > 0,
                    "Unverified delta",
                )
                if "base_run" in r:
                    base, sha = r["base_run"], r["delta_sha"]
                else:
                    d = obs.read_delta(reader, p, key[5:])
                    base = d["base"]
                    sha = obs.digest(obs.encode(d))
                ch.need(
                    base in rows and re.fullmatch("[0-9a-f]{64}", sha),
                    "Missing registered parent",
                )
                halves[key] = {
                    "at": r["captured"],
                    "checked": r.get("verified_at", int(f.stat().st_mtime)),
                    "base": base,
                    "delta_sha": sha,
                    "receipt_sha": ch.digest(raw),
                }
            h = ch.receipt_times(halves)
            delta_drop, hwhy = policy.select(h, now, True)
            ch.need(
                hwhy not in ("missing-week", "recovery-age-gap"),
                "Half-hour recovery evidence gap",
            )
            delta_ends = policy.boundaries(h, delta_drop) if delta_drop else []
            retiring = {q.key for q in delta_drop}
            needed = {v["base"] for k, v in halves.items() if k not in retiring}
            drop = [q for q in drop if q.key not in needed]
            base_ends = policy.boundaries(daily, drop) if drop else []
            rows.update(halves)
        candidates = [v.key for v in drop + delta_drop]
        if candidates:
            for boundary in base_ends:
                ticket = json.loads(ch.private(ch.path_for(lane, boundary.key)))
                steady.check(lane, root, ticket, env)
            for boundary in delta_ends:
                obs.restored(reader, p, boundary.key[5:], True)
        data = {
            "schema": 1,
            "lane": lane,
            "at": now,
            "cluster": cfg["cluster_uid"],
            "rows": rows,
            "drop": candidates,
        }
        data["id"] = ch.offer_id(data)
        ch.record(lane, "offer", data)
        return {
            "source": lane,
            "registered": len(rows),
            "candidates": len(candidates),
            "daily_status": why,
        }


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("lane", choices=["node", "obsidian"])
    a = cli.parse_args()
    try:
        os.umask(0o077)
        ch.need(
            socket.gethostname().split(".")[0] == "node-1" and os.geteuid() == 0,
            "Wrong source executor",
        )
        print(json.dumps(publish(a.lane, int(time.time()))))
    except Exception as exc:
        print(
            (
                str(exc)
                if type(exc) in (ValueError, policy.Refused)
                else type(exc).__name__
            ),
            file=sys.stderr,
        )
        sys.exit(1)
