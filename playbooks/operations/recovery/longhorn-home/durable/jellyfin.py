"""Independent daily Jellyfin configuration point. Media and the separate data volume stay in scope elsewhere."""

import argparse
import fcntl
import hashlib
import json
import socket
import subprocess
import sys
from datetime import datetime, timezone

# Reuse the established pinned Longhorn client and its live capacity policy. The
# Jellyfin-specific operator and proof payload are installed in their own directory.
from importlib import import_module
from pathlib import Path

if Path(__file__).resolve().parent == Path("/opt/soyspray-jellyfin-config-home"):
    sys.path.insert(1, "/opt/soyspray-durable-home-proof")
d = import_module("operation")
schedule = import_module("source_schedule")
watch = import_module("watch")

CLAIM = "jellyfin-config-v2"
C = d.CLAIMS[CLAIM]
JOB = d.INDEPENDENT[CLAIM]
LABEL = "soyspray.vip/jellyfin-config-home"
WINDOW = "jellyfin-config-enrollment"
ACTIVE = "jellyfin-config-active-point"
LIMIT = 32
XML_READ = """
import json, os, stat
from pathlib import Path
from xml.etree import ElementTree as ET
p = Path('/data/config/system.xml')
s = p.lstat()
if not (p.resolve() == p and stat.S_ISREG(s.st_mode) and 0 < s.st_size <= 1048576
        and s.st_dev == Path('/data').stat().st_dev and os.statvfs(p).f_flag & os.ST_RDONLY):
    raise SystemExit(1)
v = p.read_bytes()
if b'<!DOCTYPE' in v.upper() or b'<!ENTITY' in v.upper():
    raise SystemExit(1)
root = ET.fromstring(v)
if root.tag != 'ServerConfiguration' or len(root) < 5:
    raise SystemExit(1)
print(json.dumps({'xml_bytes':len(v), 'settings':len(root)}))
"""


def checker(op, handle, archive, rec, tree):
    name = op.ns + "-restore"
    pvc = op.api.get("PersistentVolumeClaim", name, op.ns)
    pod = op.api.get("Pod", name + "-hash", op.ns)
    d.require(
        pvc
        and pod
        and d.matches(op.labels, pod["metadata"]["labels"])
        and op.volume(pvc, name, archive["url"]) == handle
        and handle not in d.HANDLES
        and d.matches(d.reader_spec(name, C["mib"] * d.MIB), pod["spec"])
        and pod["status"]["phase"] == "Running",
        "Restored isolated reader identity changed",
    )
    cp = subprocess.run(
        [
            "kubectl",
            "--kubeconfig=/etc/kubernetes/admin.conf",
            "-n",
            op.ns,
            "exec",
            name + "-hash",
            "-c",
            "hold",
            "--",
            "python",
            "-IB",
            "-c",
            XML_READ,
        ],
        capture_output=True,
        timeout=45,
    )
    d.require(
        cp.returncode == 0 and len(cp.stdout) < 200,
        "Recovered Jellyfin configuration failed validation",
    )
    counts = json.loads(cp.stdout)
    d.require(
        all(type(counts[k]) is int and counts[k] > 0 for k in ("settings", "xml_bytes")),
        "Invalid configuration counts",
    )
    op.ticket(
        "jellyfin-xml",
        {
            "backup-uid": archive["uid"],
            "tree": tree["sha256"],
            "captured": rec["captured"],
            **{k: str(v) for k, v in counts.items()},
        },
    )


def state(api):
    base = d.Durable(api, CLAIM)
    base.isolate()
    return base


def original_room(api, independent):
    d.original(api, CLAIM, independent=independent)
    d.target(api)
    d.space(api, C, True)
    v = api.get("Volume", C["source"], d.LH)
    database = schedule.get("clusters.postgresql.cnpg.io", "authentik-postgresql", "authentik")
    if (
        database["status"].get("readyInstances") != database["spec"]["instances"]
        or database["status"].get("phase") != "Cluster in healthy state"
    ):
        # While Authentik is impaired, one 1 GiB scratch PVC cannot be admitted
        # on node-2, and neither the source engine nor its pod runs there.
        nodes = schedule.items("nodes.longhorn.io")
        n = next(obj for obj in nodes if obj["metadata"]["name"] == "node-2")
        over = int(
            schedule.get("settings.longhorn.io", "storage-over-provisioning-percentage")["value"]
        )
        sched = [
            (int(ds["storageMaximum"]) - int(n["spec"]["disks"][key]["storageReserved"]))
            * over
            // 100
            - int(ds["storageScheduled"])
            for key, ds in n["status"]["diskStatus"].items()
            if n["spec"]["disks"][key].get("allowScheduling")
        ]
        d.require(
            v["status"]["currentNodeID"] in ("node-0", "node-1")
            and max(sched, default=0) < C["mib"] * d.MIB,
            "Incident isolation no longer guaranteed; requalify scratch placement",
        )
    schedule.room((C["namespace"], CLAIM, C["source"][4:], 3), v)
    return v


def registered(api):
    return d.list_resources(api, "Backup", d.LH, LABEL + "=daily,backup-target=" + d.TARGET)


def point_op(api, rec, mode):
    token = hashlib.sha256(rec["point-uid"].encode()).hexdigest()[:12]
    op = d.Durable(api, CLAIM)
    d.Pilot.__init__(op, api, "jf-" + token)
    op.labels.update({d.TAG: CLAIM, LABEL: mode})
    return op


def evidence(op):
    restored, source, app = (op.ticket(k) for k in ("restored", "source-point", "jellyfin-xml"))
    backup = op.api.get("Backup", op.point, d.LH)
    d.require(
        backup
        and restored
        and source
        and app
        and d.complete(backup, op.point, backup["metadata"]["labels"]["backup-volume"])
        and restored["backup-uid"] == app["backup-uid"] == backup["metadata"]["uid"]
        and source["source"] == C["source"]
        and source["source-uid"] == C["volume_uid"]
        and app["captured"] == source["captured"]
        and app["tree"] == restored["source-sha256"],
        "Jellyfin restore or source receipt mismatch",
    )
    return app


def run_point(api, base, mode):
    active = base.ticket(ACTIVE)
    independent = mode == "daily"
    try:
        original_room(api, independent)
    except Exception:
        if independent:
            # Disable only this new snapshot group on its exact original volume.
            # Preserve the AWS policy, completed points and any active proof ticket.
            vol = api.get("Volume", C["source"], d.LH)
            if (
                vol
                and vol["metadata"]["uid"] == C["volume_uid"]
                and vol["metadata"].get("labels", {}).get(schedule.group(JOB)) == "enabled"
            ):
                schedule.member(vol, JOB, False)
        raise
    if independent:
        window = base.ticket(WINDOW)
        d.require(
            window and window["job-uid"] == schedule.job_config(JOB)["metadata"]["uid"],
            "Producer enrollment missing",
        )
        if not active and (
            len(registered(api)) >= LIMIT
            or d.age(api.get("ConfigMap", WINDOW, base.ns)["metadata"]["creationTimestamp"])
            > LIMIT * 86400
        ):
            schedule.member(api.get("Volume", C["source"], d.LH), JOB, False)
            raise d.PilotError("Qualification reached its protected history bound")
        if not active and not schedule.points(C["source"], JOB):
            return {"status": "awaiting-first-independent-point"}
    rec = active or d.inspect(api, CLAIM, JOB if independent else d.DAILY)
    d.require((rec.get("source-job") == JOB) == independent, "Another capture remains in progress")
    op = point_op(api, rec, mode)
    # A crash before releasing scratch must re-enter run_proof under the same immutable ticket.
    if not active and api.get("Backup", op.point, d.LH):
        op.pin(api.get("Namespace", op.ns))
        app = evidence(op)
    else:
        base.ticket(ACTIVE, rec)
        op.run_proof(selected_point=rec, verify_application=checker)
        app = evidence(op)
        owned = api.get("ConfigMap", ACTIVE, base.ns)
        d.require(
            owned and owned.get("immutable") and owned["data"] == rec, "Changed active record"
        )
        api.remove("ConfigMap", ACTIVE, base.ns, base.labels, checked=owned)
    if independent:
        watch.lease(api, "jellyfin", "source", watch.stamp(app["captured"]))
    else:
        base.ticket(
            "jellyfin-config-qualified",
            {"point": op.point, "backup-uid": app["backup-uid"], "captured": app["captured"]},
        )
    return {
        "status": "verified-config",
        "captured": app["captured"],
        "xml_bytes": int(app["xml_bytes"]),
        "settings": int(app["settings"]),
    }


def enroll(api, base):
    current = base.ticket("jellyfin-config-qualified")
    d.require(
        current and (d.age(current["captured"]) < 86400 or base.ticket(WINDOW)),
        "Fresh restored Jellyfin configuration needed",
    )
    point = api.get("Backup", current["point"], d.LH)
    d.require(
        point
        and point["metadata"]["uid"] == current["backup-uid"]
        and point["status"]["state"] == "Completed",
        "Qualifying archive changed",
    )
    v = original_room(api, False)
    stage = schedule.owned(schedule.get("cm", "source-schedule-canary-v1"))
    d.require(
        stage["data"]["threeDistinctPoints"] == "true"
        and stage["data"]["jobUID"] == schedule.job_config(schedule.STAGE_JOB)["metadata"]["uid"],
        "Native producer canary missing",
    )
    schedule.verify_members(JOB, {C["source"]})
    job = schedule.job_config(JOB, True)
    base.ticket(
        WINDOW,
        {
            "source": C["source"],
            "source-uid": C["volume_uid"],
            "job-uid": job["metadata"]["uid"],
            "seed": current["backup-uid"],
        },
    )
    schedule.member(v, JOB, True)
    watch.lease(
        api,
        "jellyfin",
        "enrolled",
        watch.stamp(api.get("ConfigMap", WINDOW, base.ns)["metadata"]["creationTimestamp"]),
    )
    return {"status": "enrolled", "utc_cron": schedule.spec(JOB)["cron"]}


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("action", choices=["seed", "enroll", "cycle"])
    args = cli.parse_args()
    d.require(socket.gethostname().split(".")[0] == "node-0", "Use node-0")
    # All durable writers share this lock, including Mosquitto.
    with Path("/run/lock/soyspray-durable-small-home.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        api = d.Api()
        base = state(api)
        result = (
            enroll(api, base)
            if args.action == "enroll"
            else run_point(api, base, "daily" if args.action == "cycle" else "seed")
        )
        if args.action == "cycle":
            watch.lease(api, "jellyfin", "worker", datetime.now(timezone.utc))
        print(json.dumps(result))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        sys.exit(str(error) if isinstance(error, d.PilotError) else type(error).__name__)
