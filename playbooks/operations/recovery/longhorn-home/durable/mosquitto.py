"""Qualify one real broker archive and optionally check each independent daily point."""

import argparse
import fcntl
import hashlib
import json
import re
import socket
from datetime import datetime, timezone
from pathlib import Path

import capacity
import source_schedule as schedule
from operation import (
    CLAIMS,
    HANDLES,
    HERE,
    LH,
    MIB,
    TAG,
    TARGET,
    Api,
    Durable,
    Pilot,
    PilotError,
    age,
    check_installed_boys_policy,
    complete,
    inspect,
    list_resources,
    matches,
    original,
    path,
    require,
    wait,
)

CLAIM = "mosquitto-data"
C = CLAIMS[CLAIM]
JOB = "seagate-mqtt-src"
STREAM = {"soyspray.vip/durable-stream": CLAIM}
WINDOW = "mosquitto-daily-enrollment"
MAX_POINTS = 32
ATTEMPT = 174 * MIB  # 100 MiB logical + 10% growth + 64 MiB metadata, per distinct full archive.


def image(api):
    rows = api.request("GET", path("Pod", C["namespace"]))["items"]
    candidates = [
        c["imageID"]
        for p in rows
        if not p["metadata"].get("deletionTimestamp")
        and any(
            v.get("persistentVolumeClaim", {}).get("claimName") == CLAIM
            for v in p["spec"].get("volumes", [])
        )
        for c in p.get("status", {}).get("containerStatuses", [])
        if c["name"] == "mosquitto" and c.get("ready")
    ]
    require(
        len(candidates) == 1
        and re.fullmatch(
            r"(?:(?:docker[.]io/)?library/)?eclipse-mosquitto@sha256:[a-f0-9]{64}", candidates[0]
        ),
        "One Ready digest-pinned source broker required",
    )
    return candidates[0]


def broker_check(op, handle, archive, rec, tree, role="restore"):
    claim = op.ns + "-" + role
    pvc = op.api.get("PersistentVolumeClaim", claim, op.ns)
    require(
        pvc
        and matches(op.labels, pvc["metadata"].get("labels", {}))
        and op.volume(pvc, claim, archive["url"]) == handle
        and handle not in HANDLES,
        "Require the exact scratch restore bound to the completed native archive",
    )
    identity = op.ticket("broker-runtime") or op.ticket(
        "broker-runtime", {"image": rec.get("broker-image") or image(op.api)}
    )
    proc = {
        "name": "broker",
        "image": identity["image"],
        "command": ["sh", "-ec", (HERE / "mosquitto-server.sh").read_text()],
        "livenessProbe": {
            "exec": {"command": ["sh", "-c", "test ! -e /work/restart && test ! -e /work/done"]},
            "periodSeconds": 2,
            "failureThreshold": 1,
        },
        "securityContext": {
            "readOnlyRootFilesystem": True,
            "allowPrivilegeEscalation": False,
            "capabilities": {"drop": ["ALL"]},
        },
        "resources": {
            "requests": {"cpu": "20m", "memory": "64Mi"},
            "limits": {"cpu": "500m", "memory": "384Mi"},
        },
        "volumeMounts": [
            {"name": "source", "mountPath": "/source", "readOnly": True},
            {"name": "tmp", "mountPath": "/work"},
            {"name": "tmp", "mountPath": "/var/lib/mosquitto"},
            {"name": "tmp", "mountPath": "/etc/mosquitto"},
            {"name": "tmp", "mountPath": "/var/log/mosquitto"},
        ],
    }
    source_pv = op.api.get("PersistentVolume", handle)
    require(
        source_pv["spec"]["claimRef"]["uid"] == pvc["metadata"]["uid"], "Scratch PV was replaced"
    )
    name = "broker-recovery"
    spec = {
        "restartPolicy": "OnFailure",
        "automountServiceAccountToken": False,
        "enableServiceLinks": False,
        "activeDeadlineSeconds": 160,
        "securityContext": {
            "runAsUser": 1883,
            "runAsGroup": 1883,
            "runAsNonRoot": True,
            "seccompProfile": {"type": "RuntimeDefault"},
        },
        "volumes": [
            {"name": "source", "persistentVolumeClaim": {"claimName": claim, "readOnly": True}},
            {"name": "tmp", "emptyDir": {"medium": "Memory", "sizeLimit": "256Mi"}},
        ],
        "containers": [
            proc,
            {
                **proc,
                "name": "client",
                "command": ["sh", "-ec", (HERE / "mosquitto-check.sh").read_text()],
                "livenessProbe": None,
                "volumeMounts": [{"name": "tmp", "mountPath": "/work"}],
            },
        ],
    }
    # Co-locate with the RWO volume's already running hash reader; no fsGroup or production mount.
    digest = op.api.get("Pod", claim + "-hash", op.ns)
    require(
        digest
        and matches(op.labels, digest["metadata"].get("labels", {}))
        and digest["spec"].get("nodeName"),
        "Bound read-only digest verifier required",
    )
    spec["nodeName"] = digest["spec"]["nodeName"]
    # The restored claim is always mounted read-only. The broker works only on its private copy.
    pod = op.api.ensure(
        "Pod",
        name,
        op.ns,
        {
            **op.labels,
            "soyspray.vip/check-archive": archive["uid"],
            "soyspray.vip/check-volume": pvc["metadata"]["uid"],
        },
        spec=spec,
    )
    live = pod["spec"]
    require(
        not (
            live.get("hostNetwork")
            or live.get("hostPID")
            or live.get("hostIPC")
            or live.get("initContainers")
            or live.get("ephemeralContainers")
        )
        and not any(x.get("envFrom") or x.get("env") for x in live["containers"]),
        "Admission expanded broker access",
    )

    def done(p):
        require(
            p["metadata"]["uid"] == pod["metadata"]["uid"]
            and p.get("status", {}).get("phase") != "Failed",
            "Native broker rejected the archive or failed session/retained recovery",
        )
        return p.get("status", {}).get("phase") == "Succeeded"

    p = wait(op.api, "Pod", name, op.ns, done, seconds=220)
    statuses = {x["name"]: x for x in p["status"]["containerStatuses"]}
    require(
        statuses["broker"]["restartCount"] >= 2 and statuses["client"]["restartCount"] == 0,
        "Broker lifecycle or client execution was not clean",
    )
    term = statuses["client"]["state"]["terminated"]
    require(
        term["exitCode"] == 0 and len(term.get("message", "")) < 320,
        "Missing bounded broker verification",
    )
    report = json.loads(term["message"])
    require(
        matches(
            {"broker_restarted": True, "durable_session": True, "retained_after_restart": True},
            report,
        )
        and isinstance(report.get("original_retained_observed"), bool),
        "Incomplete native broker proof",
    )
    op.ticket(
        "broker-verified",
        {
            "backup-uid": archive["uid"],
            "source-uid": rec["source-uid"],
            "captured": rec["captured"],
            "tree": tree["sha256"],
            "image": identity["image"],
            "restore": handle,
            "original-retained-observed": str(report["original_retained_observed"]).lower(),
        },
    )
    op.api.remove("Pod", name, op.ns, op.labels, checked=p)


def evidence(op):
    ns = op.api.get("Namespace", op.ns)
    require(ns, "Require completed filesystem and broker proof before enrollment")
    pinned = op.labels.pop("soyspray.vip/pilot-namespace-uid", None)
    require(not pinned or ns["metadata"]["uid"] == pinned, "Proof namespace replaced")
    op.pin(ns)
    rec, tree = op.ticket("source-point"), op.ticket("source-tree")
    require(rec and tree, "Source and filesystem evidence missing")
    op.lineage(rec, False)
    archive = op.archive(rec, tree)
    fs = op.ticket("restored")
    proof = op.ticket("broker-verified")
    require(
        fs
        and fs["backup-uid"] == archive["uid"]
        and op.compare(tree, fs)["source-sha256"] == tree["sha256"]
        and proof
        and matches(
            {
                "backup-uid": archive["uid"],
                "source-uid": C["volume_uid"],
                "tree": tree["sha256"],
                "captured": rec["captured"],
            },
            proof,
        ),
        "Require original-source native broker acceptance",
    )
    return proof


def finish_interrupted_probe(op):
    prior = op.api.get("Pod", "broker-recovery", op.ns)
    if not prior:
        return
    ns = op.api.get("Namespace", op.ns)
    archive = op.api.get("ConfigMap", "archive", op.ns)
    labels = {**op.labels, "soyspray.vip/pilot-namespace-uid": ns["metadata"]["uid"]}
    volumes = prior["spec"].get("volumes", [])
    require(
        matches(labels, prior["metadata"].get("labels", {}))
        and archive
        and archive.get("immutable")
        and matches(labels, archive["metadata"]["labels"])
        and prior["metadata"]["labels"].get("soyspray.vip/check-archive") == archive["data"]["uid"]
        and volumes,
        "Refusing to reuse a foreign broker probe",
    )
    claim = volumes[0].get("persistentVolumeClaim", {})
    require(
        claim.get("readOnly") and claim.get("claimName") in (op.ns + "-restore", op.ns + "-broker"),
        "Unexpected broker probe claim",
    )
    pvc = op.api.get("PersistentVolumeClaim", claim["claimName"], op.ns)
    require(
        pvc
        and pvc["metadata"]["uid"] == prior["metadata"]["labels"].get("soyspray.vip/check-volume")
        and matches(labels, pvc["metadata"].get("labels", {}))
        and op.volume(pvc, claim["claimName"], archive["data"]["url"]) not in HANDLES,
        "Restored probe mount changed",
    )
    require(
        prior.get("status", {}).get("phase") == "Succeeded",
        "Previous native broker verification still running or failed; inspect the owned probe",
    )
    op.api.remove("Pod", "broker-recovery", op.ns, labels, checked=prior)


def qualify(api):
    op = Durable(api, CLAIM)
    finish_interrupted_probe(op)
    op.isolate()
    previous = op.ticket("broker-verified")
    if previous:
        extra = api.get("PersistentVolumeClaim", op.ns + "-broker", op.ns)
        if extra:
            archive = op.ticket("archive")
            require(previous["backup-uid"] == archive["uid"], "Previous broker archive changed")
            op.release("broker", previous["restore"], url=archive["url"])
    if op.ticket("restored") and not previous:
        # Existing byte-only proof has already released its scratch. Reopen the same retained backup.
        rec, tree = op.ticket("source-point"), op.ticket("source-tree")
        op.lineage(rec, False)
        archive = op.archive(rec, tree)
        handle = op.storage_one("broker", url=archive["url"])
        wait(
            api,
            "Volume",
            handle,
            LH,
            lambda v: (
                v.get("status", {}).get("restoreInitiated")
                and v["status"].get("restoreRequired") is False
            ),
        )
        require(
            op.compare(tree, op.digest("broker", handle))["source-sha256"] == tree["sha256"],
            "Reloaded filesystem differs",
        )
        broker_check(op, handle, archive, rec, tree, role="broker")
        op.release("broker", handle, url=archive["url"])
    else:
        Durable(api, CLAIM).run_proof(verify_application=broker_check)
    return evidence(Durable(api, CLAIM))


def history(api):
    return list_resources(
        api, "Backup", LH, "soyspray.vip/durable-stream=mosquitto-data,backup-target=" + TARGET
    )


def reserve(api, count):
    require(0 <= count < MAX_POINTS, "32 daily Mosquitto points retained; window closed")
    boys = capacity.check(api)["projected_additional_bytes"]
    free = capacity.metric(api, "avail", capacity.LANE)
    total = capacity.metric(api, "size", capacity.LANE)
    required = total / 5 + 1280 * MIB + boys + (MAX_POINTS - count) * ATTEMPT
    require(
        free >= required,
        "Projected separate Mosquitto full-volume points exceed remaining receiver space",
    )
    return int(required)


def enrollment(api, base):
    original(api, CLAIM)
    first = evidence(base)
    canary = schedule.owned(schedule.get("cm", "source-schedule-canary-v1"))
    require(
        canary.get("immutable")
        and matches(
            {
                "retain": "2",
                "threeDistinctPoints": "true",
                "jobUID": schedule.job_config(schedule.STAGE_JOB)["metadata"]["uid"],
            },
            canary["data"],
        ),
        "Existing native snapshot job canary required",
    )
    source = api.get("Volume", C["source"], LH)
    schedule.room((C["namespace"], CLAIM, C["source"][4:], 3), source)
    schedule.verify_members(JOB, {C["source"]})
    reserve(api, len(history(api)))
    job = schedule.job_config(JOB, True)
    base.ticket(
        WINDOW,
        {
            "source": C["source"],
            "source-uid": C["volume_uid"],
            "qualifying-archive": first["backup-uid"],
            "job-uid": job["metadata"]["uid"],
            "maximum-points": str(MAX_POINTS),
        },
    )
    schedule.member(source, JOB, True)


def maintenance_point(api, base):
    """Request one extra native source point before planned maintenance."""
    now = datetime.now(timezone.utc)
    require(now.hour not in (15, 16, 17), "Use the regular source near its scheduled run")
    window = base.ticket(WINDOW)
    require(
        window and window["source-uid"] == C["volume_uid"] and job_matches(window),
        "The enrolled source and recurring job must match",
    )
    original(api, CLAIM, independent=True)
    source = api.get("Volume", C["source"], LH)
    require(source["metadata"]["labels"].get(schedule.group(JOB)) == "enabled", "Source paused")
    schedule.verify_members(JOB, {C["source"]})
    cron = schedule.get("cronjob", JOB)
    require(
        cron
        and any(
            ref["kind"] == "RecurringJob" and ref["uid"] == window["job-uid"]
            for ref in cron["metadata"].get("ownerReferences", [])
        ),
        "RecurringJob does not own the source CronJob",
    )
    name = "mqtt-maintenance-" + now.strftime("%Y%m%d")
    uid = cron["metadata"]["uid"]
    if previous := schedule.get("job", name):
        require(
            previous["metadata"].get("annotations", {}).get("soyspray.vip/source-cron-uid") == uid,
            "Conflicting maintenance job",
        )
        require(
            not any(
                c["type"] == "Failed" and c["status"] == "True"
                for c in previous.get("status", {}).get("conditions", [])
            ),
            "Previous maintenance job failed",
        )
        return name
    schedule.room((C["namespace"], CLAIM, C["source"][4:], 3), source)
    reserve(api, len(history(api)))
    require(not cron.get("status", {}).get("active"), "Scheduled source job is active")
    job = schedule.kube(
        "create", "job", name, "--from=cronjob/" + JOB, "--dry-run=client", "-o", "json"
    )
    containers = job["spec"]["template"]["spec"]["containers"]
    command = [
        "longhorn-manager",
        "-d",
        "recurring-job",
        JOB,
        "--manager-url",
        "http://longhorn-backend:9500/v1",
    ]
    require(
        len(containers) == 1 and containers[0]["command"] == command, "Unexpected source command"
    )
    require(job["metadata"]["ownerReferences"][0]["uid"] == uid, "Source CronJob changed")
    # Keep this one-shot out of the CronJob's scheduled success-history accounting.
    del job["metadata"]["ownerReferences"]
    job["metadata"].setdefault("annotations", {})["soyspray.vip/source-cron-uid"] = uid
    job["spec"]["ttlSecondsAfterFinished"] = 172800
    schedule.kube("create", "-f", "-", "-o", "json", data=job)
    return name


def cycle(api, base):
    opns = api.get("Namespace", base.ns)
    require(opns, "Source enrollment absent")
    base.pin(opns)
    window = base.ticket(WINDOW)
    require(
        window and window["source-uid"] == C["volume_uid"] and job_matches(window),
        "Require the registered daily native producer",
    )
    source = api.get("Volume", C["source"], LH)
    require(
        source
        and source["metadata"]["uid"] == C["volume_uid"]
        and source["metadata"]["labels"].get(schedule.group(JOB)) == "enabled",
        "Independent source paused",
    )
    try:
        original(api, CLAIM, independent=True)
        schedule.room((C["namespace"], CLAIM, C["source"][4:], 3), source)
    except (PilotError, RuntimeError):
        schedule.member(source, JOB, False)
        raise
    active = api.get("ConfigMap", "mosquitto-active-point", base.ns)
    if not active:
        opened = api.get("ConfigMap", WINDOW, base.ns)["metadata"]["creationTimestamp"]
        require(
            len(history(api)) < MAX_POINTS,
            "32 daily points retained; await guarded local retention",
        )
        if not schedule.points(C["source"], JOB):
            require(age(opened) < 86400, "Independent producer has not published a daily point")
            return {"status": "awaiting-first-native-point"}
    rec = base.ticket("mosquitto-active-point") if active else inspect(api, CLAIM, JOB)
    token = hashlib.sha256(rec["point-uid"].encode()).hexdigest()[:12]
    op = Durable(api, CLAIM)
    Pilot.__init__(op, api, "mqtt-" + token)
    op.labels.update({TAG: CLAIM, **STREAM})
    finish_interrupted_probe(op)
    b = api.get("Backup", op.point, LH)
    if b and not active:
        evidence(op)
        require(matches(rec, op.ticket("source-point")), "Completed daily point UID differs")
        return {"status": "already-verified", "backup": op.point}
    if not b:
        reserve(api, len(history(api)))
    if not active:
        rec["broker-image"] = image(api)
    base.ticket("mosquitto-active-point", rec)
    op.run_proof(selected_point=rec, verify_application=broker_check)
    proof = evidence(op)
    active = api.get("ConfigMap", "mosquitto-active-point", base.ns)
    require(active and active["data"] == rec and active["immutable"], "Active point replaced")
    api.remove("ConfigMap", "mosquitto-active-point", base.ns, base.labels, checked=active)
    return {
        "status": "verified",
        "backup": op.point,
        "captured": rec["captured"],
        "image": proof["image"],
    }


def job_matches(window):
    return schedule.job_config(JOB)["metadata"]["uid"] == window["job-uid"]


def status(api):
    snapshots = []
    for b in history(api):
        tags = b.get("status", {}).get("labels", {})
        if b.get("status", {}).get("state") != "Completed":
            continue
        require(
            matches(
                {
                    "soyspray-source": C["source"],
                    "soyspray-source-uid": C["volume_uid"],
                    "soyspray-source-job": JOB,
                },
                tags,
            )
            and complete(b, b["metadata"]["name"], tags["soyspray-clone"]),
            "Daily archive lineage mismatch",
        )
        ns = b["metadata"]["name"].removeprefix("backup-")
        receipt = api.get("ConfigMap", "broker-verified", ns)
        fs = api.get("ConfigMap", "restored", ns)
        if (
            receipt
            and fs
            and receipt.get("immutable")
            and fs.get("immutable")
            and matches(STREAM, receipt["metadata"].get("labels", {}))
            and matches(STREAM, fs["metadata"].get("labels", {}))
            and receipt["data"].get("source-uid") == C["volume_uid"]
            and receipt["data"].get("backup-uid")
            == b["metadata"]["uid"]
            == fs["data"].get("backup-uid")
            and receipt["data"].get("tree")
            == tags["soyspray-sha256"]
            == fs["data"].get("source-sha256", fs["data"].get("sha256"))
        ):
            snapshots.append(
                (
                    tags["soyspray-captured"],
                    receipt["metadata"]["creationTimestamp"],
                    b["metadata"]["name"],
                )
            )
    snapshots.sort()
    worst = max(
        [age(p[0]) - age(q[1]) for p, q in zip(snapshots, snapshots[1:], strict=False)]
        + ([age(snapshots[-1][0])] if snapshots else [0])
    )
    return {
        "verified_daily_points": len(snapshots),
        "oldest": snapshots[0] if snapshots else None,
        "newest": snapshots[-1] if snapshots else None,
        "worst_verified_age_seconds": round(worst) if snapshots else None,
        "elapsed_seconds": round(age(snapshots[0][0]) - age(snapshots[-1][0])) if snapshots else 0,
        "distinct_utc_dates": len({p[0][:10] for p in snapshots}),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        choices=[
            "qualify",
            "diagnose",
            "enable",
            "pause",
            "cycle",
            "status",
            "maintenance-point",
            "reconcile-empty",
        ],
    )
    parser.add_argument("--deployed-boys-sha256", default="")
    args = parser.parse_args()
    require(socket.gethostname().split(".")[0] == "node-0", "Use node-0 operator")
    api = Api()
    if args.action == "status":
        print(json.dumps(status(api)))
        return
    base = Durable(api, CLAIM)
    with Path("/run/lock/soyspray-durable-small-home.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.action == "pause":
            v = api.get("Volume", C["source"], LH)
            require(v and v["metadata"]["uid"] == C["volume_uid"], "Production source replaced")
            schedule.member(v, JOB, False)
        elif args.action == "cycle":
            print(json.dumps(cycle(api, base)))
        else:
            check_installed_boys_policy(args.deployed_boys_sha256)
            if args.action == "maintenance-point":
                print(json.dumps({"source_job": maintenance_point(api, base)}))
            elif args.action == "diagnose":
                from mqtt_diagnose import diagnose

                print(json.dumps(diagnose(base)))
            elif args.action == "reconcile-empty":
                from mqtt_empty_guard import reconcile_empty

                print(json.dumps(reconcile_empty(base)))
            elif args.action == "enable":
                enrollment(api, base)
            else:
                print(json.dumps(qualify(api)))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit(
            str(exc) if isinstance(exc, (PilotError, RuntimeError)) else type(exc).__name__
        ) from None
