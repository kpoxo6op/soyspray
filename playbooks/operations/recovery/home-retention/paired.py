"""Compact unreachable data only in the registered Seagate Immich Restic repository."""

import argparse
import fcntl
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

import policy

HOST = "node-0"
ETC = Path("/etc/soyspray-seagate")
STATE = Path("/var/lib/soyspray-home-paired-maintenance")
FEED = Path("/var/lib/soyspray-home-feed/published.json")
REPO = "s3:https://192.168.20.10:9443/soyspray-home-pilot/immich"
IMAGE = "docker.io/restic/restic@sha256:39d9072fb5651c80d75c7a811612eb60b4c06b32ffe87c2e9f3c7222e1797e76"
PATHS = {
    "/backup/database",
    "/usr/src/app/upload/upload",
    "/usr/src/app/upload/library",
    "/usr/src/app/upload/profile",
}
COMMAND = 'export AWS_ACCESS_KEY_ID="$(cat /keys/id)" AWS_SECRET_ACCESS_KEY="$(cat /keys/key)"; exec timeout -s TERM -k 6 68 /usr/bin/restic "$@"'


def epoch(t):
    parsed = datetime.fromisoformat(t.replace("Z", "+00:00"))
    return int((parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)).timestamp())


def inventory(rows, now):
    ids = set()
    points = []
    for r in rows:
        sid = r["id"]
        policy.need(
            r["hostname"] == "immich"
            and len(r["paths"]) == 4
            and set(r["paths"]) == PATHS
            and r.get("tags") == ["restore-candidate"]
            and re.fullmatch("[0-9a-f]{64}", sid)
            and sid not in ids
            and 0 < epoch(r["time"]) <= now + 5,
            "Unexpected Immich snapshot, path or tag",
        )
        ids.add(sid)
        points.append((epoch(r["time"]), sid))
    policy.need(0 < len(points) <= 256, "Unregistered repository inventory")
    return sorted(points)


def mature(points, now):
    days = {ts // 86400 for ts, _ in points}
    halves = {ts // 1800 for ts, _ in points}
    recent = max(halves)
    return (
        now - points[0][0] >= 30 * 86400
        and len(points) >= 48
        and set(range(max(days) - 29, max(days) + 1)) <= days
        and now - points[-1][0] < 3600
        and set(range(recent - 47, recent + 1)) <= halves
    )


def rootfile(p):
    st = p.lstat()
    policy.need(
        stat.S_ISREG(st.st_mode) and st.st_uid == 0 and st.st_nlink == 1 and not st.st_mode & 0o077,
        "Unexpected private file",
    )
    return p.read_bytes()


class Local:
    def __init__(self, folder):
        src = json.loads(rootfile(ETC / "immich-home-pilot.json"))
        for k, dst in (
            ("access_key", "id"),
            ("secret_key", "key"),
            ("restic_password", "password"),
            ("ca_cert", "ca.pem"),
        ):
            (folder / dst).write_text(src[k])
        policy.need(
            (folder / "ca.pem").read_bytes() == (ETC / "tls/ca.pem").read_bytes(),
            "Receiver CA changed",
        )
        self.folder = folder
        self.repo = REPO

    def call(self, *args, unlocked=True):
        cmd = [
            "/usr/local/bin/nerdctl",
            "--namespace",
            "k8s.io",
            "run",
            "--rm",
            "--pull=never",
            "--net=host",
            "--cap-drop=ALL",
            "--log-driver=none",
            "--read-only",
            "--security-opt=no-new-privileges",
            "--memory=512m",
            "--memory-swap=512m",
            "--pids-limit=64",
            "--ulimit",
            "core=0:0",
            "--tmpfs",
            "/tmp:rw,nosuid,nodev,noexec,size=192m",
            "--volume",
            str(self.folder) + ":/keys:ro",
            "--env",
            "AWS_EC2_METADATA_DISABLED=true",
            "--env",
            "AWS_DEFAULT_REGION=us-east-1",
            "--env",
            "RESTIC_PASSWORD_FILE=/keys/password",
            "--env",
            "RESTIC_CACERT=/keys/ca.pem",
            "--entrypoint",
            "/bin/sh",
            IMAGE,
            "-ec",
            COMMAND,
            "restic",
            "--no-cache",
            "--repo",
            self.repo,
        ]
        if unlocked:
            cmd.append("--no-lock")
        # Time-limit the actual process in its own container as well as the launcher.
        cp = subprocess.run(
            cmd + list(args),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=90,
        )
        policy.need(
            cp.returncode == 0 and len(cp.stdout) <= 4 * 1024**2,
            "Guarded local Restic operation failed",
        )
        return cp.stdout


def drill(now, feed):
    import check

    last = check.kube("cronjob", "immich", "immich-home-restore-status")
    uid = last["metadata"]["uid"]
    cli = ["kubectl", "--kubeconfig=/etc/kubernetes/admin.conf", "-n", "immich"]
    raw = subprocess.check_output(
        cli + ["get", "job", "-l", "soyspray.vip/purpose=immich-home-restore-status", "-o", "json"],
        timeout=15,
    )
    jobs = [
        j
        for j in json.loads(raw)["items"]
        if j.get("status", {}).get("succeeded") == 1
        and any(
            r.get("uid") == uid and r.get("controller")
            for r in j["metadata"].get("ownerReferences", [])
        )
    ]
    policy.need(
        jobs and now - epoch(last["status"]["lastSuccessfulTime"]) < 1200,
        "Restore status unavailable",
    )
    j = max(jobs, key=lambda x: x["status"]["completionTime"])
    raw = (
        subprocess.check_output(
            cli + ["logs", "job/" + j["metadata"]["name"], "-c", "aggregate-status", "--tail=1"],
            timeout=15,
        )
        .decode()
        .strip()
    )
    m = re.fullmatch(
        r"clock_and_schema_valid=True last_attempt_succeeded=True last_success_at=(\d+)", raw
    )
    return bool(
        m
        and 0 <= now - int(m[1]) <= 8 * 86400
        and feed["healthy"]
        and feed["week_ready"]
        and feed["space_ok"]
        and feed["clock_ok"]
        and 0 <= now - int(feed["updated_at"]) <= 1200
    )


def run(action):
    import check
    import space
    import watch
    from pilot import Api

    policy.need(
        socket.gethostname().split(".")[0] == HOST
        and os.geteuid() == 0
        and len(Path("/proc/swaps").read_text().splitlines()) == 1,
        "Wrong unswapped receiver",
    )
    now = int(time.time())
    limits = space.inspect()
    policy.need(
        all(row["reserve_ok"] for row in limits.values())
        and limits["inner"]["available_bytes"]
        > 256 * 1024**2 + limits["inner"]["total_bytes"] // 5,
        "Insufficient guarded compaction space",
    )
    cron = check.kube("cronjob", "immich", "immich-paired-backup-home")
    uid, generation = check.identity(cron)
    policy.need(not cron["status"].get("active"), "Local source is writing")
    m = STATE / "registered.json"
    with tempfile.TemporaryDirectory(dir="/dev/shm", prefix="soyspray-local-retention-") as tmp:
        local = Local(Path(tmp))
        cfg = json.loads(local.call("cat", "config"))
        expected = {
            "repository": cfg["id"],
            "source": uid,
            "generation": generation,
            "endpoint": REPO,
        }
        policy.need(
            cfg["version"] == 2 and re.fullmatch(r"[0-9a-f]{64}", cfg["id"]),
            "Unrecognized Restic repository",
        )
        points = inventory(json.loads(local.call("snapshots", "--json")), now)
        if not m.exists() and action == "register":
            fd = os.open(m, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "w") as f:
                json.dump(expected, f)
                f.flush()
                os.fsync(f.fileno())
        policy.need(
            json.loads(rootfile(m)) == expected, "Repository or paired source registration replaced"
        )
        status = "history-building"
        if mature(points, now):
            feed = json.loads(FEED.read_text())
            policy.need(
                drill(now, feed), "Wait for actual dated application restore, source week and space"
            )
            for capture, sid in (points[0], points[-1]):
                raw = local.call("dump", sid, "/backup/database/started-at").decode().strip()
                policy.need(
                    abs(epoch(raw) - capture) <= 1,
                    "Database and originals capture provenance differs",
                )
            if action == "apply":
                # Backup starts at 07/37; enter only the middle of the 07→37 window.
                until = (now // 3600) * 3600 + 34 * 60
                policy.need(
                    17 <= now // 60 % 60 <= 22 and until - now >= 600,
                    "Outside safe maintenance interval",
                )
                local.call("check")
                local.call("prune", "--dry-run", "--max-repack-size", "64M", unlocked=False)
                policy.need(
                    int(time.time()) + 180 < until
                    and not check.kube("cronjob", "immich", "immich-paired-backup-home")[
                        "status"
                    ].get("active"),
                    "Another capture or deadline",
                )
                local.call("prune", "--max-repack-size", "64M", unlocked=False)
                policy.need(
                    inventory(json.loads(local.call("snapshots", "--json")), int(time.time()))
                    == points,
                    "Snapshot catalog changed",
                )
                local.call("check")
                status = "compacted"
            else:
                status = "eligible"
        if action == "apply":
            watch.lease(Api(), "immich-paired", "retention", datetime.now(timezone.utc))
        return {
            "paired_snapshots": len(points),
            "verified_dates": len({t // 86400 for t, _ in points}),
            "status": status,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("register", "plan", "apply"))
    args = parser.parse_args()
    os.umask(0o077)
    sys.path.extend(["/usr/local/lib/soyspray-home-feed", "/opt/soyspray-durable-home-proof"])
    try:
        with (STATE / "worker.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            print(json.dumps(run(args.action)))
    except Exception as exc:
        print(
            "Paired local maintenance paused:",
            str(exc) if isinstance(exc, policy.Refused) else type(exc).__name__,
            file=sys.stderr,
        )
        sys.exit(1)
