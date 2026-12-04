"""One-time Longhorn 1.10 manager remediation using the normal Eviction API."""

import argparse
import json
import re
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

NS = "longhorn-system"
NODES = {"node-0", "node-1", "node-2"}
SCHEDULES = {
    "*/30 * * * *",
    "15 14 * * *",
    "45 15 * * *",
    "40 5 * * *",
    "10,40 * * * *",
    "35 4 * * *",
    "5 16 * * *",
}
PROFILE = """set -o pipefail
curl -fsS --max-time 7 --max-filesize 3145728 'http://127.0.0.1:6060/debug/pprof/goroutine?debug=1' |
( n=0; header=0; many=0; hit=0
  while IFS= read -r line; do
    if [[ $line == "goroutine profile:"* ]]; then header=1; fi
    if [[ $line =~ ^([0-9]+)' @ ' ]]; then many=${BASH_REMATCH[1]}; hit=0; fi
    if [[ $line == *'BackupStoreTimer).Start'* && $hit == 0 ]]; then n=$((n+many)); hit=1; fi
  done
  [[ $header = 1 ]] && echo "$n" )"""


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def kube(*args, ns=NS, body=None):
    cmd = ["kubectl", "--kubeconfig=/etc/kubernetes/admin.conf", "--request-timeout=12s"]
    if ns:
        cmd.extend(["-n", ns])
    return subprocess.check_output(cmd + list(args), input=body, text=True, timeout=20).strip()


def get(kind, *args, ns=NS):
    return json.loads(kube("get", kind, *args, "-o", "json", ns=ns))


def items(kind, *args, ns=NS):
    return get(kind, *args, ns=ns)["items"]


def ready(pod):
    return (
        not pod["metadata"].get("deletionTimestamp")
        and pod["status"]["phase"] == "Running"
        and any(c["type"] == "Ready" and c["status"] == "True" for c in pod["status"]["conditions"])
    )


def clear_window(now, schedules):
    require(schedules == SCHEDULES, "Recheck the current Longhorn schedule")
    # Allow recent Jobs to appear and leave five full minutes for peer readiness.
    for offset in range(-2, 6):
        minute = now + timedelta(minutes=offset)
        for schedule in schedules:
            timing, hour, *_ = schedule.split()
            hits = {0, 30} if timing == "*/30" else {int(s) for s in timing.split(",")}
            if minute.minute in hits and (hour == "*" or int(hour) == minute.hour):
                return False
    return True


def idle():
    require(
        all(b["status"].get("state") == "Completed" for b in items("backups.longhorn.io")),
        "Incomplete Longhorn backup",
    )
    for volume in items("volumes.longhorn.io"):
        state = volume["status"]
        require(
            state["state"] == "detached"
            or (state["state"] == "attached" and state["robustness"] == "healthy"),
            "Volume in transition",
        )
    for engine in items("engines.longhorn.io"):
        s = engine["status"]
        require(
            not s.get("rebuildStatus")
            or all(
                not x.get("isRebuilding") and x.get("state") == "complete"
                for x in s["rebuildStatus"].values()
            ),
            "Rebuild in progress",
        )
        for field, flag in [("restoreStatus", "isRestoring"), ("purgeStatus", "isPurging")]:
            require(
                all(not x.get(flag) for x in (s.get(field) or {}).values()),
                "Engine recovery in progress",
            )
        require(
            all(
                x.get("state") in ("complete", "completed")
                for x in (s.get("backupStatus") or {}).values()
            ),
            "Engine backup outstanding",
        )
    require(
        not any(j.get("status", {}).get("active") for j in items("jobs")), "Longhorn job running"
    )


def webhook_lock_safe(holder, action):
    # Longhorn releases the initialization lease after the webhook server starts.
    if not holder:
        return True
    return holder in NODES and (action == "verify" or holder != "node-2")


def inspection(original, action):
    ds = get("daemonset", "longhorn-manager")
    require(
        all(
            ds["status"][key] == 3
            for key in (
                "desiredNumberScheduled",
                "updatedNumberScheduled",
                "numberReady",
                "numberAvailable",
            )
        ),
        "Manager rollout or peer unavailable",
    )
    pods = {x["spec"]["nodeName"]: x for x in items("pod", "-l", "app=longhorn-manager")}
    require(
        set(pods) == NODES and all(ready(x) for x in pods.values()), "Manager readiness changed"
    )
    for pod in pods.values():
        require(
            pod["metadata"]["ownerReferences"][0]["uid"] == ds["metadata"]["uid"]
            and pod["spec"]["containers"][0]["image"] == "longhornio/longhorn-manager:v1.10.0",
            "Manager ownership or version changed",
        )
    victim = pods["node-2"]["metadata"]
    require(
        (victim["uid"] != original) if action == "verify" else (victim["uid"] == original),
        "Original manager identity does not match the requested phase",
    )
    active = {
        x["metadata"]["name"]: x["status"]["ownerID"]
        for x in items("backuptargets.longhorn.io")
        if x["spec"].get("backupTargetURL") and x["status"].get("available")
    }
    require(
        active == {"critical-s3": "node-0", "seagate-home": "node-0"},
        "Target availability or ownership changed",
    )
    lease = get("lease", "longhorn-manager-webhook-lock")
    require(
        webhook_lock_safe(lease["spec"].get("holderIdentity"), action),
        "Unexpected webhook initialization lock holder",
    )
    for svc in ["longhorn-admission-webhook", "longhorn-backend", "longhorn-recovery-backend"]:
        slices = items("endpointslices", "-l", "kubernetes.io/service-name=" + svc)
        nodes = {
            e.get("nodeName")
            for s in slices
            for e in s["endpoints"]
            if e["conditions"].get("ready")
        }
        require(nodes == NODES, "Manager service peers are not ready")
    timers = {
        node: int(
            kube(
                "exec", p["metadata"]["name"], "-c", "longhorn-manager", "--", "bash", "-c", PROFILE
            )
        )
        for node, p in pods.items()
    }
    require(
        timers == {"node-0": 2, "node-1": 0, "node-2": int(action != "verify")},
        "Timer signatures changed",
    )
    print("Target owners and timers verified", timers, flush=True)
    return victim


def evict(victim):
    proof = json.loads(
        Path("/var/lib/soyspray-cnpg-home/authentik-fresh-20261204-proof.json").read_text()
    )
    require(
        proof.get("scratch_released") is True
        and proof.get("postgres_stop", {}).get("post_base_marker") is True,
        "Fresh isolated Authentik restore required",
    )
    for n in ("authentik-postgresql", "home-authentik-continuous"):
        db = get("cluster.postgresql.cnpg.io", n, ns="authentik")
        require(
            db["status"].get("readyInstances") == db["spec"]["instances"]
            and db["status"]["phase"] == "Cluster in healthy state",
            "Database not healthy",
        )
    schedules = {x["spec"]["cron"] for x in items("recurringjobs.longhorn.io")}
    require(clear_window(datetime.now(timezone.utc), schedules), "Too close to a recovery job")
    node = get("node", "node-2", ns=None)
    require(
        not node["spec"].get("unschedulable") and not node["spec"].get("taints"),
        "Target scheduling changed",
    )
    conditions = {c["type"]: c["status"] for c in node["status"]["conditions"]}
    require(
        conditions.get("Ready") == "True"
        and all(
            conditions.get(k) == "False" for k in ("DiskPressure", "MemoryPressure", "PIDPressure")
        ),
        "Target node unavailable or under pressure",
    )
    ims = [
        im for im in items("instancemanagers.longhorn.io") if im["spec"].get("nodeID") == "node-2"
    ]
    require(
        len(ims) == 1
        and ims[0]["spec"]["dataEngine"] == "v1"
        and ims[0]["status"].get("currentState") == "running"
        and ready(get("pod", ims[0]["metadata"]["name"])),
        "Target instance-manager is not healthy",
    )
    images = {name for image in node["status"]["images"] for name in image["names"]}
    require(
        all(
            "docker.io/longhornio/" + img + ":v1.10.0" in images
            for img in ("longhorn-manager", "longhorn-share-manager")
        ),
        "Manager image not cached",
    )
    idle()
    name = victim["name"]
    path = f"/api/v1/namespaces/{NS}/pods/{name}/eviction"
    body = json.dumps(
        {
            "apiVersion": "policy/v1",
            "kind": "Eviction",
            "metadata": {"name": name, "namespace": NS},
            "deleteOptions": {
                "preconditions": {
                    "uid": victim["uid"],
                    "resourceVersion": victim["resourceVersion"],
                }
            },
        }
    )
    kube("create", "--raw", path + "?dryRun=All", "-f", "-", body=body)
    kube("create", "--raw", path, "-f", "-", body=body)
    print("The single guarded eviction was accepted", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["inspect", "evict", "verify"])
    parser.add_argument("uid")
    args = parser.parse_args()
    require(re.fullmatch("[a-f0-9-]{36}", args.uid), "Expected original Pod UID")
    candidate = inspection(args.uid, args.action)
    if args.action == "evict":
        evict(candidate)
