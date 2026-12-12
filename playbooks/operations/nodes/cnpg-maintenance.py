#!/usr/bin/env python3
"""Guarded planned CNPG switchovers and short-lived node-maintenance evidence."""

import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import tarfile
import time
from pathlib import Path

STATE = Path.home() / ".local/state/soyspray/node-operations/20261212-evening"
LOCK = Path.home() / ".local/state/soyspray/upgrade-232/live-maintenance.lock"
ARCHIVE = Path("/dev/shm/cnpg-plugin-127/plugin.tar.gz")
PLUGIN = Path("/dev/shm/cnpg-plugin-127/kubectl-cnpg")
ARCHIVE_SHA = "9c02007cf7203f0aca7de42f2495a645edad72eef8fe46b53b3a8715e870d127"
CLUSTERS = {
    "authentik": (
        "authentik-postgresql",
        "629a6348-e4cf-4c11-bb1c-bf3abd536a2d",
        "7671630058247364631",
    ),
    "postgresql": ("immich-db-a", "3636ad88-1e60-4a24-8d64-d82509dc00b5", "7636716030165340184"),
}


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def command(*args, input_text=None, timeout=30):
    return subprocess.check_output(args, input=input_text, text=True, timeout=timeout).strip()


def kube(*args):
    return command("kubectl", "--request-timeout=15s", *args)


def get(ns, kind, *args):
    return json.loads(kube("-n", ns, "get", kind, *args, "-o", "json"))


def sql(ns, pod, query):
    return kube(
        "-n",
        ns,
        "exec",
        pod,
        "-c",
        "postgres",
        "--",
        "psql",
        "-XAtqw",
        "-v",
        "ON_ERROR_STOP=1",
        "-d",
        "postgres",
        "-c",
        query,
    )


def ready(pod):
    return not pod["metadata"].get("deletionTimestamp") and any(
        c["type"] == "Ready" and c["status"] == "True" for c in pod["status"].get("conditions", [])
    )


def verify_plugin_binary():
    require(
        hashlib.sha256(ARCHIVE.read_bytes()).hexdigest() == ARCHIVE_SHA,
        "CNPG plugin archive digest differs",
    )
    with tarfile.open(ARCHIVE, "r:gz") as tar:
        member = tar.getmember("kubectl-cnpg")
        require(member.isfile(), "Unexpected CNPG plugin archive member")
        digest = hashlib.sha256(tar.extractfile(member).read()).hexdigest()
    require(
        hashlib.sha256(PLUGIN.read_bytes()).hexdigest() == digest and os.access(PLUGIN, os.X_OK),
        "CNPG executable differs from verified release archive",
    )


def control_plane(target):
    pods = get("cnpg-system", "pods")["items"]
    chosen = []
    for prefix in ("cnpg-operator-cloudnative-pg-", "barman-cloud-"):
        found = [p for p in pods if p["metadata"]["name"].startswith(prefix) and ready(p)]
        require(len(found) == 1, f"{prefix} must have one Ready pod")
        images = {
            "cnpg-operator-cloudnative-pg-": "ghcr.io/cloudnative-pg/cloudnative-pg:1.27.0",
            "barman-cloud-": "ghcr.io/cloudnative-pg/plugin-barman-cloud@sha256:563c680fe7fda3466ca2b1f55a1397ed2ddc9e760360107dd7724f1959c1a536",
        }
        require(
            len(found[0]["spec"]["containers"]) == 1
            and found[0]["spec"]["containers"][0]["image"] == images[prefix],
            f"{prefix} image changed",
        )
        node = found[0]["spec"]["nodeName"]
        require(
            node == "node-2"
            if prefix == "barman-cloud-" or target == "node-0"
            else node in ("node-0", "node-2"),
            f"{prefix} must be on a verified survivor",
        )
        chosen.append(found[0])
    endpoints = get("cnpg-system", "endpointslice", "-l", "kubernetes.io/service-name=barman-cloud")
    addresses = {
        a
        for item in endpoints["items"]
        for ep in item["endpoints"]
        if ep["conditions"].get("ready")
        for a in ep["addresses"]
    }
    require(addresses == {chosen[1]["status"]["podIP"]}, "Barman endpoint identity changed")
    svc = get("cnpg-system", "svc", "barman-cloud")["spec"]["clusterIP"]
    require(re.fullmatch(r"[0-9.]+", svc), "Unexpected Service address")
    cid = chosen[0]["status"]["containerStatuses"][0]["containerID"].removeprefix("containerd://")
    require(re.fullmatch(r"[0-9a-f]{64}", cid), "Unexpected operator container identity")
    script = """set -eu
pid=$(sudo crictl inspect "$1" | python3 -c 'import json,sys; print(json.load(sys.stdin)["info"]["pid"])')
sudo nsenter -t "$pid" -n timeout 5 bash -c '</dev/tcp/'"$2"'/9090'
"""
    command(
        "ssh",
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=5",
        "ubuntu@" + chosen[0]["spec"]["nodeName"],
        "bash",
        "-s",
        "--",
        cid,
        svc,
        input_text=script,
    )
    return {p["metadata"]["name"]: p["metadata"]["uid"] for p in chosen}


def confirmed_replay(ns, name, uid, system, primary, instances):
    # Freeze a durable primary watermark so ordinary new writes cannot move the
    # goalpost while the two synchronous standbys are being observed.
    watermark = sql(ns, primary, "SELECT pg_current_wal_flush_lsn()")
    require(re.fullmatch(r"[0-9A-F]+/[0-9A-F]+", watermark), f"{ns}: invalid WAL watermark")
    deadline = time.monotonic() + 20
    while True:
        cluster = get(ns, "clusters.postgresql.cnpg.io", name)
        require(
            cluster["metadata"]["uid"] == uid
            and cluster["status"]["currentPrimary"]
            == cluster["status"]["targetPrimary"]
            == primary,
            f"{ns}: primary or cluster changed while checking replay",
        )
        rows = sql(
            ns,
            primary,
            "SELECT application_name,state,sync_state,"
            f"pg_wal_lsn_diff(replay_lsn,'{watermark}'::pg_lsn) FROM pg_stat_replication",
        ).splitlines()
        replicas = {
            parts[0]: parts for parts in (row.split("|") for row in rows) if len(parts) == 4
        }
        try:
            caught_up = set(replicas) == set(instances) - {primary} and all(
                value[1] == "streaming" and value[2] in ("quorum", "sync") and int(value[3]) >= 0
                for value in replicas.values()
            )
        except ValueError:
            caught_up = False
        if caught_up and time.monotonic() <= deadline:
            require(
                sql(
                    ns,
                    primary,
                    "SELECT pg_is_in_recovery(),(pg_control_system()).system_identifier",
                )
                == "f|" + system,
                f"{ns}: actual primary changed while checking replay",
            )
            latest = get(ns, "clusters.postgresql.cnpg.io", name)
            require(
                latest["metadata"]["uid"] == uid
                and latest["status"]["currentPrimary"]
                == latest["status"]["targetPrimary"]
                == primary,
                f"{ns}: primary changed after checking replay",
            )
            live_pods = get(ns, "pods", "-l", "cnpg.io/cluster=" + name)["items"]
            live_pods = [
                p
                for p in live_pods
                if p["metadata"].get("labels", {}).get("cnpg.io/podRole") == "instance"
            ]
            require(
                {
                    p["metadata"]["name"]: (p["metadata"]["uid"], p["spec"]["nodeName"])
                    for p in live_pods
                }
                == {n: (p["metadata"]["uid"], p["spec"]["nodeName"]) for n, p in instances.items()}
                and all(ready(p) for p in live_pods),
                f"{ns}: instance identity or readiness changed while checking replay",
            )
            return watermark
        require(
            time.monotonic() < deadline,
            f"{ns}: both synchronous standbys did not reach the fixed WAL watermark",
        )
        time.sleep(1)


def inspect(ns, target):
    name, uid, system = CLUSTERS[ns]
    cluster = get(ns, "clusters.postgresql.cnpg.io", name)
    status, spec = cluster["status"], cluster["spec"]
    require(
        cluster["metadata"]["uid"] == uid
        and spec["instances"] == 3
        and status["currentPrimary"] == status["targetPrimary"]
        and status["readyInstances"] == 3
        and status["phase"] == "Cluster in healthy state"
        and spec["postgresql"]["synchronous"]
        == {"method": "any", "number": 1, "dataDurability": "required"},
        f"{ns}: cluster identity, health, or durability changed",
    )
    primary = status["currentPrimary"]
    pods = get(ns, "pods", "-l", "cnpg.io/cluster=" + name)["items"]
    pods = [p for p in pods if p["metadata"].get("labels", {}).get("cnpg.io/podRole") == "instance"]
    require(len(pods) == 3 and all(ready(p) for p in pods), f"{ns}: three Ready instances required")
    byname = {p["metadata"]["name"]: p for p in pods}
    require(
        primary in byname
        and {p["spec"]["nodeName"] for p in pods} == {"node-0", "node-1", "node-2"},
        f"{ns}: instances are not distributed across the three nodes",
    )
    require(
        all(
            any(
                o.get("controller") and o.get("uid") == uid
                for o in p["metadata"].get("ownerReferences", [])
            )
            for p in pods
        ),
        f"{ns}: instance ownership changed",
    )
    require(
        sql(ns, primary, "SELECT pg_is_in_recovery(),(pg_control_system()).system_identifier")
        == "f|" + system,
        f"{ns}: actual primary identity changed",
    )
    watermark = confirmed_replay(ns, name, uid, system, primary, byname)
    schedule = {"authentik": "authentik-postgresql-daily", "postgresql": "immich-db-daily-a"}[ns]
    schedule_obj = get(ns, "scheduledbackups.postgresql.cnpg.io", schedule)
    require(
        schedule_obj["spec"]["cluster"]["name"] == name
        and not schedule_obj["spec"].get("suspend", False),
        f"{ns}: backup schedule is suspended or changed",
    )
    backups = get(ns, "backups.postgresql.cnpg.io", "-l", "cnpg.io/scheduled-backup=" + schedule)[
        "items"
    ]
    now = dt.datetime.now(dt.timezone.utc)
    require(
        any(
            b.get("status", {}).get("phase") == "completed"
            and b["status"].get("stoppedAt")
            and b["status"].get("endWal")
            and b["spec"].get("cluster", {}).get("name") == name
            and b["spec"].get("pluginConfiguration", {}).get("name")
            == "barman-cloud.cloudnative-pg.io"
            and any(
                o.get("controller") and o.get("uid") == schedule_obj["metadata"]["uid"]
                for o in b["metadata"].get("ownerReferences", [])
            )
            and dt.timedelta(0)
            <= now - dt.datetime.fromisoformat(b["status"]["stoppedAt"].replace("Z", "+00:00"))
            < dt.timedelta(hours=26)
            for b in backups
        ),
        f"{ns}: no recent completed scheduled backup",
    )
    require(
        sql(
            ns,
            primary,
            "SELECT last_archived_time BETWEEN now()-interval '60 minutes' AND now() AND (last_failed_time IS NULL OR last_failed_time<last_archived_time) FROM pg_stat_archiver",
        )
        == "t",
        f"{ns}: recent WAL archive success not established",
    )
    eps = get(ns, "endpointslice", "-l", "kubernetes.io/service-name=" + name + "-rw")
    active = {
        ep["targetRef"]["name"]
        for item in eps["items"]
        for ep in item["endpoints"]
        if ep["conditions"].get("ready")
    }
    require(active == {primary}, f"{ns}: RW endpoint does not select actual primary")
    mapping = {
        n: {"uid": p["metadata"]["uid"], "node": p["spec"]["nodeName"]} for n, p in byname.items()
    }
    survivors = [n for n, p in byname.items() if p["spec"]["nodeName"] != target and n != primary]
    if byname[primary]["spec"]["nodeName"] == target:
        require(len(survivors) == 2, f"{ns}: no suitable primary survivor")
        preferred = next(
            (n for n in survivors if byname[n]["spec"]["nodeName"] == "node-2"), survivors[0]
        )
    else:
        require(len(survivors) == 1, f"{ns}: no independent standby on surviving node")
        preferred = primary
    return {
        "namespace": ns,
        "cluster": name,
        "uid": uid,
        "primary": primary,
        "preferred": preferred,
        "pods": mapping,
        "resourceVersion": cluster["metadata"]["resourceVersion"],
        "walWatermark": watermark,
    }


def gates(target):
    require(target in ("node-1", "node-0"), "Only the remaining node hops are supported")
    for marker in (
        ["foundation-reconciled", "node2-accepted", "monitoring-route-restored"]
        if target == "node-1"
        else ["node2-accepted", "node1-accepted", "node0-rotation-reconciled"]
    ):
        require(
            (STATE / marker).is_file() and (STATE / marker).stat().st_size > 0,
            f"Previous node acceptance missing: {marker}",
        )
    for node in ("node-0", "node-1", "node-2"):
        n = json.loads(kube("get", "node", node, "-o", "json"))
        require(
            not n["spec"].get("unschedulable")
            and any(
                c["type"] == "Ready" and c["status"] == "True" for c in n["status"]["conditions"]
            ),
            f"{node} is not Ready and schedulable",
        )
    for namespace, deployment in (
        ("authentik", "authentik-server"),
        ("authentik", "authentik-worker"),
        ("immich", "immich-server"),
    ):
        app = get(namespace, "deployment", deployment)
        require(
            app["status"].get("availableReplicas", 0) == app["spec"]["replicas"],
            f"{namespace}/{deployment}: application replicas unavailable",
        )
    for name in (
        "cnpg-operator",
        "authentik",
        "authentik-postgresql",
        "immich",
        "immich-db-active-a",
    ):
        app = get("argocd", "applications.argoproj.io", name)
        require(
            app["status"]["sync"]["status"] == "Synced"
            and app["status"]["health"]["status"] == "Healthy",
            f"{name}: Argo application not Synced and Healthy",
        )
    return {"control": control_plane(target), "clusters": [inspect(ns, target) for ns in CLUSTERS]}


def run():
    mode, target = sys.argv[1:3]
    require(mode in ("inspect", "apply", "check"), "Unsupported action")
    marker = STATE / (target.replace("-", "") + "-cnpg-ready")
    if mode == "check":
        proof = json.loads(marker.read_text())
        require(
            proof["target"] == target and 0 <= time.time() - proof["time"] < 600,
            "CNPG readiness evidence is stale",
        )
        current = gates(target)
        require(
            current["control"] == proof["control"]
            and all(x["primary"] == x["preferred"] for x in current["clusters"])
            and [(x["uid"], x["primary"], x["pods"]) for x in current["clusters"]]
            == [(x["uid"], x["primary"], x["pods"]) for x in proof["clusters"]],
            "CNPG readiness evidence no longer matches live state",
        )
        print(f"{target}: current CNPG readiness verified")
        return
    verify_plugin_binary()
    with LOCK.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        current = gates(target)
        if mode == "inspect":
            for item in current["clusters"]:
                print(
                    f"{item['namespace']}: current {item['primary']}, proposed {item['preferred']}"
                )
            return
        if marker.exists():
            previous = json.loads(marker.read_text())
            require(
                previous.get("target") == target
                and all(x["primary"] == x["preferred"] for x in current["clusters"]),
                "Existing readiness evidence conflicts with current primary placement",
            )
        for ns in CLUSTERS:
            current = gates(target)
            item = next(x for x in current["clusters"] if x["namespace"] == ns)
            if item["primary"] == item["preferred"]:
                continue
            latest = get(ns, "clusters.postgresql.cnpg.io", item["cluster"])
            require(
                latest["metadata"]["uid"] == item["uid"]
                and latest["metadata"]["resourceVersion"] == item["resourceVersion"]
                and latest["status"]["currentPrimary"]
                == latest["status"]["targetPrimary"]
                == item["primary"],
                f"{ns}: cluster changed after preflight; no switchover issued",
            )
            # Record intent before the single native call. An interrupted or uncertain
            # call must never be reissued while the old primary remains selected.
            issued = STATE / (target.replace("-", "") + "-" + ns + "-cnpg-promotion-issued")
            fd = os.open(issued, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(item["primary"] + " " + item["preferred"] + "\n")
                f.flush()
                os.fsync(f.fileno())
            directory = os.open(STATE, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
            command(
                str(PLUGIN), "-n", ns, "promote", item["cluster"], item["preferred"], timeout=90
            )
            deadline = time.monotonic() + 900
            while True:
                try:
                    after = gates(target)
                    result = next(x for x in after["clusters"] if x["namespace"] == ns)
                    if result["primary"] == item["preferred"]:
                        break
                except (RuntimeError, subprocess.SubprocessError, KeyError):
                    pass
                require(
                    time.monotonic() < deadline,
                    f"{ns}: switchover did not settle; inspect before retry",
                )
                time.sleep(10)
        final = gates(target)
        require(
            all(x["primary"] == x["preferred"] for x in final["clusters"]),
            "Primary still on target node",
        )
        final.update({"target": target, "time": time.time()})
        tmp = marker.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(final, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, marker)
        directory = os.open(STATE, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
        print(f"{target}: CNPG readiness evidence written")


if __name__ == "__main__":
    try:
        run()
    except (RuntimeError, subprocess.SubprocessError, OSError, KeyError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
