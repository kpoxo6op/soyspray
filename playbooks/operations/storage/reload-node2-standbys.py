#!/usr/bin/env python3
"""One-shot, source-bound configuration reload for two stalled standby pods."""

import fcntl
import json
import os
import subprocess
import sys
from pathlib import Path

USER_HOME = Path.home()
LOCK = USER_HOME / ".local/state/soyspray/upgrade-232/live-maintenance.lock"
STATE = USER_HOME / ".local/state/soyspray/node-operations/20261212-evening"
TARGETS = (
    (
        "authentik",
        "authentik-postgresql",
        "629a6348-e4cf-4c11-bb1c-bf3abd536a2d",
        "authentik-postgresql-4",
        "authentik-postgresql-3",
        "6bf68d23-11ce-45e4-9dcd-da6577b5f26f",
        "7671630058247364631",
        "4aed8233-1e52-431d-a2cd-67353ef6e8b0",
    ),
    (
        "postgresql",
        "immich-db-a",
        "3636ad88-1e60-4a24-8d64-d82509dc00b5",
        "immich-db-a-3",
        "immich-db-a-1",
        "ca408558-95b2-4358-bb95-9989296d6891",
        "7636716030165340184",
        "e27714e7-d0eb-44a0-b90c-32a5d14bdda7",
    ),
)


def need(ok, why):
    if not ok:
        raise RuntimeError(why)


def run(*args, timeout=30):
    return subprocess.check_output(args, text=True, timeout=timeout).strip()


def kube(*args):
    return run("kubectl", "--request-timeout=15s", *args)


def get(ns, kind, name):
    return json.loads(kube("-n", ns, "get", kind, name, "-o", "json"))


def check(t):
    ns, name, uid, primary, podname, poduid, system, pvcuid = t
    cluster = get(ns, "clusters.postgresql.cnpg.io", name)
    need(
        cluster["metadata"]["uid"] == uid
        and cluster["status"]["currentPrimary"] == primary
        and cluster["status"]["targetPrimary"] == primary,
        f"{ns}: primary or cluster changed",
    )
    pod = get(ns, "pod", podname)
    need(
        pod["metadata"]["uid"] == poduid
        and not pod["metadata"].get("deletionTimestamp")
        and pod["spec"]["nodeName"] == "node-2"
        and pod["metadata"]["labels"]["cnpg.io/instanceRole"] == "replica"
        and any(
            o.get("controller") and o.get("uid") == uid for o in pod["metadata"]["ownerReferences"]
        )
        and pod["status"]["containerStatuses"][0]["state"].get("running")
        and not pod["status"]["containerStatuses"][0]["ready"],
        f"{ns}: standby changed or recovered",
    )
    claim = get(ns, "pvc", podname)
    need(
        claim["metadata"]["uid"] == pvcuid and claim["status"]["phase"] == "Bound",
        f"{ns}: PVC changed",
    )
    volume = get("longhorn-system", "volumes.longhorn.io", "pvc-" + pvcuid)
    need(
        volume["status"]["state"] == "attached"
        and volume["status"]["robustness"] == "healthy"
        and volume["status"]["currentNodeID"] == "node-2",
        f"{ns}: volume not healthy on node-2",
    )
    result = kube(
        "-n",
        ns,
        "exec",
        primary,
        "-c",
        "postgres",
        "--",
        "psql",
        "-XAtqw",
        "-d",
        "postgres",
        "-c",
        "SELECT pg_is_in_recovery(),(pg_control_system()).system_identifier",
    )
    need(result == "f|" + system, f"{ns}: actual primary changed")
    # Validate local config is unchanged since startup and the configured TLS path
    # reaches the actual primary. The connection string and error text stay in the pod.
    script = """import os,pathlib,subprocess,sys
p=pathlib.Path(os.environ["PGDATA"])
start=(p/"postmaster.pid").stat().st_mtime_ns
os.kill(int((p/"postmaster.pid").read_text().splitlines()[0]), 0)
assert all(f.stat().st_mtime_ns <= start for f in p.glob("*.conf"))
info=subprocess.check_output(["postgres","-D",str(p),"-C","primary_conninfo"],text=True).strip()
r=subprocess.run(["psql","-d",info,"-XAtq","-c","select pg_is_in_recovery()"],capture_output=True,text=True,timeout=10)
assert r.returncode == 0 and r.stdout.strip() == "f"
"""
    kube("-n", ns, "exec", podname, "-c", "postgres", "--", "python3", "-c", script)
    return pod["metadata"]["resourceVersion"]


def main():
    mode = sys.argv[1]
    need(mode in ("inspect", "apply"), "Unsupported action")
    with LOCK.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        policy = run(
            "ssh",
            "-o",
            "BatchMode=yes",
            "-o",
            "ConnectTimeout=5",
            "ubuntu@node-2",
            "sudo sh -c 'sha256sum /sys/kernel/security/apparmor/policy/profiles/cri-containerd.apparmor.d.*/raw_data'",
        )
        need(
            policy.split()[0] == "0cb03fff035fe9172b3aaed7e61b785138a94aa68c6c3f5ef5452f13afeee7b9",
            "Patched enforced AppArmor policy was not established",
        )
        versions = [check(t) for t in TARGETS]
        if mode == "inspect":
            print(
                "Both stalled standby identities, healthy volumes and primary connections verified"
            )
            return
        for target, version in zip(TARGETS, versions, strict=True):
            ns, _, _, _, podname, poduid, _, _ = target
            latest = get(ns, "pod", podname)
            need(
                latest["metadata"]["uid"] == poduid
                and latest["metadata"]["resourceVersion"] == version,
                f"{ns}: pod changed after inspection",
            )
            marker = STATE / ("node2-" + ns + "-standby-reload-after-policy-issued")
            fd = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(poduid + "\n")
                f.flush()
                os.fsync(f.fileno())
            directory = os.open(STATE, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
            kube(
                "-n",
                ns,
                "exec",
                podname,
                "-c",
                "postgres",
                "--",
                "pg_ctl",
                "reload",
                "-D",
                "/var/lib/postgresql/data/pgdata",
            )
            print(f"{ns}: requested one native standby configuration reload", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, KeyError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc)) from exc
