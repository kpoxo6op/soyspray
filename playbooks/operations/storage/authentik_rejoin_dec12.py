"""Single-incident guards for CNPG 1.27.0 destroy --keep-pvc and its replacement."""

import datetime as dt
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

NS = "authentik"
CL = "authentik-postgresql"
CL_UID = "629a6348-e4cf-4c11-bb1c-bf3abd536a2d"
SYSTEM = "7671630058247364631"
GIB = 1 << 30
PRIMARY, SYNC, OLD, NEW = (f"{CL}-{i}" for i in (4, 3, 6, 7))
TARGET_POD = "3d41d8b9-f5f0-4413-a070-b1a05eb6965f"
PINS = {
    PRIMARY: (
        "8bd49212-80bc-432f-85c0-d2e6de3699ee",
        "9493345c-3980-452e-a9bb-eb61ac8e0832",
        "node-1",
    ),
    SYNC: (
        "4aed8233-1e52-431d-a2cd-67353ef6e8b0",
        "09f6233f-6899-4f1f-80c6-2839a70e3e92",
        "node-2",
    ),
    OLD: ("48a758e1-f1c5-470c-be21-db75403f07c3", "41c5e670-c3c2-4db8-b83c-17c2b5ac90ef", "node-0"),
}
DISKS = {
    "node-0": ("replacement-pny-500gb", "942da1e5-f14f-42ed-86d6-8d690b040efc", 73665976320),
    "node-1": (
        "default-disk-9393086242afc42e",
        "96833268-f6cb-4dd8-b52c-27e0777b1a02",
        73665976320,
    ),
    "node-2": (
        "default-disk-bb1706d0bbee1156",
        "062dcb89-f3cf-4eb3-af9d-683c0372e83a",
        69371009024,
    ),
}
KUBE = "/etc/kubernetes/admin.conf"
MARKER = Path("/var/lib/soyspray-authentik-rejoin/issued-dec12")
BINARY = "/opt/soyspray-cnpg-1.27.0/usr/local/bin/kubectl-cnpg"


def require(ok, why):
    if not ok:
        raise ValueError(why)


def kubectl(ns, *args):
    command = ["kubectl", "--kubeconfig", KUBE, "--request-timeout=15s"]
    if ns:
        command += ["-n", ns]
    return subprocess.check_output(command + list(args), text=True, timeout=25).strip()


def get(ns, kind, *args):
    return json.loads(kubectl(ns, "get", kind, *args, "-o", "json"))


def sql(pod, query):
    return kubectl(
        NS,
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


def identity(obj, name, uid=None):
    m = obj["metadata"]
    require(
        m["name"] == name and not m.get("deletionTimestamp") and (uid is None or m["uid"] == uid),
        "Resource identity or deletion state changed",
    )
    return m


def owned(meta):
    owners = meta.get("ownerReferences", [])
    return (
        len(owners) == 1
        and owners[0]["kind"] == "Cluster"
        and owners[0]["name"] == CL
        and owners[0]["uid"] == CL_UID
        and owners[0].get("controller") is True
    )


def claim(name, detached=False):
    claim_uid, pv_uid, _ = PINS.get(name, (None, None, None))
    pvc = get(NS, "pvc", name)
    m = identity(pvc, name, claim_uid)
    labels = m["labels"]
    require(
        labels.get("cnpg.io/instanceName") == name
        and labels.get("cnpg.io/cluster") == CL
        and labels.get("cnpg.io/pvcRole") == "PG_DATA",
        "Unexpected claim role",
    )
    if detached:
        require(
            not m.get("ownerReferences")
            and m["annotations"].get("cnpg.io/pvcStatus") == "detached",
            "Original -6 PVC was not detached and retained",
        )
    else:
        require(owned(m), "Unexpected claim owner")
    require(
        pvc["spec"]["storageClassName"] == "longhorn"
        and pvc["spec"]["resources"]["requests"]["storage"] == "6Gi"
        and pvc["status"]["capacity"]["storage"] == "6Gi"
        and pvc["status"]["phase"] == "Bound",
        "Claim expansion/binding incomplete",
    )
    handle = "pvc-" + m["uid"]
    pv = get(None, "pv", handle)
    identity(pv, handle, pv_uid)
    ref = pv["spec"]["claimRef"]
    require(
        pvc["spec"]["volumeName"] == handle
        and ref["uid"] == m["uid"]
        and ref["name"] == name
        and ref["namespace"] == NS
        and pv["spec"]["csi"]["driver"] == "driver.longhorn.io"
        and pv["spec"]["csi"]["volumeHandle"] == handle,
        "PV identity/binding changed",
    )
    if name == OLD:
        require(
            pv["spec"]["persistentVolumeReclaimPolicy"]
            in (("Retain",) if detached else ("Delete", "Retain")),
            "Unexpected original reclaim policy",
        )
    return handle


def retain_original():
    handle = claim(OLD)
    pv = get(None, "pv", handle)
    metadata = identity(pv, handle, PINS[OLD][1])
    ref = pv["spec"]["claimRef"]
    require(
        (ref["namespace"], ref["name"], ref["uid"]) == (NS, OLD, PINS[OLD][0]),
        "Original binding changed",
    )
    if pv["spec"]["persistentVolumeReclaimPolicy"] != "Retain":
        patch = [
            {"op": "test", "path": "/metadata/uid", "value": metadata["uid"]},
            {
                "op": "test",
                "path": "/metadata/resourceVersion",
                "value": metadata["resourceVersion"],
            },
            {"op": "test", "path": "/spec/claimRef", "value": ref},
            {"op": "test", "path": "/spec/persistentVolumeReclaimPolicy", "value": "Delete"},
            {"op": "replace", "path": "/spec/persistentVolumeReclaimPolicy", "value": "Retain"},
        ]
        kubectl(None, "patch", "pv", handle, "--type=json", "-p", json.dumps(patch))
    require(
        get(None, "pv", handle)["spec"]["persistentVolumeReclaimPolicy"] == "Retain",
        "Original reclaimed volume is not protected",
    )


def capacity(node, disk, staged, replacement_allocated=False):
    name, uuid, old = DISKS[node]
    conf = disk["spec"]["disks"][name]
    s = disk["status"]["diskStatus"][name]
    require(
        conf["path"] == "/storage"
        and conf["diskType"] == "filesystem"
        and conf["allowScheduling"]
        and not conf["evictionRequested"]
        and s["diskUUID"] == uuid
        and s["storageMaximum"] == 491106508800,
        "Unexpected dedicated disk",
    )
    cond = {c["type"]: c["status"] for c in s["conditions"]}
    require(
        cond.get("Ready") == cond.get("Schedulable") == "True" and disk["spec"]["allowScheduling"],
        "Disk not schedulable",
    )
    target = conf["storageReserved"]
    outstanding = 0 if replacement_allocated else 6 * GIB
    require(
        s["storageMaximum"] - target - s["storageScheduled"] > outstanding + GIB
        and s["storageAvailable"] - outstanding > s["storageMaximum"] // 2,
        "Insufficient headroom for spare 6Gi and reserve",
    )


def proof(p):
    require(
        p["kind"] == "logical-isolated-container"
        and p["source"] == CL_UID
        and p["system_id"] == SYSTEM
        and p["primary"] == PRIMARY
        and p["restored_users"] == 4
        and p["restored_applications"] == 15
        and 0 <= time.time() - p["completed_at"] < 24 * 3600,
        "Fresh isolated logical restore evidence absent or stale",
    )


def logical_receipt():
    root = Path("/storage/soyspray-private/authentik-20261212")
    for path in (
        root,
        root / "authentik.dump",
        root / "globals.sql",
        root / "restore-evidence.json",
    ):
        st = path.stat()
        require(
            st.st_uid == 0 and st.st_mode & 0o077 == 0,
            "Private backup ownership or permissions changed",
        )
    p = json.loads((root / "restore-evidence.json").read_text())
    proof(p)
    for name, field in (("authentik.dump", "dump_sha256"), ("globals.sql", "globals_sha256")):
        require(
            hashlib.sha256((root / name).read_bytes()).hexdigest() == p[field],
            "Logical backup checksum changed",
        )
    return p


def lsn(value):
    high, low = value.split("/")
    return int(high, 16) * 2**32 + int(low, 16)


def sql_guards(verify=False):
    status = "SELECT pg_is_in_recovery(),(pg_control_system()).system_identifier,(pg_control_checkpoint()).timeline_id"
    require(
        sql(PRIMARY, status) == f"f|{SYSTEM}|36" and sql(SYNC, status) == f"t|{SYSTEM}|36",
        "Primary or surviving replica identity/timeline changed",
    )
    rows = sql(
        PRIMARY, "SELECT application_name,state,sync_state FROM pg_stat_replication"
    ).splitlines()
    expected = {SYNC, NEW} if verify else {SYNC}
    parsed = [row.split("|") for row in rows]
    require(
        len(rows) == len(expected)
        and {row[0] for row in parsed} == expected
        and all(row[1] == "streaming" for row in parsed)
        and any(row[0] == SYNC and row[2] in ("quorum", "sync") for row in parsed),
        "Expected live synchronous streaming quorum missing or stale target recovered",
    )
    require(
        sql(
            PRIMARY,
            "SELECT last_archived_time BETWEEN now()-interval '60 minutes' AND now() AND (last_failed_time IS NULL OR last_failed_time<last_archived_time) FROM pg_stat_archiver",
        )
        == "t",
        "Archive is stale or failed",
    )
    if verify:
        require(sql(NEW, status) == f"t|{SYSTEM}|36", "Replacement system/timeline differs")
        return
    require(sql(OLD, status) == f"t|{SYSTEM}|35", "Old member is no longer the diverged replica")
    fork = sql(
        PRIMARY,
        "SELECT split_part(line,E'\\t',2) FROM regexp_split_to_table(pg_read_file('pg_wal/00000024.history'), E'\\n') line WHERE line LIKE E'35\\t%'",
    )
    require(
        fork == "7F/9D000000" and lsn(sql(OLD, "SELECT pg_last_wal_replay_lsn()")) > lsn(fork),
        "Divergent original history not proven",
    )


def gates(mode, receipt):
    verify = mode == "verify"
    proof(receipt)
    c = get(NS, "clusters.postgresql.cnpg.io", CL)
    identity(c, CL, CL_UID)
    s, spec = c["status"], c["spec"]
    require(
        s["currentPrimary"] == s["targetPrimary"] == PRIMARY
        and s["latestGeneratedNode"] == (7 if verify else 6)
        and spec["instances"] == 3
        and spec["storage"]["size"] == "6Gi"
        and spec["affinity"]["podAntiAffinityType"] == "required"
        and spec["affinity"]["topologyKey"] == "kubernetes.io/hostname"
        and spec["postgresql"]["synchronous"]
        == {"method": "any", "number": 1, "dataDurability": "required"},
        "Unexpected cluster configuration, serial or primary",
    )
    op = get("cnpg-system", "deployment", "cnpg-operator-cloudnative-pg")
    require(
        op["spec"]["template"]["spec"]["containers"][0]["image"]
        == "ghcr.io/cloudnative-pg/cloudnative-pg:1.27.0"
        and op["status"].get("availableReplicas", 0) > 0,
        "Operator release or availability changed",
    )

    backups = get(NS, "backups.postgresql.cnpg.io")["items"]
    require(
        any(
            b["spec"].get("cluster", {}).get("name") == CL
            and b["spec"].get("pluginConfiguration", {}).get("name")
            == "barman-cloud.cloudnative-pg.io"
            and b["status"].get("phase") == "completed"
            and b["status"].get("endWal")
            and 0
            <= time.time()
            - dt.datetime.fromisoformat(b["status"]["stoppedAt"].replace("Z", "+00:00")).timestamp()
            < 26 * 3600
            for b in backups
            if "status" in b
        ),
        "Recent native completed base backup missing",
    )

    members = {PRIMARY, SYNC, NEW if verify else OLD}
    pods = get(NS, "pods", "-l", "cnpg.io/cluster=" + CL)["items"]
    require({p["metadata"]["name"] for p in pods} == members, "Unexpected active instance set")
    for p in pods:
        name = p["metadata"]["name"]
        m = identity(p, name, TARGET_POD if name == OLD else None)
        node = PINS[name][2] if name in PINS else "node-0"
        require(
            owned(m)
            and p["spec"]["nodeName"] == node
            and m["labels"].get("role") == ("primary" if name == PRIMARY else "replica"),
            "Pod placement or roles changed",
        )
    claims = get(NS, "pvc", "-l", "cnpg.io/instanceName=" + OLD)["items"]
    require(
        [x["metadata"]["name"] for x in claims] == [OLD]
        and not get(NS, "jobs", "-l", "cnpg.io/instanceName=" + OLD)["items"],
        "Unexpected PVCs or Jobs targeted by vendor plugin",
    )
    for name in sorted(members | {OLD}):
        handle = claim(name, verify and name == OLD)
        vol = get("longhorn-system", "volumes.longhorn.io", handle)
        require(
            vol["spec"]["numberOfReplicas"] == 3
            and int(vol["spec"]["size"]) == 6 * GIB
            and (verify and name == OLD or vol["status"]["robustness"] == "healthy"),
            "Original or replacement storage unhealthy",
        )
    for key, val in (
        ("storage-over-provisioning-percentage", "100"),
        ("storage-minimal-available-percentage", "25"),
    ):
        require(
            get("longhorn-system", "settings.longhorn.io", key)["value"] == val,
            "Scheduler policy changed",
        )
    for n in DISKS:
        capacity(n, get("longhorn-system", "nodes.longhorn.io", n), mode != "plan", verify)
    sql_guards(verify)


def main():
    mode = sys.argv[1]
    if mode == "receipt":
        print(json.dumps(logical_receipt()))
        return
    require(mode in ("plan", "ready", "replace", "verify"), "Unknown operation")
    gates(mode, json.loads(sys.argv[2]))
    if mode == "replace":
        require(
            not MARKER.exists(),
            "Attempt already recorded; inspect retained original and replacement",
        )
        retain_original()
        sql_guards()
        identity(get(NS, "pod", OLD), OLD, TARGET_POD)
        # Fail closed if a previous command may already have reached Kubernetes.
        with MARKER.open("x") as f:
            f.write(TARGET_POD + "\n")
            f.flush()
            os.fsync(f.fileno())
        fd = os.open(MARKER.parent, os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        subprocess.run(
            [BINARY, "--kubeconfig", KUBE, "-n", NS, "destroy", CL, "6", "--keep-pvc"],
            timeout=90,
            check=True,
        )
    print(mode + " passed")


if __name__ == "__main__":
    main()
