"""Native, serialized secondary writes and independent restore receipts on node-1."""

import argparse
import fcntl
import importlib.util
import json
import os
import re
import socket
import stat
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

GIB = 1024**3
BASE = Path("/var/lib/soyspray-secondary-steady")
MON = "monitoring"
KUBE = "/etc/kubernetes/admin.conf"
APPS = {"node": "node-backup", "obsidian": "obsidian-offsite-backup"}
SIZES = {"node": 8 * GIB, "obsidian": 2 * GIB}
WORST = {"node": 2 * GIB + 256 * 1024**2, "obsidian": 80 * 1024**2}
PURPOSE = "soyspray.vip/secondary-steady"
JOB = "node-home-pilot"
FINGERPRINT = "soyspray.vip/home-job-inputs"


class Halt(Exception):
    """A fixed operator-facing error; subprocess output may contain private names."""


def require(condition, reason):
    if not condition:
        raise Halt(reason)


def now():
    return int(time.time())


def utc_day(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y%m%d")


def atomic(path, value):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        json.dump(value, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def kube(*args, data=None):
    return (
        subprocess.check_output(
            ["kubectl", "--kubeconfig", KUBE, "--request-timeout=15s", *args],
            input=None if data is None else json.dumps(data).encode(),
            stderr=subprocess.DEVNULL,
            timeout=20,
        )
        .decode()
        .strip()
    )


def get_map(name, lane):
    raw = kube("-n", MON, "get", "configmap", name, "--ignore-not-found", "-o", "json")
    if not raw:
        return None
    obj = json.loads(raw)
    require(obj["metadata"].get("labels", {}).get(PURPOSE) == lane, "foreign reporting object")
    return obj


def publish(lane, kind, payload):
    name = f"secondary-{lane}-{kind}"
    old = get_map(name, lane)
    metadata = {"name": name, "namespace": MON, "labels": {PURPOSE: lane}}
    if old:
        for key in ("uid", "resourceVersion"):
            metadata[key] = old["metadata"][key]
    body = {
        "apiVersion": "v1",
        "kind": "ConfigMap",
        "metadata": metadata,
        "data": {"report": json.dumps(payload, separators=(",", ":"))},
    }
    kube("replace" if old else "create", "-f", "-", data=body)


def sample(lane):
    name = "soyspray-seagate-" + lane
    mount = Path("/run") / name / "data"
    dm = (Path("/dev/mapper") / name).stat()
    require(
        stat.S_ISBLK(dm.st_mode) and mount.is_mount() and mount.stat().st_dev == dm.st_rdev,
        "receiver mapping unavailable",
    )
    fs = os.statvfs(mount)
    return {
        "time": now(),
        "capacity": fs.f_blocks * fs.f_frsize,
        "free": fs.f_bavail * fs.f_frsize,
        "inodes": fs.f_files,
        "free_inodes": fs.f_favail,
    }


def capacity(lane, report, epoch):
    cap = SIZES[lane]
    require(0 <= epoch - report["time"] <= 600, "receiver sample stale")
    require(cap * 0.85 <= report["capacity"] <= cap, "unexpected receiver size")
    require(report["free"] >= WORST[lane] + cap // 5, "receiver byte reserve")
    require(report["free_inodes"] >= max(4096, report["inodes"] // 10), "receiver inode reserve")


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def environment(repo, lane, config):
    env = dict(
        os.environ,
        HOME=str(BASE / "home"),
        SOYSPRAY_SECONDARY_ESCROW="1",
        SOYSPRAY_RECOVERY_KUBECONFIG=KUBE,
        AWS_EC2_METADATA_DISABLED="true",
        PYTHONDONTWRITEBYTECODE="1",
        PROFILE="home-pilot",
    )
    if lane == "node":
        helper = load_module(
            repo / "playbooks/operations/recovery/secondary-home/secondary_escrow.py",
            "secondary_escrow",
        )
        env["NODE_HOME_CA_SHA256"] = helper.read("node-backup-home-reader")["ca_sha256"]
        env["NODE_HOME_IMAGE"] = config["image"]
    return env


def entry(repo, lane, run, env, snapshot=None, read=False):
    python = str(BASE / "runtimes" / repo.name / "bin/python")
    if read:
        args = ["restore-check", "APP=" + APPS[lane]]
    else:
        args = ["-f", "apps/" + APPS[lane] + "/Makefile", "home-backup"]
    # PROFILE and PYTHON as make command-line overrides propagate into nested dispatch.
    proc = subprocess.run(
        ["make", "-s", "--no-print-directory", *args, "PROFILE=home-pilot", "PYTHON=" + python],
        cwd=repo,
        env=dict(env, RUN_ID=run, SNAPSHOT=snapshot or ""),
        capture_output=True,
        timeout=7500 if read else 3850,
    )
    reports = []
    for line in proc.stdout.splitlines():
        if line.startswith(b"{"):
            try:
                reports.append(json.loads(line))
            except ValueError:
                continue
    if len(reports) == 1 and reports[0].get("status") == "unverified":
        raise Halt("attachment bytes unverified")
    require(
        proc.returncode == 0 and len(reports) == 1,
        "independent restore failed" if read else "writer failed",
    )
    return reports[0]


def inspect_job():
    raw = kube("-n", "media", "get", "job", JOB, "--ignore-not-found", "-o", "json")
    return json.loads(raw) if raw else None


def claim(ticket, job):
    m = job["metadata"]
    s = job.get("status", {})
    require(
        m["namespace"] == "media"
        and m["name"] == JOB
        and not m.get("ownerReferences")
        and not m.get("deletionTimestamp")
        and m.get("labels", {}).get("soyspray.vip/purpose") == JOB
        and m.get("annotations", {}).get(FINGERPRINT) == ticket["fingerprint"]
        and s.get("succeeded") == 1
        and not s.get("active")
        and not s.get("failed")
        and any(c["type"] == "Complete" and c["status"] == "True" for c in s.get("conditions", [])),
        "canonical Job ownership or completion differs",
    )
    return m["uid"]


def fingerprint(repo, run, env):
    writer = load_module(repo / "apps/node-backup/home_job.py", "node_home_job")

    def uid(kind, name):
        value = kube("-n", "media", "get", kind, name, "-o", "jsonpath={.metadata.uid}")
        require(value, "writer inputs unavailable")
        return value

    spec = writer.resource(
        run,
        env["NODE_HOME_IMAGE"],
        env["NODE_HOME_CA_SHA256"],
        uid("cronjob", "node-backup"),
        uid("secret", writer.SECRET),
    )
    return spec["metadata"]["annotations"][FINGERPRINT]


def retire(ticket):
    job = inspect_job()
    if not job:
        return
    if job["metadata"]["uid"] != ticket["job_uid"]:
        # A later run or operator may own the canonical name after TTL.
        return
    require(claim(ticket, job) == ticket["job_uid"], "completed Job changed")
    kube(
        "delete",
        "--raw",
        "/apis/batch/v1/namespaces/media/jobs/" + JOB,
        "-f",
        "-",
        data={
            "apiVersion": "v1",
            "kind": "DeleteOptions",
            "propagationPolicy": "Background",
            "preconditions": {
                "uid": ticket["job_uid"],
                "resourceVersion": job["metadata"]["resourceVersion"],
            },
        },
    )


def check(lane, repo, ticket, env):
    result = entry(repo, lane, ticket["run"], env, ticket.get("snapshot"), read=True)
    require(result["status"] == "passed", "independent restore unverified")
    if lane == "node":
        require(
            result["snapshot"] == ticket["snapshot"]
            and result["cleanup"] == "completed"
            and result["verified_files"] > 0
            and result["verified_bytes"] > 0
            and result["sqlite_tables"] > 0,
            "node application proof incomplete",
        )
        point = int(datetime.fromisoformat(result["recovery_point"]).timestamp())
        require(ticket["started"] - 300 <= point <= now() + 60, "node source timestamp differs")
        return {
            "point": point,
            **{k: result[k] for k in ("verified_files", "verified_bytes", "sqlite_tables")},
        }
    require(
        result["documents"] > 0
        and result["attachment_verified"] is True
        and result["verified_attachment_bytes"] > 0,
        "attachment bytes unverified",
    )
    return {
        "point": ticket["started"],
        **{
            k: result[k]
            for k in (
                "documents",
                "native_attachments",
                "livesync_binaries",
                "verified_attachment_bytes",
            )
        },
    }


def audit(lane, repo, folder, env):
    # Rotate through prior independently restored receipts, repeat same historical point on retry.
    files = sorted(folder.glob("receipt-*.json"))
    require(files, "no known historical restore point")
    today = utc_day(now())
    marker = folder / ("audit-" + today + ".json")
    if marker.exists():
        return json.loads(marker.read_text())["checked"]
    prior = [p for p in files if today not in p.name] or files
    file = prior[(now() // 86400) % len(prior)]
    ticket = json.loads(file.read_text())
    proof = check(lane, repo, ticket, env)
    actual = now()
    atomic(marker, {"run": ticket["run"], "checked": actual, **proof})
    return actual


def obsidian_object(repo, run):
    pilot = load_module(repo / "apps/obsidian-offsite-backup/home/pilot.py", "obsidian_home")
    escrow = load_module(
        repo / "playbooks/operations/recovery/secondary-home/secondary_escrow.py",
        "secondary_escrow",
    )
    reader = pilot.store(escrow.read("obsidian-home-reader"))
    key = f"pilot/{run}/obsidian-main.json"
    if not pilot.previous(reader, key):
        return None
    # Bounded body and all frozen digest, schema, run and source checks.
    return len(pilot.saved(reader, key, run))


def obsidian_write(repo, pending, ticket, env):
    size = obsidian_object(repo, ticket["run"])
    if size is not None:
        require(ticket.get("observed_absent"), "canonical archive previously occupied")
        return {"status": "completed", "archive_bytes": size}
    # Preserve positive absence before the first PUT. After a lost response the
    # reader can identify this immutable object without another write or source read.
    ticket["observed_absent"] = True
    atomic(pending, ticket)
    return entry(repo, "obsidian", ticket["run"], env)


def cycle(lane, repo, folder, env):
    day = utc_day(now())
    receipt = folder / ("receipt-" + day + ".json")
    pending = folder / ("pending-" + day + ".json")
    if receipt.exists():
        ticket = json.loads(receipt.read_text())
    else:
        ticket = (
            json.loads(pending.read_text())
            if pending.exists()
            else {"run": "daily-" + lane + "-" + day, "started": now(), "attempts": 0}
        )
        require(ticket["attempts"] < 3, "daily attempts exhausted")
        ticket["attempts"] += 1
        atomic(pending, ticket)
        if "written" not in ticket:
            cap = get_map(f"secondary-{lane}-capacity", lane)
            require(cap, "receiver sample absent")
            capacity(lane, json.loads(cap["data"]["report"]), now())
            if lane == "node":
                identity = fingerprint(repo, ticket["run"], env)
                require(ticket.get("fingerprint", identity) == identity, "writer inputs changed")
                ticket["fingerprint"] = identity
                atomic(pending, ticket)
            if lane == "obsidian":
                result = obsidian_write(repo, pending, ticket, env)
            else:
                result = entry(repo, lane, ticket["run"], env)
            require(result["status"] == "completed", "writer unverified")
            if lane == "node":
                require(
                    re.fullmatch("[0-9a-f]{64}", result.get("snapshot_id", "")), "missing snapshot"
                )
                ticket["snapshot"] = result["snapshot_id"]
                job = inspect_job()
                require(job, "completed Job missing")
                ticket["job_uid"] = claim(ticket, job)
            else:
                require(0 < result["archive_bytes"] <= 64 * 1024**2, "invalid archive size")
            ticket["written"] = now()
            atomic(pending, ticket)
        ticket.update(check(lane, repo, ticket, env))
        ticket["verified"] = now()
        atomic(receipt, ticket)
    if lane == "node":
        retire(ticket)
    # A restart after fsync repeats only housekeeping/heartbeat publication.
    publish(
        lane,
        "proof",
        {"status": "passed", "point": ticket["point"], "verified": ticket["verified"]},
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=("sample", "cycle", "audit"))
    p.add_argument("lane", choices=tuple(APPS))
    args = p.parse_args()
    lane = args.lane
    host = "node-0" if args.action == "sample" else "node-1"
    require(socket.gethostname().split(".")[0] == host and os.geteuid() == 0, "wrong executor")
    os.umask(0o077)
    config = json.loads((Path("/etc/soyspray-secondary-steady") / (lane + ".json")).read_text())
    require(
        kube("get", "namespace", "kube-system", "-o", "jsonpath={.metadata.uid}")
        == config["cluster_uid"],
        "cluster identity differs",
    )
    if args.action == "sample":
        report = sample(lane)
        try:
            capacity(lane, report, now())
            report["admitted"] = True
        except Halt:
            report["admitted"] = False
        publish(lane, "capacity", report)
        return
    revision = config["revision"]
    require(re.fullmatch("[a-f0-9]{40}", revision), "invalid release identity")
    repo = BASE / "releases" / revision
    folder = BASE / "records" / lane
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (folder / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            env = environment(repo, lane, config)
            if args.action == "cycle":
                cycle(lane, repo, folder, env)
            else:
                checked = audit(lane, repo, folder, env)
                publish(lane, "audit", {"status": "passed", "checked": checked})
        except Exception as ex:
            reason = str(ex) if isinstance(ex, Halt) else type(ex).__name__
            publish(
                lane,
                "audit" if args.action == "audit" else "proof",
                {"status": "failed", "time": now(), "reason": reason},
            )
            raise


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        sys.exit(
            str(error)
            if isinstance(error, Halt)
            else "secondary operation failed: " + type(error).__name__
        )
