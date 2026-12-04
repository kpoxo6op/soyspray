"""Opt one allowlisted, UID-bound volume into an independently scheduled Longhorn snapshot job."""

import argparse
import json
import re
import subprocess
import time
from datetime import datetime, timezone

LH = "longhorn-system"
NS = "lh-home-boys-parallel"
STAGE_NS = "lh-home-stage-a"
STAGE_UID = "4afed6ee-b3bb-4222-a7a8-1b4e4d74a481"
BOYS_UID = "0283d8b0-df1b-4755-816b-55a629268beb"
# Expand only after a source-specific recovery proof, replica headroom and an approved binding.
SOURCES = {"boys": ("boys", "boys-data", BOYS_UID, 3)}
STAGE = (STAGE_NS, "lh-home-stage-a-seed", STAGE_UID, 1)
HOME_JOB = "seagate-home-src"
STAGE_JOB = "seagate-src-test"
OWNER = {"soyspray.vip/home-source-schedule": "v1"}
MARK = "soyspray-home-source"
SCHEDULE = "10,40 * * * *"
MODE = "independent-source-policy"
IMAGE = "python:3.13-alpine@sha256:399babc8b49529dabfd9c922f2b5eea81d611e4512e3ed250d75bd2e7683f4b0"


def need(test, message):
    if not test:
        raise RuntimeError(message)


def kube(*args, ns=LH, data=None):
    cmd = ["kubectl", "--kubeconfig=/etc/kubernetes/admin.conf", "--request-timeout=20s"]
    if ns:
        cmd += ["-n", ns]
    call = subprocess.run(
        cmd + list(args),
        input=json.dumps(data) if data is not None else None,
        text=True,
        capture_output=True,
        timeout=35,
    )
    need(
        call.returncode == 0,
        "kubectl failed: " + " ".join(str(a) for a in args[:2]) + " " + call.stderr[:300],
    )
    return json.loads(call.stdout) if call.stdout.strip() else None


def get(kind, name, ns=LH):
    return kube("get", kind, name, "--ignore-not-found", "-o", "json", ns=ns)


def items(kind, selector=None, ns=LH):
    flags = ["-l", selector] if selector else []
    return kube("get", kind, *flags, "-o", "json", ns=ns)["items"]


def create(kind, api, name, ns, **fields):
    return kube(
        "create",
        "-f",
        "-",
        "-o",
        "json",
        ns=ns,
        data={
            "kind": kind,
            "apiVersion": api,
            "metadata": {"name": name, "namespace": ns, "labels": OWNER},
            **fields,
        },
    )


def owned(obj):
    need(
        obj and all(obj["metadata"].get("labels", {}).get(k) == v for k, v in OWNER.items()),
        "Expected owned source-schedule resource",
    )
    return obj


def receipt(name, ns, data):
    obj = get("cm", name, ns) or create("ConfigMap", "v1", name, ns, immutable=True, data=data)
    need(owned(obj).get("immutable") and obj["data"] == data, "Mismatched immutable evidence")
    return obj


def wait(fn, description, seconds=420):
    stop = time.monotonic() + seconds
    while True:
        result = fn()
        if result:
            return result
        need(time.monotonic() < stop, "Timed out waiting for " + description)
        time.sleep(4)


def group(job):
    return "recurring-job-group.longhorn.io/" + job


def verify_members(job, permitted):
    for label in (group(job), "recurring-job.longhorn.io/" + job):
        selected = items("volumes.longhorn.io", label + "=enabled")
        need(all(o["metadata"]["name"] in permitted for o in selected), "Unexpected job member")
    for obj in items("recurringjobs.longhorn.io"):
        if job in obj["spec"].get("groups", []):
            need(obj["metadata"]["name"] == job and owned(obj), "Group reused by another job")


def spec(job):
    return {
        "name": job,
        "cron": {
            "seagate-mqtt-src": "5 16 * * *",
            "seagate-jf-src": "35 4 * * *",
            "seagate-ha-src": "40 5 * * *",
        }.get(job, SCHEDULE),
        "groups": [job],
        "task": "snapshot-force-create",
        "retain": 2,
        "concurrency": 1,
        "labels": {MARK: job},
    }


def job_config(job, install=False):
    obj = get("recurringjobs.longhorn.io", job)
    if not obj and install:
        obj = create("RecurringJob", "longhorn.io/v1beta2", job, LH, spec=spec(job))
    need(
        owned(obj)
        and all(obj["spec"].get(k) == v for k, v in spec(job).items())
        and not obj["spec"].get("parameters"),
        "Unexpected native recurring job",
    )
    return obj


def binding(entry, *, parallel=True):
    ns, claim, uid, replicas = entry
    pvc = get("pvc", claim, ns)
    vol = "pvc-" + uid
    pv = get("pv", vol, "")
    need(
        pvc
        and pv
        and pvc["metadata"]["uid"] == uid
        and pvc["spec"]["volumeName"] == vol
        and pv["spec"]["claimRef"]["uid"] == uid
        and pv["spec"]["claimRef"]["namespace"] == ns
        and pv["spec"]["claimRef"]["name"] == claim
        and pv["spec"]["csi"]["driver"] == "driver.longhorn.io"
        and pv["spec"]["csi"]["volumeHandle"] == vol,
        "Unrecognized source binding",
    )
    v = get("volumes.longhorn.io", vol)
    need(
        v and v["spec"]["numberOfReplicas"] == replicas and v["spec"]["dataEngine"] == "v1",
        "Source replica count/engine differs",
    )
    if entry == STAGE:
        need(
            pvc["metadata"]["labels"].get("soyspray.vip/longhorn-home-run") == "stage-a"
            and v["spec"]["backupTargetName"] == "seagate-home",
            "Unrecognized synthetic source",
        )
    else:
        need(
            v["spec"]["freezeFilesystemForSnapshot"] == "enabled"
            and (
                not parallel
                or (
                    v["spec"]["backupTargetName"] == "critical-s3"
                    and v["metadata"]["labels"].get("recurring-job-group.longhorn.io/critical")
                    == "enabled"
                )
            ),
            "Production protection differs",
        )
    return v


def room(entry, v):
    vol = v["metadata"]["name"]
    need(
        v["status"]["state"] == "attached" and v["status"]["robustness"] == "healthy",
        "Require an attached healthy volume",
    )
    engine = [
        e
        for e in items("engines.longhorn.io", "longhornvolume=" + vol)
        if e["status"].get("currentState") == "running"
    ]
    need(len(engine) == 1, "Require one active engine")
    st = engine[0]["status"]
    modes = st.get("replicaModeMap", {})
    need(
        len(modes) == entry[3] and set(modes.values()) == {"RW"} and not st.get("snapshotsError"),
        "Unhealthy engine or replica",
    )
    chain = [s for s in st["snapshots"] if s != "volume-head"]
    limit = min(v["spec"]["snapshotMaxCount"], st["snapshotMaxCount"])
    # Include removed/hidden chains. Reserve 2 retained + one in creation and
    # two AWS positions for half-hourly plus daily work, even if schedules slip.
    need(len(chain) + 3 + 2 <= limit, "Insufficient native snapshot slots")
    sizes = int(v["spec"]["size"])
    configured = int(v["spec"].get("snapshotMaxSize") or 0)
    need(
        not configured or configured - int(v["status"]["actualSize"]) >= 3 * sizes,
        "Insufficient snapshot byte limit",
    )
    disks = {}
    for n in items("nodes.longhorn.io"):
        for d in n["status"].get("diskStatus", {}).values():
            disks[(n["metadata"]["name"], d["diskUUID"])] = d
    minimum = int(get("settings.longhorn.io", "storage-minimal-available-percentage")["value"])
    for replica in modes:
        r = get("replicas.longhorn.io", replica)["spec"]
        d = disks[(r["nodeID"], r["diskID"])]
        need(
            d["storageAvailable"] - d["storageMaximum"] * minimum // 100 >= 3 * sizes,
            "Insufficient real free space above the Longhorn floor on a source replica",
        )
    return {"engine_snapshots": len(chain), "native_limit": limit, "replicas_rw": len(modes)}


def member(v, job, enable):
    labels = v["metadata"]["labels"]
    key = group(job)
    desired = "enabled" if enable else None
    if labels.get(key) == desired:
        return
    need(labels.get(key) in (None, "enabled"), "Unexpected source group value")
    p = [
        {"op": "test", "path": "/metadata/uid", "value": v["metadata"]["uid"]},
        {"op": "test", "path": "/metadata/labels", "value": labels},
        {"op": "test", "path": "/spec", "value": v["spec"]},
    ]
    dst = "/metadata/labels/" + key.replace("/", "~1")
    p += (
        [{"op": "add", "path": dst, "value": "enabled"}]
        if enable
        else [{"op": "remove", "path": dst}]
    )
    out = kube(
        "patch",
        "volumes.longhorn.io",
        v["metadata"]["name"],
        "--type=json",
        "--patch-file=/dev/stdin",
        "-o",
        "json",
        data=p,
    )
    expect = dict(labels)
    if enable:
        expect[key] = "enabled"
    else:
        expect.pop(key)
    need(
        out["metadata"]["labels"] == expect and out["spec"] == v["spec"], "Unexpected postcondition"
    )


def points(volume, job):
    result = []
    for s in items("snapshots.longhorn.io", "longhornvolume=" + volume):
        st = s.get("status", {})
        if (
            s["spec"]["volume"] == volume
            and st.get("readyToUse")
            and not st.get("markRemoved")
            and not s["metadata"].get("deletionTimestamp")
            and st.get("labels", {}).get("RecurringJob") == job
            and st["labels"].get(MARK) == job
        ):
            result.append((st["creationTime"], s["metadata"]["uid"], s["metadata"]["name"]))
    return sorted(result)


def stage_pod():
    stage_ns, claim, _, _ = STAGE
    name = "source-schedule-readcheck"
    expected = f"soyspray-longhorn-pilot-v1 {get('namespace', stage_ns, '')['metadata']['uid']} pvc-{STAGE_UID}\n"
    script = (
        "from pathlib import Path\nimport time\nassert Path('/seed/pilot').read_bytes()=="
        + repr(expected.encode())
        + "\nPath('/tmp/ready').touch()\ntime.sleep(900)"
    )
    podspec = {
        "restartPolicy": "Never",
        "automountServiceAccountToken": False,
        "enableServiceLinks": False,
        "activeDeadlineSeconds": 1000,
        "securityContext": {
            "runAsUser": 1000,
            "runAsGroup": 1000,
            "runAsNonRoot": True,
            "seccompProfile": {"type": "RuntimeDefault"},
        },
        "volumes": [
            {"name": "seed", "persistentVolumeClaim": {"claimName": claim, "readOnly": True}},
            {"name": "tmp", "emptyDir": {"medium": "Memory", "sizeLimit": "1Mi"}},
        ],
        "containers": [
            {
                "name": "verify",
                "image": IMAGE,
                "command": ["python", "-c", script],
                "securityContext": {
                    "readOnlyRootFilesystem": True,
                    "allowPrivilegeEscalation": False,
                    "capabilities": {"drop": ["ALL"]},
                },
                "readinessProbe": {
                    "exec": {"command": ["test", "-f", "/tmp/ready"]},
                    "periodSeconds": 2,
                },
                "resources": {
                    "requests": {"cpu": "5m", "memory": "12Mi"},
                    "limits": {"cpu": "50m", "memory": "32Mi"},
                },
                "volumeMounts": [
                    {"name": "seed", "mountPath": "/seed", "readOnly": True},
                    {"name": "tmp", "mountPath": "/tmp"},
                ],
            }
        ],
    }
    obj = get("pod", name, stage_ns) or create("Pod", "v1", name, stage_ns, spec=podspec)
    c = owned(obj)["spec"]["containers"]
    need(
        c[0]["command"] == podspec["containers"][0]["command"]
        and c[0]["image"] == IMAGE
        and obj["spec"]["volumes"][0] == podspec["volumes"][0]
        and not obj["spec"]["automountServiceAccountToken"],
        "Unexpected synthetic reader",
    )

    def ready():
        st = get("pod", name, stage_ns)["status"]
        need(
            st.get("phase") not in ("Failed", "Succeeded"),
            "Canary holder ended; run stage-pause and retry",
        )
        return any(v.get("ready") for v in st.get("containerStatuses", []))

    wait(ready, "known synthetic bytes on read-only seed")
    return obj


def remove_pod():
    obj = get("pod", "source-schedule-readcheck", STAGE_NS)
    if obj:
        owned(obj)
        # Delete with both UID and resourceVersion preconditions, preserving a replacement.
        from kubernetes import client, config

        config.load_kube_config("/etc/kubernetes/admin.conf", persist_config=False)
        client.CoreV1Api().delete_namespaced_pod(
            obj["metadata"]["name"],
            STAGE_NS,
            body=client.V1DeleteOptions(
                preconditions=client.V1Preconditions(
                    uid=obj["metadata"]["uid"], resource_version=obj["metadata"]["resourceVersion"]
                )
            ),
        )


def stage(attempt):
    job = STAGE_JOB
    v = binding(STAGE)
    vol = v["metadata"]["name"]
    verify_members(job, {vol})
    previous = get("cm", "source-schedule-canary-v1", LH)
    if previous:
        need(
            owned(previous).get("immutable")
            and previous["data"]["jobUID"] == job_config(job)["metadata"]["uid"],
            "Existing canary evidence mismatch",
        )
        member(v, job, False)
        remove_pod()
        return
    policies = items("networkpolicy", ns=STAGE_NS)
    need(
        len(policies) == 1
        and policies[0]["spec"] == {"podSelector": {}, "policyTypes": ["Ingress", "Egress"]},
        "Require the isolated synthetic namespace",
    )
    stage_pod()
    room(STAGE, binding(STAGE))
    j = job_config(job, True)
    member(binding(STAGE), job, True)
    cron = wait(lambda: get("cronjob", job), "native controller CronJob")
    need(
        cron["spec"]["schedule"] == SCHEDULE
        and not cron["spec"].get("suspend")
        and any(ref["uid"] == j["metadata"]["uid"] for ref in cron["metadata"]["ownerReferences"]),
        "Unexpected controller CronJob",
    )
    seen = []
    for i in range(3):
        name = f"{job}-{attempt}-{i + 1}"
        target = get("job", name)
        if target is None:
            verify_members(job, {vol})
            target = create("Job", "batch/v1", name, LH, spec=cron["spec"]["jobTemplate"]["spec"])
        owned(target)

        def done(job_name=name):
            st = get("job", job_name)["status"]
            need(
                not any(
                    x["type"] == "Failed" and x["status"] == "True"
                    for x in st.get("conditions", [])
                ),
                "Native synthetic qualification failed",
            )
            return st.get("succeeded", 0) > 0

        wait(done, "native canary job")
        historical = get("cm", name, LH)
        if historical:
            evidence = owned(historical)["data"]
        else:
            status = get("job", name)["status"]
            started = status["startTime"]
            ended = status["completionTime"]
            matches = wait(
                lambda started=started, ended=ended: [
                    point
                    for point in points(vol, job)
                    if started <= point[0] <= ended and point[1] not in seen
                ],
                "labelled Ready snapshot within the canary execution window",
            )
            need(len(matches) == 1, "Ambiguous native canary capture window")
            evidence = {"snapshotUID": matches[-1][1], "jobUID": target["metadata"]["uid"]}
            receipt(name, LH, evidence)
        need(
            evidence["jobUID"] == target["metadata"]["uid"] and evidence["snapshotUID"] not in seen,
            "Three distinct scratch captures required",
        )
        seen.append(evidence["snapshotUID"])
    current = wait(
        lambda: (
            (p if 0 < len(p) <= 2 and seen[0] not in {s[1] for s in p} else None)
            if (p := points(vol, job))
            else None
        ),
        "job-scoped retain=2",
    )
    need(seen[-1] in {s[1] for s in current}, "Latest canary point missing")
    receipt(
        "source-schedule-canary-v1",
        LH,
        {
            "jobUID": j["metadata"]["uid"],
            "source": vol,
            "threeDistinctPoints": "true",
            "retain": "2",
            "policy": SCHEDULE,
        },
    )
    member(binding(STAGE), job, False)
    remove_pod()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        choices=["inspect", "stage", "stage-pause", "enroll", "activate", "pause", "guard"],
    )
    parser.add_argument("source", choices=SOURCES)
    parser.add_argument("attempt", nargs="?", default="first")
    args = parser.parse_args()
    need(re.fullmatch(r"[a-z][a-z0-9]{0,11}", args.attempt), "Invalid canary attempt")
    entry = SOURCES[args.source]
    if args.action == "stage":
        stage(args.attempt)
        print("Native three-point synthetic proof verified")
        return
    if args.action == "stage-pause":
        member(binding(STAGE), STAGE_JOB, False)
        remove_pod()
        return
    v = binding(entry, parallel=args.action not in ("guard", "pause"))
    allowed = {"pvc-" + e[2] for e in SOURCES.values()}
    verify_members(HOME_JOB, allowed)
    if args.action == "pause":
        member(v, HOME_JOB, False)
        print("Source generation paused; existing archives and consumer selection preserved")
        return
    if args.action == "guard":
        if v["metadata"]["labels"].get(group(HOME_JOB)) == "enabled":
            try:
                job_config(HOME_JOB)
                room(entry, v)
            except (RuntimeError, KeyError, TypeError, subprocess.TimeoutExpired):
                member(v, HOME_JOB, False)
                raise
        return
    space = room(entry, v)
    if args.action == "inspect":
        print(json.dumps(space))
        return
    proof = owned(get("cm", "source-schedule-canary-v1", LH))
    need(
        proof.get("immutable")
        and proof["data"]
        == {
            "jobUID": job_config(STAGE_JOB)["metadata"]["uid"],
            "source": "pvc-" + STAGE_UID,
            "threeDistinctPoints": "true",
            "retain": "2",
            "policy": SCHEDULE,
        },
        "Synthetic qualification required",
    )
    # Only the Boys consumer has an implemented source-specific proof.
    need(entry == SOURCES["boys"], "No application verifier for this source")
    need(get("namespace", NS, ""), "Boys application proof namespace missing")

    def tested(r):
        if not r["metadata"]["name"].startswith("verified-") or not r.get("immutable"):
            return False
        b = get(
            "backups.longhorn.io",
            "backup-boys-local-" + r["metadata"]["name"].removeprefix("verified-"),
        )
        d = r.get("data", {})
        return (
            b
            and b["metadata"]["uid"] == d.get("backupUID")
            and b.get("status", {}).get("state") == "Completed"
            and b["status"].get("backupTargetName") == "seagate-home"
            and d.get("source") == v["metadata"]["name"]
            and b["status"].get("labels", {}).get("soyspray-sha256") == d.get("sha256")
        )

    need(
        any(tested(r) for r in items("cm", "soyspray.vip/stream=boys-parallel", NS)),
        "Require a completed, application-verified home archive",
    )
    j = job_config(HOME_JOB, args.action == "enroll")
    if args.action == "enroll":
        member(v, HOME_JOB, True)
        return
    need(v["metadata"]["labels"].get(group(HOME_JOB)) == "enabled", "Source has not enrolled")
    p = points(v["metadata"]["name"], HOME_JOB)
    need(
        p
        and 0
        <= (
            datetime.now(timezone.utc) - datetime.fromisoformat(p[-1][0].replace("Z", "+00:00"))
        ).total_seconds()
        < 1800,
        "Await a fresh independently scheduled point before switching selection",
    )
    receipt(
        MODE, NS, {"source": v["metadata"]["name"], "job": HOME_JOB, "jobUID": j["metadata"]["uid"]}
    )
    print("Independent source selection enabled")


if __name__ == "__main__":
    main()
