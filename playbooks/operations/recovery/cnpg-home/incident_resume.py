"""One-time recovery of the existing Authentik home standby after the December 4 incident."""

import argparse
import fcntl
import ipaddress
import json
import os
import re
import socket
import subprocess
import time

from pilot import (
    CLASS,
    GIB,
    PLUGIN,
    contains,
    get,
    kube,
    require,
    signed_request,
    sql,
    validate_segment,
    wal_bounds,
    write_state,
)
from steady import CLUSTER, ROOT, SCHEDULE, Steady, load, record_rpo_sample

UID = "016f538f-d759-4734-a204-3f06cf91f433"
SCHEDULE_UID = "0f6b4994-3e23-4b4b-a719-23d35e2ca4a6"
STORE_UID = "970fd980-d664-4922-8bb1-727745bf079f"
PVC_UID = "9b1752f8-d72b-432c-92c3-7b1742937585"
PV_UID = "80245505-8c85-4338-a1b9-0cf8e5a80c41"
SRC = "authentik-postgresql"
MEMBERS = [SRC + "-3", SRC + "-4", SRC + "-6"]
OLD = ["physical:_cnpg_authentik_postgresql_4", "physical:_cnpg_authentik_postgresql_5"]
NEW = [OLD[0], "physical:_cnpg_authentik_postgresql_6"]
REASON = "Standby streaming or archiving contract changed"
BASE1, BASE2 = "20261203T040912", "20261203T091700"
TLI = "0000001C"
WAL = "0000001C00000076000000"
SEG = 16 * 1024**2
SERVICE = "soyspray-cnpg-home@authentik.timer"


def registry(p):
    s = load(p.path)
    require(
        s["phase"] == "paused"
        and s["reason"] == REASON
        and s["slots"] == OLD
        and s["timeline"] == TLI
        and s["cluster_uid"] == UID
        and s["scratch"] == 6
        and s["proof"]["source"] == p.uid
        and s["proof"]["system_id"] == p.system
        and s["proof"]["bucket"] == p.bucket
        and s["proof"]["endpoint"] == p.endpoint
        and s["covered_bases_with_history"][BASE1] == [WAL + "C0", WAL + "C1"]
        and not s.get("incident_resume_20261204"),
        "Refusing a different or already resumed registry",
    )
    return s


def pinned(obj, uid):
    meta = obj.get("metadata", {})
    require(
        meta.get("uid") == uid and not meta.get("deletionTimestamp"),
        "Registered object replaced or terminating",
    )


def objects(p, asleep):
    cluster = get(CLUSTER, p.ns, p.replica)
    schedule = get(SCHEDULE, p.ns, p.daily)
    store = get("objectstores.barmancloud.cnpg.io", p.ns, p.replica)
    for obj, uid in ((cluster, UID), (schedule, SCHEDULE_UID), (store, STORE_UID)):
        pinned(obj, uid)
        require(
            contains(obj["metadata"].get("labels", {}), p.labels),
            "Registered home owner label changed",
        )
    s = cluster["spec"]
    require(
        s["instances"] == 1
        and s["replica"] == {"enabled": True, "source": "upstream"}
        and s["storage"]["size"] == "6Gi"
        and s["storage"]["storageClass"] == CLASS
        and not s.get("walStorage")
        and not s.get("tablespaces")
        and s["affinity"]["nodeSelector"] == {"kubernetes.io/hostname": "node-2"}
        and s["bootstrap"]["pg_basebackup"]["source"] == "upstream"
        and len(s["externalClusters"]) == 1
        and contains(
            s["externalClusters"],
            [
                {
                    "name": "upstream",
                    "connectionParameters": {
                        "host": SRC + "-rw.authentik.svc",
                        "sslmode": "verify-full",
                        "user": "streaming_replica",
                        "dbname": "postgres",
                    },
                    "sslKey": {"name": SRC + "-replication", "key": "tls.key"},
                    "sslCert": {"name": SRC + "-replication", "key": "tls.crt"},
                    "sslRootCert": {"name": SRC + "-ca", "key": "ca.crt"},
                }
            ],
        )
        and set(s["externalClusters"][0]["connectionParameters"])
        == {"host", "sslmode", "user", "dbname"}
        and not s["externalClusters"][0].get("slotName")
        and not {"primary_slot_name", "primary_conninfo"}
        & set(s["postgresql"].get("parameters", {}))
        and len(s["plugins"]) == 1
        and contains(s["plugins"], p.replica_spec_plugins()),
        "Home standby contract differs",
    )
    if asleep:
        require(
            cluster["metadata"].get("annotations", {}).get("cnpg.io/hibernation") == "on"
            and any(
                c["type"] == "cnpg.io/hibernation" and c["status"] == "True"
                for c in cluster["status"]["conditions"]
            ),
            "Standby is not fully hibernated",
        )
    require(
        schedule["spec"].get("suspend")
        and contains(
            schedule["spec"],
            {
                "method": "plugin",
                "pluginConfiguration": {"name": PLUGIN},
                "cluster": {"name": p.replica},
                "backupOwnerReference": "self",
                "immediate": True,
                "schedule": "0 17 9 * * *",
                "target": "primary",
            },
        ),
        "Registered daily schedule or suspension differs",
    )
    c = store["spec"]["configuration"]
    require(
        not store["spec"].get("retentionPolicy")
        and c["endpointURL"] == p.endpoint
        and c["destinationPath"] == f"s3://{p.bucket}/archive/"
        and c["endpointCA"] == {"name": "cnpg-home-ca", "key": "ca.crt"}
        and c["s3Credentials"]
        == {
            k: {"name": "cnpg-home-writer", "key": v}
            for k, v in (
                ("accessKeyId", "AWS_ACCESS_KEY_ID"),
                ("secretAccessKey", "AWS_SECRET_ACCESS_KEY"),
                ("region", "AWS_REGION"),
            )
        }
        and c["wal"]["compression"] == "gzip",
        "Local archive destination or credentials changed",
    )
    pvc = get("pvc", p.ns, p.replica + "-1")
    pinned(pvc, PVC_UID)
    pv = get("pv", p.ns, "pvc-" + PVC_UID)
    pinned(pv, PV_UID)
    require(
        any(r.get("uid") == UID and r.get("controller") for r in pvc["metadata"]["ownerReferences"])
        and pvc["status"]["phase"] == "Bound"
        and pvc["status"]["capacity"]["storage"] == "6Gi"
        and pvc["spec"]["volumeName"] == "pvc-" + PVC_UID
        and pvc["spec"]["storageClassName"] == CLASS
        and pv["spec"]["claimRef"]["uid"] == PVC_UID
        and pv["spec"]["csi"]["volumeHandle"] == "pvc-" + PVC_UID,
        "Preserved home data volume changed",
    )
    return cluster, schedule, store


def slots(source, rows):
    st = source["status"]
    require(
        source["spec"]["instances"] == 3
        and source["spec"]["replicationSlots"]["highAvailability"]
        == {"enabled": True, "slotPrefix": "_cnpg_"}
        and st.get("readyInstances") == 3
        and st["currentPrimary"] == MEMBERS[0]
        and st["targetPrimary"] == MEMBERS[0]
        and sorted(st.get("instanceNames", [])) == MEMBERS
        and sorted(st["instancesStatus"].get("healthy", [])) == MEMBERS
        and set(st["instancesReportedState"]) == set(MEMBERS)
        and all(
            st["instancesReportedState"][n]["timeLineID"] == 28
            and st["instancesReportedState"][n]["isPrimary"] == (n == MEMBERS[0])
            for n in MEMBERS
        ),
        "CNPG repair membership or timelines not converged",
    )
    expected = [
        f"{slot}|t|{member}|streaming|{st['instancesReportedState'][member]['ip']}"
        for slot, member in zip(NEW, MEMBERS[1:], strict=True)
    ]
    require(
        rows.splitlines() == expected,
        "Permanent managed slots must match both active repaired standbys",
    )


def source(p):
    c = get(CLUSTER, p.ns, p.src)
    pinned(c, p.uid)
    require(
        c["status"]["systemID"] == p.system
        and c["status"]["phase"] == "Cluster in healthy state"
        and c["spec"]["storage"]["size"] == "6Gi"
        and c["spec"]["storage"]["storageClass"] == "longhorn"
        and any(
            x["type"] == "ContinuousArchiving" and x["status"] == "True"
            for x in c["status"]["conditions"]
        ),
        "Repaired source not ready",
    )
    p.primary = c["status"]["currentPrimary"]
    rows = sql(
        p.ns,
        p.primary,
        "postgres",
        "SELECT s.slot_type||':'||s.slot_name,s.active,r.application_name,r.state,host(r.client_addr) "
        "FROM pg_replication_slots s LEFT JOIN pg_stat_replication r ON r.pid=s.active_pid "
        "WHERE NOT s.temporary ORDER BY s.slot_name",
    )
    slots(c, rows)
    sid, tli, flush, size = sql(
        p.ns,
        p.primary,
        "postgres",
        "SELECT system_identifier,timeline_id,"
        "pg_walfile_name(pg_current_wal_flush_lsn()),pg_size_bytes(current_setting('wal_segment_size')) "
        "FROM pg_control_system(),pg_control_checkpoint()",
    ).split("|")
    require(
        sid == p.system
        and tli == "28"
        and re.fullmatch(TLI + "[0-9A-F]{16}", flush)
        and int(size) == SEG,
        "Actual source identity or WAL geometry changed",
    )
    for pod in MEMBERS:
        growth(p, pod)
    return flush


def growth(p, pod):
    total, free = map(
        int,
        kube(
            "exec",
            "-n",
            p.ns,
            pod,
            "-c",
            "postgres",
            "--",
            "sh",
            "-ec",
            'df -B1 --output=size,avail "$PGDATA" | tail -1',
        ).split(),
    )
    require(
        total > 5 * GIB and free >= max(GIB // 2, total // 5),
        "PGDATA has less than its 20% growth reserve",
    )
    return free


def wal(p, suffix, optional=False):
    name = WAL + suffix
    reader, ca = p.archive_signing("reader")
    content, code = signed_request(
        reader,
        ca,
        p.endpoint,
        f"{p.bucket}/archive/{p.server}/wals/{name[:16]}/{name}.gz",
        binary=True,
    )
    if code == "404" and optional:
        return False
    require(code == "200", "Protected home WAL object unavailable")
    digest = os.environ.get("AUTHENTIK_WAL_" + suffix, "")
    require(re.fullmatch("[0-9a-f]{64}", digest), "Independent WAL fingerprint required")
    validate_segment(content, p.system, 28, wal_bounds(name, SEG)[0], SEG, digest)
    return True


def required_segments(frontier):
    start = wal_bounds(WAL + "E4", SEG)[0]
    stop = wal_bounds(frontier, SEG)[0]
    require(0 <= stop - start < 6 * GIB, "Source catch-up exceeds physical 6Gi repair scope")
    return [
        f"{TLI}{pos >> 32:08X}{(pos & 0xFFFFFFFF) // SEG:08X}"
        for pos in range(start, stop + 1, SEG)
    ]


def admission(p, state):
    local, daily, store = objects(p, True)
    require(
        p.capacity() > max(6, state["scratch"] + 2) * GIB,
        "Home receiver free reserve exhausted",
    )
    frontier = source(p)
    start_lsn = sql(p.ns, p.primary, "postgres", "SELECT pg_current_wal_flush_lsn()")
    require(re.fullmatch("[0-9A-F]{1,8}/[0-9A-F]{1,8}", start_lsn), "Unexpected source LSN")
    require(
        subprocess.run(["systemctl", "is-active", "--quiet", SERVICE]).returncode == 0
        and subprocess.run(["systemctl", "is-enabled", "--quiet", SERVICE]).returncode == 0,
        "Native guard unavailable",
    )
    p.scratch = state["scratch"]
    # Gracefully hibernated volumes are reused. There must be no other home workload.
    require(
        not kube(
            "get",
            "pods",
            "-n",
            p.ns,
            "-l",
            "cnpg.io/cluster=" + p.replica,
            "-o",
            "name",
        ),
        "Home workload still running",
    )
    require(wal(p, "E3"), "Old WAL anchor not verified")
    wal(p, "E4", optional=True)
    names = required_segments(frontier)
    arr = ",".join("'" + n + "'" for n in names)
    valid = sql(
        p.ns,
        p.primary,
        "postgres",
        f"SELECT count(*) FROM unnest(ARRAY[{arr}]) n "
        f"WHERE (pg_stat_file('pg_wal/'||n,true)).size={SEG}",
    )
    require(
        int(valid) == len(names),
        "Required original TLI28 WAL is no longer in source pg_wal",
    )
    bases = {b["backupId"]: (b["beginWal"], b["endWal"]) for b in p.completed_bases(state)}
    require(
        bases.get(BASE1) == (WAL + "C0", WAL + "C1")
        and bases.get(BASE2) == (WAL + "E3", WAL + "E4"),
        "Prior registered bases changed",
    )
    return local, daily, start_lsn, names[:-1]


def change(kind, obj, path, old, new):
    m = obj["metadata"]
    patch = [
        {"op": "test", "path": "/metadata/uid", "value": m["uid"]},
        {
            "op": "test",
            "path": "/metadata/resourceVersion",
            "value": m["resourceVersion"],
        },
        {"op": "test", "path": path, "value": old},
        {"op": "replace", "path": path, "value": new},
    ]
    kube(
        "patch",
        kind,
        m["name"],
        "-n",
        m["namespace"],
        "--type=json",
        "-p",
        json.dumps(patch),
    )


def streaming(p, start_lsn):
    local, _, _ = objects(p, False)
    if local["status"].get("readyInstances") != 1 or local["status"].get("systemID") != p.system:
        return False
    pod = local["status"]["currentPrimary"]
    workload = get("pod", p.ns, pod)
    require(
        pod == p.replica + "-1"
        and workload["spec"]["nodeName"] == "node-2"
        and any(
            v.get("persistentVolumeClaim", {}).get("claimName") == p.replica + "-1"
            for v in workload["spec"]["volumes"]
        ),
        "Unexpected retained standby instance or placement",
    )
    growth(p, pod)
    row = sql(
        p.ns,
        pod,
        "postgres",
        "SELECT pg_is_in_recovery(),current_setting('archive_mode'),"
        "current_setting('primary_slot_name'),coalesce((SELECT status FROM pg_stat_wal_receiver),''),"
        "coalesce((SELECT received_tli FROM pg_stat_wal_receiver),0),"
        f"(SELECT system_identifier FROM pg_control_system()),pg_last_wal_replay_lsn() >= '{start_lsn}'::pg_lsn",
    )
    if row != "t|always||streaming|28|" + p.system + "|t":
        return False
    ip = workload["status"]["podIP"]
    address = ipaddress.ip_address(ip)
    sender = sql(
        p.ns,
        p.primary,
        "postgres",
        "SELECT count(*) FROM pg_stat_replication r "
        f"WHERE r.client_addr='{address}'::inet AND r.state='streaming' AND NOT EXISTS "
        "(SELECT FROM pg_replication_slots s WHERE s.active_pid=r.pid)",
    )
    return sender == "1"


def delivered(p, names):
    reader, ca = p.archive_signing("reader")
    for w in names:
        _, code = signed_request(
            reader,
            ca,
            p.endpoint,
            f"{p.bucket}/archive/{p.server}/wals/{w[:16]}/{w}.gz",
            "--head",
        )
        require(code in ("200", "404"), "Home reader unavailable")
        if code == "404":
            return False
    return wal(p, "E4", optional=True)


def repause(p):
    errors = []
    for kind, name, uid, path, previous, desired in (
        (SCHEDULE, p.daily, SCHEDULE_UID, "/spec/suspend", False, True),
        (
            CLUSTER,
            p.replica,
            UID,
            "/metadata/annotations/cnpg.io~1hibernation",
            "off",
            "on",
        ),
    ):
        try:
            target = get(kind, p.ns, name)
            pinned(target, uid)
            current = (
                target["spec"].get("suspend")
                if kind == SCHEDULE
                else target["metadata"]["annotations"].get("cnpg.io/hibernation")
            )
            if current == desired:
                continue
            require(current == previous, "Foreign change while restoring paused state")
            change(kind, target, path, previous, desired)
        except (RuntimeError, OSError, subprocess.SubprocessError) as err:
            errors.append(err)
    if errors:
        raise RuntimeError(
            "Native paused guard must retry fencing its registered resources"
        ) from errors[0]


def run(p, execute):
    state = registry(p)
    local, _, start_lsn, closed = admission(p, state)
    print(
        "Auth source/home UID, TLI28, managed active slots, preserved volume, old WAL and capacity verified.",
        flush=True,
    )
    if not execute:
        return
    # The existing timer shares this flock. Keeping state paused until the final atomic commit
    # means SIGKILL/node reboot causes the native guard to rehibernate and suspend the schedule.
    try:
        change(CLUSTER, local, "/metadata/annotations/cnpg.io~1hibernation", "on", "off")
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            source(p)
            require(p.capacity() > 8 * GIB, "Home receiver reserve exhausted while resuming")
            if streaming(p, start_lsn) and delivered(p, closed):
                break
            time.sleep(4)
        else:
            raise RuntimeError(
                "No verified slotless home stream and complete E4 within five minutes"
            )
        for bid in (BASE1, BASE2):
            p.base_coverage(bid, repair=False)
        local, daily, _ = objects(p, False)
        require(streaming(p, start_lsn), "Home stream changed before schedule resumption")
        source(p)
        now = int(time.time())
        old_ready = state["last_ready"]
        record_rpo_sample(state, now, 300, False)
        require(
            state.get("last_unobserved_interval") == [old_ready, now],
            "Incident observation gap missing",
        )
        state["incident_resume_20261204"] = {
            "time": now,
            "prior_ready": old_ready,
            "old_slots": OLD,
            "new_slots": NEW,
            "timeline": TLI,
            "archive_anchor": WAL + "E4",
        }
        state.update(slots=NEW, phase="running")
        state.pop("reason", None)
        # Schedule first: if interrupted before write_state the native paused guard suspends it again.
        change(SCHEDULE, daily, "/spec/suspend", True, False)
        write_state(p.path, state)
    except BaseException:
        repause(p)
        raise
    print(
        "Preserved Authentik home standby resumed. Native minute guard owns further RPO evidence.",
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("inspect", "resume"))
    mode = parser.parse_args().action
    require(
        socket.gethostname().split(".")[0] == "node-0",
        "Run on the registered receiver node",
    )
    with (ROOT / "authentik.lock").open("r+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run(Steady("authentik"), mode == "resume")
