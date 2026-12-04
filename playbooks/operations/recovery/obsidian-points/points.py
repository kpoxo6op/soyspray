"""Half-hourly logical recovery points relative to a verified daily CouchDB base on Seagate."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import resource
import socket
import stat
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE = Path("/var/lib/soyspray-obsidian-points")
SECONDARY = Path("/var/lib/soyspray-secondary-steady")
MAX_DELTA = 8 * 1024**2
MIB = 1024**2
SCHEMA = "soyspray-obsidian-delta-v1"


class Stop(ValueError):
    pass


def need(ok, message):
    if not ok:
        raise Stop(message)


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def slot(epoch):
    return datetime.fromtimestamp(epoch // 1800 * 1800, timezone.utc).strftime("%Y%m%d%H%M")


def valid_slot(stamp):
    parsed = datetime.strptime(stamp, "%Y%m%d%H%M").replace(tzinfo=timezone.utc)
    need(stamp == slot(int(parsed.timestamp())), "Invalid UTC half-hour")
    return int(parsed.timestamp())


def key(run):
    need(re.fullmatch(r"(?:half-[0-9]{12}|daily-obsidian-[0-9]{8})", run), "Unexpected object name")
    return f"pilot/{run}/obsidian-main.json"


def listing(docs):
    return {
        "offset": 0,
        "total_rows": len(docs),
        "rows": [{"id": i, "doc": docs[i]} for i in sorted(docs)],
    }


def build(base, current, base_run, base_hash, captured):
    return {
        "schema": SCHEMA,
        "base": base_run,
        "base_sha256": base_hash,
        "captured": captured,
        "whole_sha256": digest(encode(current)),
        "count": len(current),
        "changed": {i: d for i, d in current.items() if base.get(i) != d},
        "removed": sorted(base.keys() - current.keys()),
    }


def recover(base, delta, stamp):
    need(delta["schema"] == SCHEMA and slot(delta["captured"]) == stamp, "Wrong point identity")
    old, new = delta["removed"], delta["changed"]
    need(
        isinstance(old, list)
        and len(set(old)) == len(old)
        and set(old) <= base.keys()
        and isinstance(new, dict)
        and not set(old).intersection(new)
        and all(
            isinstance(doc, dict)
            and doc.get("_id") == i
            and doc.get("_rev")
            and not doc.get("_conflicts")
            for i, doc in new.items()
        ),
        "Invalid document delta",
    )
    result = dict(base)
    for item in old:
        del result[item]
    result.update(new)
    need(
        len(result) == delta["count"] and digest(encode(result)) == delta["whole_sha256"],
        "Recovered inventory differs",
    )
    return result


def read_delta(reader, pilot, stamp):
    run = "half-" + stamp
    reply = reader.get_object(Bucket=pilot.BUCKET, Key=key(run))
    with reply["Body"] as body:
        need(0 < reply["ContentLength"] <= MAX_DELTA, "Unknown stored point size")
        raw = body.read(MAX_DELTA + 1)
    md = reply["Metadata"]
    need(
        len(raw) == reply["ContentLength"]
        and md.get("schema") == SCHEMA
        and md.get("run") == run
        and md.get("sha256") == digest(raw),
        "Stored point digest differs",
    )
    return json.loads(raw)


def components():
    import importlib.util

    def load(name, path):
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    cfg = json.loads(Path("/etc/soyspray-secondary-steady/obsidian.json").read_text())
    revision = cfg["revision"]
    need(re.fullmatch("[0-9a-f]{40}", revision), "Unexpected released operator")
    repo = SECONDARY / "releases" / revision
    need(
        Path(sys.executable).parent == SECONDARY / "runtimes" / revision / "bin",
        "Use the verified existing secondary runtime",
    )
    steady = load(
        "secondary_steady", repo / "playbooks/operations/recovery/secondary-steady/steady.py"
    )
    os.environ.update(steady.environment(repo, "obsidian", cfg))
    return steady, load("obsidian_home", repo / "apps/obsidian-offsite-backup/home/pilot.py")


def capacity(steady, now, base_bytes, size, since):
    sample = steady.get_map("secondary-obsidian-capacity", "obsidian")
    current = json.loads(sample["data"]["report"])
    steady.capacity("obsidian", current, now)
    days = max(1, 32 - len(list((SECONDARY / "records/obsidian").glob("receipt-*.json"))))
    # The original daily full bases retain first claim on space, including a full
    # maximum-size base in progress. Forecast the additional compact points separately.
    reserve = (
        current["capacity"] // 5 + steady.WORST["obsidian"] + days * (base_bytes * 5 // 4 + MIB)
    )
    need(
        current["free"] >= reserve + days * 48 * 128 * 1024 + size + MIB,
        "Daily-base or point capacity reserve reached",
    )


def daily_base(now):
    candidates = sorted((SECONDARY / "records/obsidian").glob("receipt-*.json"), reverse=True)
    need(candidates, "No independently restored daily base")
    r = json.loads(candidates[0].read_text())
    run = r["run"]
    need(
        re.fullmatch("daily-obsidian-[0-9]{8}", run)
        and r["verified_attachment_bytes"] > 0
        and 0 <= now - r["point"] < 30 * 3600
        and r["verified"] >= r["point"],
        "Daily base is stale or unverified",
    )
    return run


def source_counts(pilot, reconstructed):
    docs = pilot.docs(listing(reconstructed))
    binaries = binary_bytes = 0
    for doc in docs.values():
        for att in doc.get("_attachments", {}).values():
            binary_bytes += len(pilot.native_data(att))
            binaries += 1
        if doc.get("type") == "newnote" and not doc.get("deleted") and not doc.get("_deleted"):
            size, _ = pilot.binary_data(doc, docs)
            binary_bytes += size
            binaries += 1
    need(binaries > 0 and binary_bytes > 0, "No real attachment verified")
    from check_restore import inspect_documents

    notes, _ = inspect_documents(listing(docs))
    return {
        "documents": len(docs),
        "binary_objects": binaries,
        "binary_bytes": binary_bytes,
        "readable_plain_notes": notes["readable_plain_notes"],
        "unreadable_plain_notes": notes["unreadable_plain_notes"],
    }


def restored(reader, pilot, stamp, do_app):
    valid_slot(stamp)
    delta = read_delta(reader, pilot, stamp)
    run = delta["base"]
    need(re.fullmatch("daily-obsidian-[0-9]{8}", run), "Point references an unexpected base")
    raw = pilot.saved(reader, key(run), run)
    need(digest(raw) == delta["base_sha256"], "Daily base digest differs")
    docs = recover(pilot.docs(json.loads(raw)), delta, stamp)
    counts = source_counts(pilot, docs)
    if do_app:
        proof = pilot.restore(encode(listing(docs)), pilot.credentials("reader"), "half-" + stamp)
        need(
            proof["attachment_verified"]
            and proof["documents"] == len(docs)
            and proof["verified_attachment_bytes"] == counts["binary_bytes"],
            "Independent CouchDB restore differs",
        )
    return {
        "captured": delta["captured"],
        "base_run": run,
        "delta_sha": digest(encode(delta)),
        **counts,
        "changed": len(delta["changed"]),
        "removed": len(delta["removed"]),
        "couchdb_restored": do_app,
    }


def capture(s, p, reader, now):
    stamp = slot(now)
    run = "half-" + stamp
    receipt = STATE / ("point-" + stamp + ".json")
    if receipt.exists():
        return json.loads(receipt.read_text())
    opened = STATE / "enrollment.json"
    if not opened.exists():
        s.atomic(opened, {"started": now})
    since = json.loads(opened.read_text())["started"]
    need(
        now >= since and len(list(STATE.glob("point-*.json"))) < 1536,
        "Protected local history limit",
    )
    exists = p.previous(reader, key(run))
    if not exists:
        base_run = daily_base(now)
        base_raw = p.saved(reader, key(base_run), base_run)
        capacity(s, now, len(base_raw), MAX_DELTA, since)
        # Capture time precedes the stable source read and is conservative.
        started = int(time.time())
        need(slot(started) == stamp, "Source read crossed the selected interval")
        raw = p.export()
        source = p.docs(json.loads(raw))
        base = p.docs(json.loads(base_raw))
        need(slot(int(time.time())) == stamp, "Stable source capture exceeded its interval")
        data = encode(build(base, source, base_run, digest(base_raw), started))
        need(0 < len(data) <= MAX_DELTA, "Delta exceeds the per-point bound")
        writer = p.store(p.credentials("writer"))
        try:
            writer.put_object(
                Bucket=p.BUCKET,
                Key=key(run),
                Body=data,
                ContentType="application/json",
                IfNoneMatch="*",
                Metadata={"schema": SCHEMA, "run": run, "sha256": digest(data)},
            )
        except Exception:
            if not p.previous(reader, key(run)):
                raise
        actual = read_delta(reader, p, stamp)
        need(digest(encode(actual)) == digest(data), "Unexpected occupied recovery point")
    # Any retry reconciles the existing object. Its captured time is never refreshed.
    first = not any(STATE.glob("point-*.json"))
    report = restored(reader, p, stamp, first)
    if not exists:
        report.update(source_read_bytes=len(raw), delta_bytes=len(data))
    report["verified_at"] = int(time.time())
    s.atomic(receipt, report)
    return report


def coverage(folder, now):
    history = []
    for path in sorted(folder.glob("point-*.json")):
        entry = json.loads(path.read_text())
        # Early deployed receipts predate verified_at; fsynced receipt mtime is
        # the conservative completion time for these immutable single-write files.
        at = entry.get("verified_at", int(path.stat().st_mtime) + 1)
        need(
            slot(entry["captured"]) == path.stem[6:] and entry["captured"] <= at <= now + 2,
            "Invalid point receipt chronology",
        )
        history.append((entry["captured"], at))
    cutoff = now - 7 * 86400
    prior = [p for p in history if p[1] <= cutoff]
    window = (prior[-1:] if prior else []) + [p for p in history if p[1] > cutoff]
    delays = [b[1] - a[0] for a, b in zip(window, window[1:], strict=False)]
    if window:
        delays.append(now - window[-1][0])
    worst = max(delays, default=0)
    return {
        "points": len(history),
        "first_utc_epoch": history[0][0] if history else None,
        "newest_utc_epoch": history[-1][0] if history else None,
        "worst_age_seconds": worst,
        "seven_days_below_one_hour": bool(prior) and worst < 3600,
        "thirty_day_age_reached": bool(history) and history[0][1] <= now - 30 * 86400,
    }


def publish_lease(steady, kind, epoch):
    need(kind in ("source", "audit"), "Unregistered status signal")
    name = "soyspray-home-obsidian-" + kind
    tag = "soyspray.vip/obsidian-points"
    timestamp = (
        datetime.fromtimestamp(epoch, timezone.utc)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )
    previous = steady.kube(
        "-n", "monitoring", "get", "lease", name, "--ignore-not-found", "-o", "json"
    )
    if previous:
        obj = json.loads(previous)
        need(
            obj["metadata"]["labels"].get(tag) == "v1" and obj["spec"]["holderIdentity"] == name,
            "Foreign monitoring lease",
        )
        if obj["spec"]["renewTime"] >= timestamp:
            return
        obj["spec"]["renewTime"] = timestamp
    else:
        obj = {
            "apiVersion": "coordination.k8s.io/v1",
            "kind": "Lease",
            "metadata": {"namespace": "monitoring", "name": name, "labels": {tag: "v1"}},
            "spec": {"holderIdentity": name, "renewTime": timestamp},
        }
    steady.kube("replace" if previous else "create", "-f", "-", data=obj)


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("action", choices=("capture", "restore", "audit", "status"))
    cli.add_argument("--slot")
    args = cli.parse_args()
    need(
        socket.gethostname().split(".")[0] == "node-1" and os.geteuid() == 0,
        "Use isolated node-1 receiver client",
    )
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    st = STATE.lstat()
    need(
        stat.S_ISDIR(st.st_mode)
        and not STATE.is_symlink()
        and st.st_uid == 0
        and stat.S_IMODE(st.st_mode) == 0o700,
        "Unsafe proof directory",
    )
    if args.action == "status":
        print(json.dumps(coverage(STATE, int(time.time()))))
        return
    s, p = components()
    reader = p.store(p.credentials("reader"))
    now = int(time.time())
    # Leave the daily base and historical audit their regular slots. The service
    # has a six-minute deadline and does not enter the shared lock before either.
    minute = (now // 60) % 1440
    if args.action == "capture" and any(
        (moment - minute) % 1440 <= 8 for moment in (3 * 60 + 37, 14 * 60 + 37)
    ):
        print("Reserved daily backup window")
        return
    with (STATE / "lock").open("a") as own, (SECONDARY / "records/obsidian/lock").open("a") as lock:
        fcntl.flock(own, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.action == "capture":
            result = capture(s, p, reader, now)
        else:
            stamp = args.slot
            if args.action == "audit":
                past = sorted(STATE.glob("point-*.json"))
                need(past, "No native point for audit")
                # Alternate oldest, newest and intermediate points.
                idx = (now // 86400) % 3
                stamp = past[[0, -1, (now // 86400) % len(past)][idx]].stem[6:]
            need(stamp, "A known UTC half-hour slot is required")
            result = restored(reader, p, stamp, True)
        if args.action in ("restore", "audit"):
            s.atomic(
                STATE / ("audit-" + stamp + ".json"), {**result, "verified_at": int(time.time())}
            )
        print(json.dumps(result))
        if args.action in ("capture", "audit"):
            publish_lease(
                s,
                "source" if args.action == "capture" else "audit",
                result["captured"] if args.action == "capture" else int(time.time()),
            )
            if args.action == "capture" and result.get("couchdb_restored"):
                path = STATE / ("point-" + slot(result["captured"]) + ".json")
                publish_lease(s, "audit", result.get("verified_at", int(path.stat().st_mtime)))
            s.publish(
                "obsidian-halfhour",
                "point" if args.action == "capture" else "audit",
                {"status": "passed", "checked": now, **result},
            )


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        sys.exit(
            str(error)
            if isinstance(error, Stop)
            else "CouchDB point stopped: " + type(error).__name__
        )
