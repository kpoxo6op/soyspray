"""Run on node-0. Create only disposable CNPG pilot resources."""

import argparse
import base64
import gzip
import hashlib
import io
import json
import math
import os
import re
import secrets
import stat
import struct
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree

BARMAN_IMAGE = "ghcr.io/cloudnative-pg/plugin-barman-cloud-sidecar@sha256:c669259e20ed1e11fad821f735c396c19d929985aa05b9544b13ecc8b5a386d0"
PLUGIN = "barman-cloud.cloudnative-pg.io"
PG = "postgresql.cnpg.io/v1"
BARMAN = "barmancloud.cnpg.io/v1"
LANES = {
    "authentik": ("authentik", 9445, "authentik-postgresql-daily", "0 30 3 * * *"),
    "immich": ("immich-cnpg", 9446, "immich-db-daily-a", "0 47 4 * * *"),
}
CAP_GIB = 24
CLASS = "cnpg-home-scratch-local-v1"
RAM = "cnpg-home-bounded-tmpfs-v1"
GIB = 1024**3
KUBE = ["kubectl", "--kubeconfig=/etc/kubernetes/admin.conf", "--request-timeout=20s"]
SOURCES = {
    "authentik": (
        "authentik",
        "authentik-postgresql",
        "7671630058247364631",
        6,
        30,
        "629a6348-e4cf-4c11-bb1c-bf3abd536a2d",
        "public.authentik_core_user",
    ),
    "immich": (
        "postgresql",
        "immich-db-a",
        "7636716030165340184",
        20,
        60,
        "3636ad88-1e60-4a24-8d64-d82509dc00b5",
        "public.asset",
    ),
}


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def historical_history_receipt(server, base_id, system, timeline, name):
    """Read only a protected receipt produced by the original history repair."""
    require(
        re.fullmatch(r"[a-z0-9-]+", server) and re.fullmatch(r"\d{8}T\d{6}", base_id),
        "Invalid receipt identity",
    )
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC
    directory = os.open("/var/lib/soyspray-cnpg-home", flags | os.O_DIRECTORY)
    try:
        info = os.fstat(directory)
        require(
            info.st_uid == 0 and stat.S_IMODE(info.st_mode) == 0o700,
            "Unprotected history receipt directory",
        )
        fd = os.open(f"{server}-{base_id}-history.json", flags, dir_fd=directory)
        try:
            info = os.fstat(fd)
            require(
                stat.S_ISREG(info.st_mode)
                and info.st_uid == 0
                and stat.S_IMODE(info.st_mode) == 0o600
                and info.st_nlink == 1
                and 0 < info.st_size <= 4096,
                "Unprotected history receipt",
            )
            with os.fdopen(fd, "rb", closefd=False) as stream:
                value = json.load(stream)
        finally:
            os.close(fd)
    finally:
        os.close(directory)
    require(
        isinstance(value, dict)
        and value.get("system") == system
        and value.get("base") == base_id
        and value.get("timeline") == timeline
        and value.get("history") == name
        and isinstance(value.get("readback_verified_at"), int)
        and value["readback_verified_at"] > 0
        and isinstance(value.get("sha256"), str)
        and re.fullmatch(r"[0-9a-f]{64}", value["sha256"]),
        "History receipt identity mismatch",
    )
    return value["sha256"]


def kube(*args, body=None):
    result = subprocess.run(
        KUBE + list(args), input=body, text=True, capture_output=True, timeout=45, check=False
    )
    # Errors can include a rendered manifest. Keep them out of operator logs.
    require(result.returncode == 0, f"kubectl {args[0]} failed ({result.returncode})")
    return result.stdout.strip()


def get(kind, ns, name):
    data = kube("get", kind, "-n", ns, name, "--ignore-not-found", "-o", "json")
    return json.loads(data) if data else {}


def sql(ns, pod, database, statement):
    return kube(
        "exec",
        "-n",
        ns,
        pod,
        "-c",
        "postgres",
        "--",
        "psql",
        "-XAtq",
        "-v",
        "ON_ERROR_STOP=1",
        "-d",
        database,
        "-c",
        statement,
    )


def wait(label, probe, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        result = probe()
        if result:
            return result
        time.sleep(5)
    raise RuntimeError(f"Timeout waiting for {label}")


def policy(api_peers, receiver_port, source=None):
    def ip(address):
        return {"ipBlock": {"cidr": address + "/32"}}

    def ports(number, *protocols):
        return [{"protocol": p, "port": number} for p in protocols]

    def namespace(name):
        return {"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": name}}}

    egress = [
        {"to": [ip("192.168.20.10")], "ports": ports(receiver_port, "TCP")},
        {"to": [ip("10.233.0.1")], "ports": ports(443, "TCP")},
        {"to": [ip(p) for p in api_peers], "ports": ports(6443, "TCP")},
        {"to": [namespace("kube-system"), ip("169.254.25.10")], "ports": ports(53, "TCP", "UDP")},
    ]
    if source:
        egress.append(
            {
                "to": [{"podSelector": {"matchLabels": {"cnpg.io/cluster": source}}}],
                "ports": ports(5432, "TCP"),
            }
        )
    return {
        "policyTypes": ["Ingress", "Egress"],
        "egress": egress,
        "ingress": [{"from": [namespace("cnpg-system")], "ports": ports(8000, "TCP")}],
    }


def contains(actual, expected):
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(
            k in actual and contains(actual[k], v) for k, v in expected.items()
        )
    if isinstance(expected, list):
        return (
            isinstance(actual, list)
            and len(actual) == len(expected)
            and all(contains(a, b) for a, b in zip(actual, expected, strict=True))
        )
    return actual == expected


def room(node, ns="longhorn-system"):
    obj = get("nodes.longhorn.io", ns, node)
    require(obj["spec"]["allowScheduling"], f"{node} is not schedulable")
    over = int(get("settings.longhorn.io", ns, "storage-over-provisioning-percentage")["value"])
    minimum = int(get("settings.longhorn.io", ns, "storage-minimal-available-percentage")["value"])
    disks = []
    for key, d in obj["status"]["diskStatus"].items():
        conf = obj["spec"]["disks"][key]
        if conf["allowScheduling"] and any(
            c["type"] == "Schedulable" and c["status"] == "True" for c in d["conditions"]
        ):
            disks.append(
                min(
                    (d["storageMaximum"] - conf["storageReserved"]) * over // 100
                    - d["storageScheduled"],
                    d["storageAvailable"] - d["storageMaximum"] * minimum // 100,
                )
            )
    return max(disks, default=0)


def application(body):
    meta = body["metadata"]
    ns, name = meta.get("namespace", ""), meta["name"]
    group = body["apiVersion"].split("/")[0]
    kind = body["kind"].lower() + "." + group
    existing = get(kind, ns or "default", name)
    if not existing:
        kube("create", "-f", "-", "-o", "name", body=json.dumps(body))
        existing = get(kind, ns or "default", name)
    require(contains(existing, body), f"Refusing to adopt mismatched {kind}/{name}")
    return existing


def scratch_class():
    application(
        {
            "apiVersion": "storage.k8s.io/v1",
            "kind": "StorageClass",
            "metadata": {"name": CLASS, "labels": {"soyspray.vip/cnpg-home-scratch": "true"}},
            "provisioner": "driver.longhorn.io",
            "reclaimPolicy": "Delete",
            "volumeBindingMode": "WaitForFirstConsumer",
            "parameters": {
                "numberOfReplicas": "1",
                "dataLocality": "strict-local",
                "dataEngine": "v1",
                "fsType": "ext4",
                "recurringJobSelector": "[]",
                "backupTargetName": "seagate-home",
            },
        }
    )


def pgdata_bytes(ns, pod, exclude_wal=False):
    cmd = 'du -sx -B1 "$PGDATA" | cut -f1'
    if exclude_wal:
        cmd = 'du -sx -B1 --exclude=pg_wal "$PGDATA" | cut -f1'
    return int(kube("exec", "-n", ns, pod, "-c", "postgres", "--", "sh", "-ec", cmd))


def scratch_size(occupied):
    return max(3, math.ceil((occupied + max(GIB, occupied // 4)) / GIB))


def lsn_number(lsn):
    require(re.fullmatch(r"[0-9A-F]{1,8}/[0-9A-F]{1,8}", lsn), "Invalid WAL LSN")
    hi, lo = lsn.split("/")
    return (int(hi, 16) << 32) + int(lo, 16)


def lsn_text(number):
    return f"{number >> 32:X}/{number & 0xFFFFFFFF:X}"


def wal_bounds(wal, size):
    require(
        re.fullmatch("[0-9A-F]{24}", wal)
        and size > 0
        and (1 << 32) % size == 0
        and int(wal[16:], 16) < (1 << 32) // size,
        "Invalid WAL segment geometry",
    )
    start = (int(wal[8:16], 16) << 32) + int(wal[16:], 16) * size
    return start, start + size


def existing_scratch(catalog, live_data, target, segment_size, fallback):
    # A Barman base excludes the production pg_wal spool. Reference both its
    # own database size and current files, plus every segment needed for replay.
    catalog_size = catalog.get("cluster_size", "")
    if not catalog_size.isdecimal() or int(catalog_size) < 1:
        return fallback
    begin, _ = wal_bounds(catalog["begin_wal"], segment_size)
    end = lsn_number(target)
    require(begin <= end < begin + 64 * segment_size, "Unexpected restore WAL span")
    replay = (1 + (end - begin) // segment_size) * segment_size
    return scratch_size(max(int(catalog_size), live_data) + replay)


def wal_records(ns, pod, timeline, start, stop):
    # Decode inside the local postgres pod. Only record coordinates, lengths and
    # an allowlisted classification leave it. Unknown record types fail closed.
    script = r"""set -eo pipefail
"$(pg_config --bindir)/pg_waldump" --path="$PGDATA/pg_wal" --timeline="$1" --start="$2" --end="$3" --limit=18 |
awk '/^rmgr:/ {
    mgr=$2; d=$0; sub(/^.*desc: /,"",d); split(d,n," ");
    l=$0; sub(/^.*lsn: /,"",l); sub(/,.*/,"",l);
    size=$0; sub(/^.*len \(rec\/tot\): *[0-9]+\/ */,"",size); sub(/,.*/,"",size);
    safe=(mgr=="Standby" && n[1]=="RUNNING_XACTS") || (mgr=="XLOG" && n[1]=="CHECKPOINT_ONLINE");
    print l, size, (safe ? "metadata" : "other")
}'"""
    out = kube(
        "exec",
        "-n",
        ns,
        pod,
        "-c",
        "postgres",
        "--",
        "bash",
        "-c",
        script,
        "wal",
        str(timeline),
        lsn_text(start),
        lsn_text(stop),
    )
    rows = []
    for line in out.splitlines():
        lsn, size, kind = line.split()
        rows.append((lsn_number(lsn), int(size), kind))
    return rows


def sealed_target(ns, pod, base_end, archived, timeline, size):
    if not re.fullmatch("[0-9A-F]{24}", archived) or int(archived[:8], 16) != timeline:
        return None
    end = lsn_number(base_end)
    _, complete_end = wal_bounds(archived, size)
    if complete_end <= end:
        return None
    rows = wal_records(ns, pod, timeline, end, min(complete_end, end + size * 2))
    for i, (lsn, length, _) in enumerate(rows):
        # A following decoded record or a complete same-page record proves that
        # recovery need not fetch an unsealed next segment to replay this one.
        if lsn > end and (
            i + 1 < len(rows)
            or (length > 0 and lsn % 8192 + length <= 8192 and lsn + length <= complete_end)
        ):
            return lsn_text(lsn)
    return None


def metadata_tail(rows, boundary, flush):
    # Require an unbroken set of complete same-page records, from immediately
    # after the long WAL header to the exact flush LSN on these 64-bit instances.
    cursor = boundary + 40
    if not rows or len(rows) >= 18:
        return False
    for begin, length, kind in rows:
        if kind != "metadata" or begin != cursor or length <= 0 or begin % 8192 + length > 8192:
            return False
        cursor += (length + 7) & ~7
    return cursor == flush


class Pilot:
    def __init__(self, database, run):
        self.db = database
        self.ns, self.src, self.system, self.gib, self.days, self.uid, self.table = SOURCES[
            database
        ]
        self.lane, self.port, self.schedule, self.cron = LANES[database]
        self.endpoint = f"https://192.168.20.10:{self.port}"
        self.bucket = f"cnpg-{database}-home"
        self.drill = f"cnpg-home-drill-{database}"
        self.replica = f"home-{database}-{run}"
        self.restored = f"pitr-{run}"
        self.run = run
        self.labels = {"soyspray.vip/cnpg-home-source": database, "soyspray.vip/cnpg-home-run": run}
        self.server = self.replica
        self.ram_token = None
        self.scratch_node = "node-2"

    def create(self, api, kind, ns, name, spec):
        metadata = {"name": name, "namespace": ns, "labels": self.labels}
        payload = {"apiVersion": api, "kind": kind, "metadata": metadata, "spec": spec}
        kube("create", "-f", "-", "-o", "name", body=json.dumps(payload))

    def inspect(self):
        source = get("clusters.postgresql.cnpg.io", self.ns, self.src)
        status, spec = source["status"], source["spec"]
        require(
            source["metadata"]["uid"] == self.uid and status["systemID"] == self.system,
            "Unexpected source identity",
        )
        require(
            status.get("readyInstances") == spec["instances"]
            and status["phase"] == "Cluster in healthy state",
            "Source is not healthy",
        )
        require(
            any(
                c["type"] == "ContinuousArchiving" and c["status"] == "True"
                for c in status["conditions"]
            ),
            "Source archive is not healthy",
        )
        archived = [p for p in spec["plugins"] if p.get("isWALArchiver")]
        require(
            len(archived) == 1
            and archived[0]["name"] == PLUGIN
            and archived[0]["parameters"]["barmanObjectName"] == self.db + "-offsite"
            and spec["postgresql"]["parameters"]["archive_timeout"]
            == ("270s" if self.db == "authentik" else "5min"),
            "Source archive has changed",
        )
        store = get("objectstores.barmancloud.cnpg.io", self.ns, self.db + "-offsite")
        require(
            store["spec"]["retentionPolicy"] == f"{self.days}d"
            and store["spec"]["configuration"]["destinationPath"].startswith(
                "s3://immich-offsite-archive-au2/"
            ),
            "Source archive retention or location has changed",
        )
        require(
            spec["storage"]["size"] == f"{self.gib}Gi"
            and spec["storage"]["storageClass"] == "longhorn",
            "Review scratch PVC sizing",
        )
        self.primary = status["currentPrimary"]
        require(
            not spec.get("walStorage") and not spec.get("tablespaces"), "Review non-default storage"
        )
        occupied = pgdata_bytes(self.ns, self.primary)
        self.scratch = scratch_size(occupied)
        self.spec = spec
        self.certs = status["certificates"]
        timeout = spec["postgresql"]["parameters"]["archive_timeout"]
        print(
            f"{self.db}: production healthy, AWS WAL timeout {timeout}, retention {self.days}d, "
            f"PGDATA {occupied} bytes, sequential {self.scratch}Gi scratch",
            flush=True,
        )

        return self.production_evidence()

    def production_evidence(self):
        schedule = get("scheduledbackups.postgresql.cnpg.io", self.ns, self.schedule)
        spec = schedule["spec"]
        require(
            spec["cluster"]["name"] == self.src
            and spec["method"] == "plugin"
            and spec["pluginConfiguration"] == {"name": PLUGIN}
            and spec["schedule"] == self.cron
            and spec.get("target") == "prefer-standby"
            and not spec.get("suspend", False),
            "The AWS daily base backup schedule changed or is suspended",
        )
        uid = schedule["metadata"]["uid"]
        backups = json.loads(
            kube(
                "get",
                "backups.postgresql.cnpg.io",
                "-n",
                self.ns,
                "-l",
                f"cnpg.io/scheduled-backup={self.schedule}",
                "-o",
                "json",
            )
        )["items"]
        completed = [
            b["status"]["stoppedAt"]
            for b in backups
            if b.get("status", {}).get("phase") == "completed"
            and b["status"].get("pluginMetadata", {}).get("clusterUID") == self.uid
            and any(
                r["uid"] == uid and r["kind"] == "ScheduledBackup"
                for r in b["metadata"].get("ownerReferences", [])
            )
        ]
        require(completed, "Missing a completed backup owned by the production schedule")
        latest = datetime.fromisoformat(max(completed).replace("Z", "+00:00"))
        scheduled = datetime.fromisoformat(
            schedule["status"]["lastScheduleTime"].replace("Z", "+00:00")
        )
        require(
            scheduled <= latest <= datetime.now(timezone.utc)
            and datetime.now(timezone.utc) - latest <= timedelta(hours=30),
            "Latest scheduled AWS base has not completed or is stale",
        )
        slots = sql(
            self.ns,
            self.primary,
            "postgres",
            "SELECT slot_type || ':' || slot_name "
            "FROM pg_replication_slots WHERE NOT temporary ORDER BY slot_name",
        ).splitlines()
        print(
            f"{self.schedule}: last completed AWS base {latest.isoformat()}, permanent slots {len(slots)}",
            flush=True,
        )
        return uid, spec, slots, latest

    def ram_manifest(self):
        token = self.ram_token
        require(re.fullmatch("[0-9a-f]{32}", token or ""), "Explicit mount token required")
        name = "cnpg-home-" + token
        return {
            "apiVersion": "v1",
            "kind": "PersistentVolume",
            "metadata": {"name": name, "labels": {**self.labels, "soyspray.vip/cnpg-ram": token}},
            "spec": {
                "capacity": {"storage": "3Gi"},
                "accessModes": ["ReadWriteOnce"],
                "volumeMode": "Filesystem",
                "storageClassName": RAM,
                "persistentVolumeReclaimPolicy": "Retain",
                "local": {"path": f"/run/soyspray-cnpg-ram-slot/data-{token}"},
                "claimRef": {"namespace": self.drill, "name": self.restored + "-1"},
                "nodeAffinity": {
                    "required": {
                        "nodeSelectorTerms": [
                            {
                                "matchExpressions": [
                                    {
                                        "key": "kubernetes.io/hostname",
                                        "operator": "In",
                                        "values": ["node-1"],
                                    }
                                ]
                            }
                        ]
                    }
                },
            },
        }

    def ram_capacity(self):
        from kubernetes.utils.quantity import parse_quantity

        require(
            self.scratch == 3 and self.scratch_node == "node-1",
            "Native PITR exceeds bounded 3Gi node-1 workspace",
        )
        node = get("node", "default", "node-1")
        conditions = {c["type"]: c["status"] for c in node["status"]["conditions"]}
        require(
            conditions.get("Ready") == "True"
            and all(
                conditions.get(k) == "False"
                for k in ("PIDPressure", "DiskPressure", "MemoryPressure", "NetworkUnavailable")
            )
            and not node["spec"].get("unschedulable")
            and node["metadata"]["labels"].get("kubernetes.io/hostname") == "node-1",
            "Independent node not ready for a bounded memory restore",
        )
        allocated = kube("describe", "node", "node-1").partition("Allocated resources:")[2]
        requests = re.search(r"(?m)^\s*memory\s+([0-9A-Za-z.]+)\s+\(", allocated)
        require(
            requests
            and parse_quantity(node["status"]["allocatable"]["memory"])
            - parse_quantity(requests[1])
            >= 16 * GIB,
            "Insufficient unrequested memory after a 4Gi restore reservation",
        )
        print("Bounded 3Gi tmpfs on node-1; 4Gi pod memory, 750m CPU limit", flush=True)

    def ram_create(self):
        self.ram_capacity()
        application(
            {
                "apiVersion": "storage.k8s.io/v1",
                "kind": "StorageClass",
                "metadata": {"name": RAM, "labels": {"soyspray.vip/cnpg-home-scratch": "true"}},
                "provisioner": "kubernetes.io/no-provisioner",
                "reclaimPolicy": "Retain",
                "volumeBindingMode": "WaitForFirstConsumer",
            }
        )
        manifest = self.ram_manifest()
        require(not get("pv", "default", manifest["metadata"]["name"]), "Existing RAM PV")
        kube("create", "-f", "-", "-o", "name", body=json.dumps(manifest))
        pv = get("pv", "default", manifest["metadata"]["name"])
        require(contains(pv, manifest), "PV identity changed")
        self.ram_uid = pv["metadata"]["uid"]

    def ram_released(self):
        require(
            not get("persistentvolume", "default", self.ram_manifest()["metadata"]["name"])
            and not get("pvc", self.drill, self.restored + "-1")
            and not get("clusters.postgresql.cnpg.io", self.drill, self.restored)
            and not kube("get", "pods", "-n", self.drill, "-o", "name"),
            "Owned PV, PVC, Cluster or drill pods remain; preserve mount for investigation",
        )

    def ram_remove_pv(self):
        from kubernetes import client, config

        spec = self.ram_manifest()
        pv = get("pv", "default", spec["metadata"]["name"])
        require(
            contains(pv, spec)
            and pv["metadata"]["uid"] == self.ram_uid
            and not get("pvc", self.drill, self.restored + "-1")
            and not kube("get", "pods", "-n", self.drill, "-o", "name"),
            "Bound RAM PV still in use or identity changed",
        )
        config.load_kube_config(config_file="/etc/kubernetes/admin.conf")
        client.CoreV1Api().delete_persistent_volume(
            spec["metadata"]["name"],
            body=client.V1DeleteOptions(preconditions=client.V1Preconditions(uid=self.ram_uid)),
        )
        wait(
            "owned RAM PV deletion", lambda: not get("pv", "default", spec["metadata"]["name"]), 90
        )
        self.ram_released()

    def verify_placement(self, ns, pod, node):
        workload = get("pod", ns, pod)
        claims = [
            v["persistentVolumeClaim"]["claimName"]
            for v in workload["spec"]["volumes"]
            if "persistentVolumeClaim" in v
        ]
        require(
            workload["spec"]["nodeName"] == node and len(claims) == 1,
            "Unexpected scratch placement",
        )
        pvc = get("pvc", ns, claims[0])
        handle = pvc["spec"]["volumeName"]
        if self.ram_token:
            manifest = self.ram_manifest()
            pv = get("pv", "default", handle)
            require(
                ns == self.drill
                and node == "node-1"
                and pvc["spec"]["storageClassName"] == RAM
                and handle == manifest["metadata"]["name"]
                and contains(pv, manifest)
                and pv["metadata"]["uid"] == self.ram_uid
                and pv["spec"]["claimRef"]["uid"] == pvc["metadata"]["uid"]
                and pv["status"]["phase"] == "Bound",
                "Disposable restore did not bind the exact preassigned memory PV",
            )
            return
        require(
            pvc["spec"]["storageClassName"] == CLASS and handle == "pvc-" + pvc["metadata"]["uid"],
            "Unexpected disposable claim identity",
        )
        volume = get("volumes.longhorn.io", "longhorn-system", handle)
        require(
            volume["spec"]["numberOfReplicas"] == 1
            and volume["spec"]["dataLocality"] == "strict-local"
            and volume["spec"]["nodeID"] == node,
            "Unexpected scratch volume attachment",
        )
        replicas = json.loads(
            kube(
                "get",
                "replicas.longhorn.io",
                "-n",
                "longhorn-system",
                "-l",
                "longhornvolume=" + handle,
                "-o",
                "json",
            )
        )["items"]
        require(
            len(replicas) == 1 and replicas[0]["spec"]["nodeID"] == node,
            "Unexpected physical scratch replica",
        )

    def scratch_capacity(self):
        if self.ram_token:
            return self.ram_capacity()
        jobs = json.loads(
            kube("get", "recurringjobs.longhorn.io", "-n", "longhorn-system", "-o", "json")
        )["items"]
        require(
            not any(
                "default" in j["spec"].get("groups", []) and j["spec"]["task"].startswith("backup")
                for j in jobs
            ),
            "Scratch claims would join a default backup group",
        )
        available = room(self.scratch_node)
        require(
            available >= self.scratch * GIB,
            f"{self.scratch_node} has {available} schedulable bytes for requested {self.scratch}Gi",
        )
        print(
            f"{self.scratch_node} has {available} schedulable bytes for one strict-local {self.scratch}Gi claim",
            flush=True,
        )

    def workspace(self, ns, cluster, writer):
        peers = ["192.168.20.10", "192.168.20.11", "192.168.20.12"]
        rules = policy(peers, self.port, self.src if writer else None)
        rules["podSelector"] = {"matchLabels": {"cnpg.io/cluster": cluster}}
        self.create("networking.k8s.io/v1", "NetworkPolicy", ns, cluster, rules)
        name = "cnpg-home-writer" if writer else "cnpg-home-reader"
        config = {
            "destinationPath": f"s3://{self.bucket}/archive/",
            "endpointURL": self.endpoint,
            "endpointCA": {"name": "cnpg-home-ca", "key": "ca.crt"},
            "s3Credentials": {
                "accessKeyId": {"name": name, "key": "AWS_ACCESS_KEY_ID"},
                "secretAccessKey": {"name": name, "key": "AWS_SECRET_ACCESS_KEY"},
                "region": {"name": name, "key": "AWS_REGION"},
            },
        }
        if writer:
            config.update({"data": {"compression": "gzip"}, "wal": {"compression": "gzip"}})
        # A bounded pilot never prunes. Production retention needs separate enablement.
        self.create(BARMAN, "ObjectStore", ns, cluster, {"configuration": config})

    def cluster_spec(self):
        return {
            "instances": 1,
            "imageName": self.spec["imageName"],
            "storage": {"size": f"{self.scratch}Gi", "storageClass": CLASS},
            "affinity": {"nodeSelector": {"kubernetes.io/hostname": self.scratch_node}},
            "postgresql": {
                "shared_preload_libraries": self.spec["postgresql"].get(
                    "shared_preload_libraries", []
                )
            },
        }

    def ready(self, ns, name):
        def probe():
            status = get("clusters.postgresql.cnpg.io", ns, name).get("status", {})
            if status.get("readyInstances") == 1 and status.get("systemID") == self.system:
                return status.get("currentPrimary")

        return wait(f"{name} ready with source system ID", probe, 900)

    def replica_spec(self):
        tls = self.certs["replicationTLSSecret"]
        upstream = {
            "name": "upstream",
            "connectionParameters": {
                "host": f"{self.src}-rw.{self.ns}.svc",
                "user": "streaming_replica",
                "sslmode": "verify-full",
                "dbname": "postgres",
            },
            "sslKey": {"name": tls, "key": "tls.key"},
            "sslCert": {"name": tls, "key": "tls.crt"},
            "sslRootCert": {"name": self.certs["serverCASecret"], "key": "ca.crt"},
        }
        spec = self.cluster_spec()
        spec.update(
            {
                "bootstrap": {
                    "pg_basebackup": {"source": "upstream", "database": self.db, "owner": self.db}
                },
                "replica": {"enabled": True, "source": "upstream"},
                "externalClusters": [upstream],
                "plugins": [
                    {
                        "name": PLUGIN,
                        "isWALArchiver": True,
                        "parameters": {"barmanObjectName": self.replica, "serverName": self.server},
                    }
                ],
            }
        )
        return spec

    def seed(self):
        self.create(PG, "Cluster", self.ns, self.replica, self.replica_spec())
        pod = self.ready(self.ns, self.replica)
        self.verify_placement(self.ns, pod, self.scratch_node)
        state = sql(
            self.ns,
            pod,
            "postgres",
            "SELECT pg_is_in_recovery() AND current_setting('archive_mode') = 'always' "
            "AND current_setting('primary_slot_name') = '' AND "
            "EXISTS (SELECT FROM pg_stat_wal_receiver WHERE status='streaming')",
        )
        require(
            state == "t",
            "Replica must stream without a permanent upstream slot and archive in recovery",
        )
        self.create(
            PG,
            "Backup",
            self.ns,
            self.replica,
            {
                "cluster": {"name": self.replica},
                "method": "plugin",
                "pluginConfiguration": {"name": PLUGIN},
                "target": "primary",
            },
        )

        def completed():
            status = get("backups.postgresql.cnpg.io", self.ns, self.replica).get("status", {})
            require(status.get("phase") != "failed", "Local Barman base failed")
            return status if status.get("phase") == "completed" else None

        backup = wait("local Barman base", completed, 1200)
        replica = get("clusters.postgresql.cnpg.io", self.ns, self.replica)
        require(
            backup["pluginMetadata"]["clusterUID"] == replica["metadata"]["uid"]
            and backup["instanceID"]["podName"] == pod,
            "Local base provenance mismatch",
        )
        return pod, backup

    def restore_spec(self, backup_id, lsn, timeline):
        spec = self.cluster_spec()
        spec.update(
            {
                "bootstrap": {
                    "recovery": {
                        "source": "home",
                        "database": self.db,
                        "owner": self.db,
                        "recoveryTarget": {
                            "backupID": backup_id,
                            "targetLSN": lsn,
                            "targetTLI": str(timeline),
                        },
                    }
                },
                "externalClusters": [
                    {
                        "name": "home",
                        "plugin": {
                            "name": PLUGIN,
                            "parameters": {
                                "barmanObjectName": self.restored,
                                "serverName": self.server,
                            },
                        },
                    }
                ],
            }
        )
        return spec

    def prove(self, budget):
        require(
            budget >= 2 * self.scratch,
            "Verify a dedicated hard-limited encrypted receiver budget first",
        )
        require(
            get("namespace", self.drill, self.drill), "Provision an isolated drill namespace first"
        )
        self.scratch_capacity()
        for resource in ("pods", "services", "networkpolicies"):
            require(
                not kube("get", resource, "-n", self.drill, "-o", "name"),
                "Drill namespace is not isolated",
            )
        prod_policies = json.loads(kube("get", "networkpolicies", "-n", self.ns, "-o", "json"))
        require(
            all(
                p["spec"]["podSelector"].get("matchLabels", {}).get("cnpg.io/cluster")
                not in (None, self.replica)
                for p in prod_policies["items"]
            ),
            "Review ingress/egress policies selecting pilot pods",
        )
        sync = sql(self.ns, self.primary, "postgres", "SHOW synchronous_standby_names")
        require(
            "*" not in sync and self.replica not in sync, "Pilot could affect synchronous commit"
        )
        require(
            sql(
                self.ns,
                self.primary,
                "postgres",
                "SELECT current_setting('max_wal_senders')::int - count(*) >= 3 FROM pg_stat_replication",
            )
            == "t",
            "Insufficient WAL sender headroom",
        )
        scratch_class()
        self.workspace(self.ns, self.replica, True)
        self.workspace(self.drill, self.restored, False)
        pod, backup = self.seed()
        end = backup["endLSN"]
        timeline = int(backup["endWal"][:8], 16)
        size = int(
            sql(
                self.ns,
                self.primary,
                "postgres",
                "SELECT pg_size_bytes(current_setting('wal_segment_size'))",
            )
        )
        started = time.monotonic()
        previous = None

        def target():
            nonlocal previous
            archived = sql(
                self.ns,
                pod,
                "postgres",
                "SELECT coalesce(last_archived_wal,'') FROM pg_stat_archiver",
            )
            if archived == previous:
                return None
            previous = archived
            return sealed_target(self.ns, pod, end, archived, timeline, size)

        lsn = wait("actual post-base WAL record in a completed local segment", target, 1800)
        completion_delay = time.monotonic() - started
        self.base_coverage(backup["backupId"], repair=True, through_lsn=lsn)
        standby_gib = self.scratch
        clone_bytes = pgdata_bytes(self.ns, pod)
        self.scratch = scratch_size(clone_bytes)
        self.teardown(self.ns, self.replica)
        return self.restore_proof(backup, lsn, timeline, standby_gib, completion_delay)

    def archive_signing(self, role):
        require(role in ("reader", "writer"), "Unknown archive role")
        ns = self.drill if role == "reader" else self.ns
        reader, trust = [get("secret", ns, n) for n in (f"cnpg-home-{role}", "cnpg-home-ca")]
        for obj in (reader, trust):
            require(
                obj.get("immutable")
                and obj["metadata"].get("labels", {}).get("soyspray.vip/cnpg-home-lane") == self.db,
                "Unowned local reader configuration",
            )
        signing = [
            base64.b64decode(reader["data"][n], validate=True).decode()
            for n in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_REGION")
        ]
        require(
            all(re.fullmatch("[a-zA-Z0-9+/=_-]+", x) for x in signing)
            and signing[2] == "us-east-1",
            "Invalid local reader configuration",
        )
        ca = Path("/etc/soyspray-seagate/tls/ca.pem")
        require(
            ca.read_bytes() == base64.b64decode(trust["data"]["ca.crt"], validate=True),
            "Local CA mismatch",
        )
        return signing, str(ca)

    def archive_catalog(self, base_id):
        require(re.fullmatch(r"\d{8}T\d{6}", base_id), "Explicit Barman base ID required")
        signing, ca = self.archive_signing("reader")
        root = f"{self.bucket}/archive/{self.server}/"
        info, code = signed_request(
            signing, str(ca), self.endpoint, root + f"base/{base_id}/backup.info"
        )
        require(code == "200", "Specified local Barman base metadata is unavailable")
        values = dict(row.split("=", 1) for row in info.splitlines() if "=" in row)
        segment = values.get("end_wal", "")
        endpoint = values.get("end_xlog", "")
        end = lsn_number(endpoint)
        require(
            values.get("status") == "DONE"
            and values.get("systemid") == self.system
            and re.fullmatch("[0-9A-F]{24}", segment),
            "Barman base is incomplete or belongs to another system",
        )
        timeline = int(segment[:8], 16)
        require(str(timeline) == values.get("timeline"), "Barman timeline mismatch")
        size = int(
            sql(
                self.ns,
                self.primary,
                "postgres",
                "SELECT pg_size_bytes(current_setting('wal_segment_size'))",
            )
        )
        lo, hi = wal_bounds(segment, size)
        require(lo <= end <= hi, "Base end LSN does not match its WAL segment")
        return values, root, timeline, size

    def check_repair_capacity(self):
        label = f"soyspray-seagate-{self.lane}"
        mount = f"/run/{label}/data"
        device = subprocess.check_output(
            ["findmnt", "-rnM", mount, "-o", "SOURCE"], text=True
        ).strip()
        require(device == "/dev/mapper/" + label, "Wrong encrypted WAL receiver")
        cap = int(subprocess.check_output(["blockdev", "--getsize64", device], text=True))
        space = os.statvfs(mount)
        require(
            (CAP_GIB - 1) * GIB < cap <= CAP_GIB * GIB and space.f_bavail * space.f_frsize > GIB,
            "Insufficient verified receiver capacity for WAL repair",
        )

    def timeline_history(
        self, base_id, *, repair=False, inspect=False, expected=None, historical=False
    ):
        values, root, timeline, _ = self.archive_catalog(base_id)
        if timeline == 1:
            require(not expected, "Timeline 1 has no history file")
            return
        name = f"{timeline:08X}.history"
        require(not expected or expected == name, "Requested history is not the base timeline")
        first_lsn = lsn_number(values["begin_xlog"])
        read, ca = self.archive_signing("reader")
        key = root + "wals/" + name + ".gz"
        stored, code = signed_request(read, ca, self.endpoint, key, binary=True, limit=65536)
        require(code in ("200", "404"), "Cannot identify local timeline history")
        if code == "200":
            raw = valid_history(stored, timeline, first_lsn)
        elif not (repair or inspect):
            raise RuntimeError(f"Missing native history {name} for local base {base_id}")
        pod = get("pod", self.ns, self.primary)
        native = [
            c["image"]
            for c in pod["spec"].get("containers", []) + pod["spec"].get("initContainers", [])
            if c["name"] == "plugin-barman-cloud"
        ]
        require(native == [BARMAN_IMAGE], "Unreviewed native history encoder")
        identity = sql(
            self.ns,
            self.primary,
            "postgres",
            "SELECT system_identifier, pg_walfile_name(pg_current_wal_flush_lsn()) FROM pg_control_system() WHERE NOT pg_is_in_recovery()",
        ).split("|")
        if (
            historical
            and not repair
            and not inspect
            and code == "200"
            and len(identity) == 2
            and identity[0] == self.system
            and identity[1][:8] != name[:8]
        ):
            digest = historical_history_receipt(self.server, base_id, self.system, timeline, name)
            require(
                hashlib.sha256(raw).hexdigest() == digest,
                "Archived history differs from prior verified receipt",
            )
            print(
                f"{self.server}/{base_id}: historical timeline verified against prior independent readback",
                flush=True,
            )
            return
        require(
            len(identity) == 2 and identity[0] == self.system and identity[1][:8] == name[:8],
            "History requires original active timeline and system",
        )
        digest = kube(
            "exec",
            "-n",
            self.ns,
            self.primary,
            "-c",
            "postgres",
            "--",
            "sh",
            "-ec",
            'f="$PGDATA/pg_wal/$1"; test -f "$f" && test ! -L "$f"; n=$(stat -c %s "$f"); test "$n" -gt 0 && test "$n" -le 32768; sha256sum "$f" | cut -d" " -f1',
            "history",
            name,
        )
        require(re.fullmatch("[0-9a-f]{64}", digest), "Source history check failed")
        if code == "404":
            encoder = """import sys
from barman.clients.cloud_walarchive import CloudWalUploader
name,server,key=sys.argv[1:]
class Transport:
    path='archive'
    def upload_fileobj(self,fileobj,key,override_tags=None):
        if key!=sys.argv[3]: raise ValueError('unexpected native history key')
        out=fileobj.read(65537)
        if len(out)>65536: raise ValueError('oversized history')
        sys.stdout.buffer.write(out)
CloudWalUploader(Transport(),server,compression='gzip').upload_wal('/var/lib/postgresql/data/pgdata/pg_wal/'+name)"""
            proc = subprocess.run(
                KUBE
                + [
                    "exec",
                    "-n",
                    self.ns,
                    self.primary,
                    "-c",
                    "plugin-barman-cloud",
                    "--",
                    "python3",
                    "-B",
                    "-c",
                    encoder,
                    name,
                    self.server,
                    key.split("/", 1)[1],
                ],
                capture_output=True,
                timeout=45,
            )
            require(proc.returncode == 0, "Native Barman history encoder failed")
            raw = valid_history(proc.stdout, timeline, first_lsn)
            require(
                hashlib.sha256(raw).hexdigest() == digest
                and get("pod", self.ns, self.primary)["metadata"]["uid"] == pod["metadata"]["uid"]
                and get("clusters.postgresql.cnpg.io", self.ns, self.src)["status"][
                    "currentPrimary"
                ]
                == self.primary,
                "Source history or primary changed",
            )
            if repair:
                self.check_repair_capacity()
                write, writer_ca = self.archive_signing("writer")
                require(
                    write[0] != read[0] and writer_ca == ca, "Receiver roles must be independent"
                )
                _, result = signed_request(write, ca, self.endpoint, key, payload=proc.stdout)
                require(result in ("200", "201", "412"), "Conditional local history publish failed")
                stored, result = signed_request(
                    read, ca, self.endpoint, key, binary=True, limit=65536
                )
                require(result == "200", "Independent history readback unavailable")
                raw = valid_history(stored, timeline, first_lsn)
        require(hashlib.sha256(raw).hexdigest() == digest, "History differs from verified primary")
        print(
            f"{self.server}/{base_id} timeline {timeline}: {name}, {len(raw)} source bytes, "
            + (
                "native encoding verified; upload pending"
                if code == "404" and not repair
                else "verified by independent archive reader"
            ),
            flush=True,
        )
        if repair:
            write_state(
                Path("/var/lib/soyspray-cnpg-home") / f"{self.server}-{base_id}-history.json",
                {
                    "system": self.system,
                    "timeline": timeline,
                    "base": base_id,
                    "history": name,
                    "sha256": digest,
                    "readback_verified_at": int(time.time()),
                },
            )

    def base_coverage(
        self,
        base_id,
        *,
        repair=False,
        expected=None,
        inspect_repair=False,
        through_lsn=None,
        historical=False,
    ):
        values, root, timeline, size = self.archive_catalog(base_id)
        if not expected and not inspect_repair:
            self.timeline_history(base_id, repair=repair, historical=historical)
        first, last = values["begin_wal"], values["end_wal"]
        begin, _ = wal_bounds(first, size)
        finish, _ = wal_bounds(last, size)
        require(
            first[:8] == last[:8]
            and begin <= finish <= begin + 63 * size
            and size == int(values["xlog_segment_size"]) == 16 * 1024**2
            and begin <= lsn_number(values["begin_xlog"]) < begin + size,
            "Unexpected base WAL range",
        )
        if through_lsn is not None:
            target = lsn_number(through_lsn)
            require(
                lsn_number(values["end_xlog"]) < target < begin + 64 * size,
                "Post-base WAL target outside bounded coverage check",
            )
            finish = max(finish, target // size * size)
        signing, ca = self.archive_signing("reader")
        missing = []
        for pos in range(begin, finish + 1, size):
            wal = f"{timeline:08X}{pos >> 32:08X}{(pos & 0xFFFFFFFF) // size:08X}"
            _, status = signed_request(
                signing, ca, self.endpoint, root + f"wals/{wal[:16]}/{wal}.gz", "--head"
            )
            require(status in ("200", "404"), "Cannot inspect required base WAL")
            if status == "404":
                missing.append(wal)
        if expected:
            require(expected == first, "Requested WAL is not the exact base start segment")
        if not missing and not (expected and (repair or inspect_repair)):
            return first, last
        require(
            (repair or inspect_repair) and missing in ([first], []),
            f"Required local WAL missing for base {base_id}: {','.join(missing)}",
        )
        # This repair handles a single closed segment starting at the long page header;
        # records crossing into another segment or a different timeline require separate review.
        require(
            lsn_number(values["begin_xlog"]) == begin + 40, "Unsupported first-segment boundary"
        )
        source, current, source_size = sql(
            self.ns,
            self.primary,
            "postgres",
            "SELECT system_identifier, pg_walfile_name(pg_current_wal_flush_lsn()), "
            "pg_size_bytes(current_setting('wal_segment_size')) FROM pg_control_system() "
            "WHERE NOT pg_is_in_recovery()",
        ).split("|")
        require(
            source == self.system
            and current[:8] == first[:8]
            and current > first
            and int(source_size) == size,
            "Original primary no longer has the expected live timeline and closed segment",
        )
        pod = get("pod", self.ns, self.primary)
        uid = pod["metadata"]["uid"]
        native = [
            c
            for c in pod["spec"].get("initContainers", []) + pod["spec"].get("containers", [])
            if c["name"] == "plugin-barman-cloud"
        ]
        require(
            len(native) == 1 and native[0]["image"] == BARMAN_IMAGE,
            "Unreviewed native Barman image",
        )
        verify = r"""set -euo pipefail
file="$PGDATA/pg_wal/$1"
test -f "$file" && test ! -L "$file" && test "$(stat -c %s "$file")" = 16777216
"$(pg_config --bindir)/pg_waldump" -p "$PGDATA/pg_wal" -t "$2" -s "$3" -e "$4" |
awk '/^rmgr:/ {n++; d=$0;sub(/^.*desc: /,"",d);split(d,op," ");s=$0;sub(/^.*lsn: /,"",s);sub(/,.*/,"",s);if(n==1) a=s;last=op[1]} END {if(n<1 || last!="SWITCH") exit 1; print n,a}'
sha256sum "$file" | cut -d' ' -f1"""
        report = kube(
            "exec",
            "-n",
            self.ns,
            self.primary,
            "-c",
            "postgres",
            "--",
            "bash",
            "-c",
            verify,
            "verify",
            first,
            str(timeline),
            lsn_text(begin + 40),
            lsn_text(begin + size),
        ).split()
        require(
            len(report) == 3
            and report[0].isdigit()
            and lsn_number(report[1]) == begin + 40
            and re.fullmatch("[a-f0-9]{64}", report[2]),
            "Full source WAL CRC validation failed",
        )
        print(
            f"Base {base_id} first WAL {first}, state {'missing' if missing else 'present'}, "
            f"{size} bytes, {report[0]} CRC-validated records through SWITCH",
            flush=True,
        )
        key = root + f"wals/{first[:16]}/{first}.gz"
        # The official helper produces its exact Barman gzip representation/key. Replace only
        # its network transport: no receiver credentials enter the production sidecar.
        if missing:
            self.check_repair_capacity()
            archive = """import sys
from barman.clients.cloud_walarchive import CloudWalUploader
wal,server,expected = sys.argv[1:]
class Transport:
    path = 'archive'
    def upload_fileobj(self,fileobj,key,override_tags=None):
        if key != expected: raise RuntimeError('native key mismatch')
        data=fileobj.read(17*1024**2+1)
        if len(data)>17*1024**2: raise RuntimeError('native gzip exceeds bound')
        sys.stdout.buffer.write(data)
CloudWalUploader(Transport(),server,compression='gzip').upload_wal('/var/lib/postgresql/data/pgdata/pg_wal/'+wal)"""
            payload = subprocess.run(
                KUBE
                + [
                    "exec",
                    "-n",
                    self.ns,
                    self.primary,
                    "-c",
                    "plugin-barman-cloud",
                    "--",
                    "python3",
                    "-B",
                    "-c",
                    archive,
                    first,
                    self.server,
                    key.split("/", 1)[1],
                ],
                capture_output=True,
                timeout=90,
            )
            require(payload.returncode == 0, "Native Barman bounded WAL encoder failed")
            validate_segment(payload.stdout, self.system, timeline, begin, size, report[2])
            require(
                get("pod", self.ns, self.primary)["metadata"]["uid"] == uid
                and get("clusters.postgresql.cnpg.io", self.ns, self.src)["status"][
                    "currentPrimary"
                ]
                == self.primary,
                "Primary changed during bounded read; no upload",
            )
            if not repair:
                print(
                    "Verified native Barman encoding and source identity; conditional upload pending",
                    flush=True,
                )
                return first, last
            writer, writer_ca = self.archive_signing("writer")
            require(
                writer[0] != signing[0] and writer_ca == ca, "Receiver identity separation failed"
            )
            _, status = signed_request(writer, ca, self.endpoint, key, payload=payload.stdout)
            require(status in ("200", "201", "412"), "Conditional archive publish failed")
        stored, status = signed_request(signing, ca, self.endpoint, key, binary=True)
        require(status == "200", "Independent round-trip reader cannot retrieve WAL")
        validate_segment(stored, self.system, timeline, begin, size, report[2])
        if not repair:
            return first, last
        write_state(
            Path("/var/lib/soyspray-cnpg-home") / f"{self.server}-{base_id}-wal.json",
            {
                "system": self.system,
                "server": self.server,
                "base": base_id,
                "timeline": timeline,
                "first": first,
                "last": last,
                "sha256": report[2],
                "source_records": int(report[0]),
                "readback_verified_at": int(time.time()),
            },
        )
        print(
            f"Verified immutable first WAL for {self.server}/{base_id} via independent reader",
            flush=True,
        )
        return first, last

    def existing_target(self, base_id):
        require(re.fullmatch(r"\d{8}T\d{6}", base_id), "Explicit complete Barman base ID required")
        namespace = get("namespace", self.drill, self.drill)
        require(
            namespace["metadata"].get("labels", {}).get("soyspray.vip/cnpg-home-lane") == self.db,
            "Restore namespace is not owned by this source",
        )
        for resource in ("pods", "services", "networkpolicies", "rolebindings"):
            require(
                not kube("get", resource, "-n", self.drill, "-o", "name"),
                "Clean drill namespace required",
            )
        signing, ca = self.archive_signing("reader")
        values, root, timeline, size = self.archive_catalog(base_id)
        self.base_coverage(base_id)
        segment, endpoint = values["end_wal"], values["end_xlog"]
        lo, _ = wal_bounds(segment, size)
        for offset in range(3):
            start = lo + offset * size
            wal = f"{timeline:08X}{start >> 32:08X}{(start & 0xFFFFFFFF) // size:08X}"
            _, code = signed_request(
                signing, str(ca), self.endpoint, root + f"wals/{wal[:16]}/{wal}.gz", "--head"
            )
            if code == "404":
                break
            require(code == "200", "Scoped reader cannot access expected complete home WAL")
            target = sealed_target(self.ns, self.primary, endpoint, wal, timeline, size)
            if target:
                self.scratch = existing_scratch(
                    values,
                    pgdata_bytes(self.ns, self.primary, exclude_wal=True),
                    target,
                    size,
                    self.scratch,
                )
                print(
                    f"Verified existing local catalog: {self.server} base {base_id}, system {self.system}, "
                    f"timeline {timeline}, completed post-base record {target}",
                    flush=True,
                )
                return {"backupId": base_id}, target, timeline
        raise RuntimeError(
            "No verified complete post-base record in the bounded local archive range"
        )

    def recovered_sql(self, pod, target, timeline):
        # CNPG stops/restarts PostgreSQL after its full-recovery Job. The marker
        # written by PostgreSQL at promotion survives that restart.
        expected = lsn_number(target)
        fields = sql(
            self.drill,
            pod,
            self.db,
            "SELECT NOT pg_is_in_recovery(), system_identifier, "
            f"EXISTS (SELECT FROM {self.table} LIMIT 1), coalesce(pg_last_wal_replay_lsn()::text,''), "
            "CASE WHEN NOT pg_is_in_recovery() THEN left(pg_walfile_name(pg_current_wal_lsn()),8) ELSE '' END "
            "FROM pg_control_system()",
        ).split("|")
        require(len(fields) == 5, "Invalid restored SQL evidence")
        primary, system, rows, last, child = fields
        print(
            f"Restored SQL primary={primary} matching_system={system == self.system} "
            f"application_row_exists={rows} reported_replay={last or 'NULL'} child_timeline={child}",
            flush=True,
        )
        require(
            primary == "t"
            and system == self.system
            and rows == "t"
            and (not last or lsn_number(last) >= expected)
            and re.fullmatch("[0-9A-F]{8}", child)
            and int(child, 16) > timeline,
            "Restored primary, system, application or replay evidence failed",
        )
        # Only allowlisted coordinates/reason leave SQL. Inspect the LAST noncomment
        # ancestry record, not an older parent's otherwise-valid recovery marker.
        pattern = (
            r"^\s*([0-9]+)\s+([0-9A-F]+/[0-9A-F]+)\s+(after|before) LSN ([0-9A-F]+/[0-9A-F]+)\s*$"
        )
        report = sql(
            self.drill,
            pod,
            self.db,
            f"SELECT array_to_string(regexp_match(line,'{pattern}'),'|') FROM "
            f"regexp_split_to_table(pg_read_file('pg_wal/{child}.history',0,32768,true),chr(10)) "
            "WITH ORDINALITY AS h(line,n) WHERE btrim(line)<>'' AND ltrim(line) NOT LIKE '#%' ORDER BY n DESC LIMIT 1",
        )
        match = report.split("|")
        require(len(match) == 4, "PostgreSQL promotion history lacks an explicit LSN stop marker")
        parent, fork, side, stop = match
        print(
            f"PostgreSQL stop parent_tli={parent} fork={fork} reason={side} LSN {stop}", flush=True
        )
        require(
            parent == str(timeline)
            and side == "after"
            and lsn_number(stop) == expected
            and lsn_number(fork) > expected,
            "Promoted PostgreSQL timeline did not stop after the exact verified target record",
        )
        return {
            "child_timeline": int(child, 16),
            "parent_timeline": timeline,
            "fork_lsn": fork,
            "stop_lsn": stop,
            "stop_side": side,
            "reported_replay_lsn": last or None,
            "application_row_exists": True,
        }

    def restore_proof(self, backup, lsn, timeline, standby_gib=None, completion_delay=None):
        self.scratch_node = (
            "node-1" if self.ram_token or room("node-1") >= self.scratch * GIB else "node-2"
        )
        self.scratch_capacity()
        spec = self.restore_spec(backup["backupId"], lsn, timeline)
        if self.ram_token:
            spec["storage"] = {
                "size": "3Gi",
                "storageClass": RAM,
                "pvcTemplate": {
                    "volumeName": self.ram_manifest()["metadata"]["name"],
                    "accessModes": ["ReadWriteOnce"],
                    "resources": {"requests": {"storage": "3Gi"}},
                },
            }
            spec["resources"] = {
                "requests": {"cpu": "100m", "memory": "4Gi"},
                "limits": {"cpu": "750m", "memory": "4Gi"},
            }
        restore_started = time.monotonic()
        self.create(PG, "Cluster", self.drill, self.restored, spec)
        restored = self.ready(self.drill, self.restored)
        self.verify_placement(self.drill, restored, self.scratch_node)
        proof = self.recovered_sql(restored, lsn, timeline)
        restored_bytes = pgdata_bytes(self.drill, restored)
        restore_seconds = time.monotonic() - restore_started
        print(
            f"Isolated SQL restore {restore_seconds:.1f}s. "
            f"PITR passed: {self.db}, base {backup['backupId']}, target {lsn}, timeline {timeline}"
        )

        return {
            "source": self.uid,
            "system_id": self.system,
            "bucket": self.bucket,
            "endpoint": self.endpoint,
            "run": self.run,
            "base": backup["backupId"],
            "target_lsn": lsn,
            "timeline": timeline,
            "postgres_stop": proof,
            "sealed_target_wait_seconds": completion_delay,
            "restore_seconds": restore_seconds,
            "standby_gib": standby_gib,
            "restore_bytes": restored_bytes,
            "restore_gib": max(self.scratch, scratch_size(restored_bytes)),
            "restore_node": self.scratch_node,
            "restore_storage": RAM if self.ram_token else CLASS,
            "completed_at": int(time.time()),
        }

    def teardown(self, ns, cluster):
        from kubernetes import client, config

        config.load_kube_config(config_file="/etc/kubernetes/admin.conf")
        api = client.ApiClient()
        # Foreground deletion preserves owners until the controller has removed dependents.
        for plural, group in [
            ("clusters", PG),
            ("backups", PG),
            ("objectstores", BARMAN),
            ("networkpolicies", "networking.k8s.io/v1"),
        ]:
            kind = plural + "." + group.split("/")[0]
            obj = get(kind, ns, cluster)
            if not obj:
                continue
            meta = obj["metadata"]
            require(
                all(meta.get("labels", {}).get(k) == v for k, v in self.labels.items()),
                f"Refusing cleanup of unowned {kind} {ns}/{cluster}",
            )
            body = {
                "apiVersion": "v1",
                "kind": "DeleteOptions",
                "propagationPolicy": "Foreground",
                "preconditions": {"uid": meta["uid"]},
            }
            path = f"/apis/{group}/namespaces/{ns}/{plural}/{cluster}"
            api.call_api(
                path,
                "DELETE",
                body=body,
                header_params={"Content-Type": "application/json"},
                auth_settings=["BearerToken"],
                _request_timeout=30,
            )
            wait(f"scratch {plural} teardown", lambda kind=kind: not get(kind, ns, cluster), 180)
        wait(
            "scratch claim release",
            lambda: (
                not kube("get", "pvc", "-n", ns, "-l", f"cnpg.io/cluster={cluster}", "-o", "name")
            ),
            180,
        )

    def cleanup(self):
        try:
            self.teardown(self.ns, self.replica)
        finally:
            self.teardown(self.drill, self.restored)


def stage_inputs(pilot, records):
    owner = {"soyspray.vip/cnpg-home-lane": pilot.db}
    namespace = get("namespace", pilot.drill, pilot.drill)
    if namespace:
        require(
            namespace["metadata"].get("labels", {}).get("soyspray.vip/cnpg-home-lane") == pilot.db,
            "Drill namespace is not owned by this receiver",
        )
    else:
        kube(
            "create",
            "-f",
            "-",
            "-o",
            "name",
            body=json.dumps(
                {
                    "apiVersion": "v1",
                    "kind": "Namespace",
                    "metadata": {"name": pilot.drill, "labels": owner},
                }
            ),
        )
    for kind in (
        "pods",
        "deployments",
        "statefulsets",
        "daemonsets",
        "jobs",
        "cronjobs",
        "services",
        "networkpolicies",
        "rolebindings",
    ):
        require(
            not kube("get", kind, "-n", pilot.drill, "-o", "name"),
            "Drill namespace contains a workload, policy or binding",
        )
    for ns, role, record in records:
        for name, data in [
            (
                f"cnpg-home-{role}",
                {
                    k: record[k]
                    for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_REGION")
                },
            ),
            ("cnpg-home-ca", {"ca.crt": record["ca.crt"]}),
        ]:
            encoded = {k: base64.b64encode(v.encode()).decode() for k, v in data.items()}
            existing = get("secret", ns, name)
            if existing:
                require(
                    existing["metadata"].get("labels", {}).get("soyspray.vip/cnpg-home-lane")
                    == pilot.db
                    and existing.get("immutable") is True
                    and existing.get("data") == encoded,
                    "Existing input differs; refusing to overwrite",
                )
            else:
                kube(
                    "create",
                    "-f",
                    "-",
                    "-o",
                    "name",
                    body=json.dumps(
                        {
                            "apiVersion": "v1",
                            "kind": "Secret",
                            "metadata": {"name": name, "namespace": ns, "labels": owner},
                            "type": "Opaque",
                            "immutable": True,
                            "data": encoded,
                        }
                    ),
                )


def local_region(xml):
    root = ElementTree.fromstring(xml)
    tag = root.tag.rsplit("}", 1)[-1]
    if tag == "CreateBucketConfiguration":
        if len(root) != 1 or root[0].tag.rsplit("}", 1)[-1] != "LocationConstraint":
            return False
        root = root[0]
    elif tag != "LocationConstraint":
        return False
    return not len(root) and (root.text or "").strip() in ("", "us-east-1")


def denied(response, codes=("AccessDenied",)):
    body, status = response
    if status != "403":
        return False
    try:
        return ElementTree.fromstring(body).findtext("{*}Code") in codes
    except ElementTree.ParseError:
        return False


def valid_history(compressed, timeline, first_lsn):
    require(len(compressed) <= 65536, "Oversized encoded timeline history")
    with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as archive:
        raw = archive.read(32769)
    require(0 < len(raw) <= 32768, "Oversized/empty timeline history")
    previous = 0
    fork = -1
    for text in raw.decode("utf-8").splitlines():
        if not text.strip() or text.lstrip().startswith("#"):
            continue
        fields = text.split(None, 2)
        require(
            len(fields) >= 2 and re.fullmatch("[0-9]{1,10}", fields[0]),
            "Invalid timeline ancestry row",
        )
        parent = int(fields[0])
        position = lsn_number(fields[1])
        require(
            previous < parent < timeline
            and fork <= position <= first_lsn
            and (previous or parent == 1),
            "Unordered history or fork after selected base",
        )
        previous = parent
        fork = position
    require(previous > 0, "Timeline has no verified ancestor")
    return raw


def validate_segment(compressed, system, timeline, start, size, sha):
    require(len(compressed) <= 17 * 1024**2, "Oversized native WAL object")
    with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as archive:
        raw = archive.read(size + 1)
    require(
        len(raw) == size and hashlib.sha256(raw).hexdigest() == sha,
        "Source/receiver WAL hash mismatch",
    )
    _, flags, tli, address, _, systemid, segsize, block = struct.unpack_from("<HHIQI4xQII", raw)
    require(
        flags & 2
        and not flags & 1
        and (tli, address, systemid, segsize, block) == (timeline, start, int(system), size, 8192),
        "WAL long header is not the pinned system/segment",
    )


def signed_request(signing, ca, endpoint, path, *options, payload=None, binary=False, limit=None):
    access, password, region = signing
    target = urlsplit(endpoint)
    require(
        target.scheme == "https"
        and target.hostname == "192.168.20.10"
        and target.port in (9443, 9445, 9446),
        "Unexpected archive endpoint",
    )
    maximum = 17 * 1024**2 if binary else 131072
    if limit is not None:
        require(0 < limit <= maximum, "Invalid bounded response")
        maximum = limit
    # curl 7.81 checks --max-filesize against the advertised body length even on HEAD.
    # The HEAD caller only consumes the status, so discard headers and don't limit that length.
    output = ["--output", "/dev/null"] if "--head" in options else ["--max-filesize", str(maximum)]
    args = [
        "curl",
        "--silent",
        "--max-time",
        "30",
        "--noproxy",
        "*",
        "--cacert",
        ca,
        "--connect-to",
        f"{target.hostname}:443:{target.hostname}:{target.port}",
        "--header",
        "x-amz-content-sha256: " + hashlib.sha256(payload or b"").hexdigest(),
        *output,
        "--aws-sigv4",
        f"aws:amz:{region}:s3",
        "--config",
        "-",
        "-w",
        "\n%{http_code}",
        *options,
    ]
    fd = None
    try:
        if payload is not None:
            require(len(payload) <= 17 * 1024**2, "Native segment exceeds bounded RAM transfer")
            fd = os.memfd_create("cnpg-home-wal")
            with os.fdopen(os.dup(fd), "wb") as ram:
                ram.write(payload)
            os.lseek(fd, 0, os.SEEK_SET)
            args += [
                "--request",
                "PUT",
                "--header",
                "If-None-Match: *",
                "--data-binary",
                f"@/proc/self/fd/{fd}",
            ]
        res = subprocess.run(
            [*args, f"https://{target.hostname}/{path}"],
            input=f'user = "{access}:{password}"\n'.encode(),
            capture_output=True,
            pass_fds=() if fd is None else (fd,),
            timeout=35,
        )
        require(
            res.returncode == 0,
            f"Receiver TLS/S3 request failed (curl rc={res.returncode}); inspect destination before retry",
        )
        data, status = res.stdout.rsplit(b"\n", 1)
        return data if binary else data.decode(), status.decode()
    finally:
        if fd is not None:
            os.close(fd)


def receiver_preflight(pilot, budget):
    import tempfile

    label = f"soyspray-seagate-{pilot.lane}"
    mount = f"/run/{label}/data"
    mounted = subprocess.run(
        ["findmnt", "-rnM", mount, "-o", "SOURCE"], capture_output=True, text=True
    )
    device = mounted.stdout.strip()
    require(
        device == "/dev/mapper/" + label, "Provision the dedicated encrypted CNPG receiver first"
    )
    raw = int(subprocess.check_output(["blockdev", "--getsize64", device], text=True))
    space = os.statvfs(mount)
    require(
        budget == CAP_GIB
        and (CAP_GIB - 1) * 1024**3 < raw <= CAP_GIB * 1024**3
        and space.f_bavail * space.f_frsize >= 2 * pilot.scratch * 1024**3,
        "Receiver does not have the expected 24GiB hard cap and current free-space headroom",
    )
    records = []
    identities = []
    nonce = secrets.token_hex(16)
    folder = Path("/etc") / label
    directory = folder.lstat()
    require(
        stat.S_ISDIR(directory.st_mode) and directory.st_uid == 0 and not directory.st_mode & 0o022,
        "Unsafe receiver credential directory",
    )
    for ns, role in [(pilot.ns, "writer"), (pilot.drill, "reader")]:
        with os.fdopen(os.open(folder / f"cnpg-{role}.json", os.O_RDONLY | os.O_NOFOLLOW)) as file:
            meta = os.fstat(file.fileno())
            require(
                stat.S_ISREG(meta.st_mode)
                and meta.st_uid == 0
                and not meta.st_mode & 0o077
                and meta.st_nlink == 1
                and 0 < meta.st_size < 32768,
                "Unsafe receiver credential record",
            )
            record = json.load(file)
        access, password, region = (
            record[n] for n in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_REGION")
        )
        require(
            all(re.fullmatch(r"[a-zA-Z0-9+/=_-]+", x) for x in (access, password))
            and region == "us-east-1"
            and record["ca.crt"].startswith("-----BEGIN CERTIFICATE-----"),
            "Invalid receiver credential record",
        )
        identities.append(access)
        records.append((ns, role, record))
        with tempfile.NamedTemporaryFile(dir="/run") as fh:
            fh.write(record["ca.crt"].encode())
            fh.flush()

            def request(endpoint, path, *options, signing=(access, password, region)):
                return signed_request(signing, fh.name, endpoint, path, *options)

            require(
                request(pilot.endpoint, pilot.bucket, "--head")[1] == "200", "Bucket HEAD failed"
            )
            location, code = request(pilot.endpoint, pilot.bucket + "?location=")
            require(
                code == "200" and local_region(location),
                "Bucket region lookup failed",
            )
            xml, status = request(
                pilot.endpoint,
                f"{pilot.bucket}?list-type=2&max-keys=1&prefix=archive%2F{pilot.server}%2F",
            )
            require(
                status == "200" and ElementTree.fromstring(xml).findtext("{*}KeyCount") == "0",
                "Pilot archive namespace must be fresh and listable by both identities",
            )
            other = "cnpg-immich-home" if pilot.db == "authentik" else "cnpg-authentik-home"
            require(
                denied(request(pilot.endpoint, f"{other}/archive/authz-{nonce}")),
                "Cross-bucket object read was not denied",
            )
            require(
                denied(
                    request(
                        "https://192.168.20.10:9443", f"soyspray-home-pilot/immich/authz-{nonce}"
                    ),
                    ("AccessDenied", "InvalidAccessKeyId"),
                ),
                "Cross-tenant object read was not denied on the active independent receiver",
            )
            if role == "reader":
                path = f"{pilot.bucket}/archive/{pilot.server}/authz-{nonce}"
                require(
                    denied(
                        request(
                            pilot.endpoint,
                            path,
                            "-X",
                            "PUT",
                            "--data-binary",
                            "",
                            "-H",
                            "If-None-Match: *",
                        )
                    ),
                    "Restore identity was able to write in its archive; inspect only its synthetic probe",
                )
    require(identities[0] != identities[1], "Independent restore identity required")
    require(records[0][2]["ca.crt"] == records[1][2]["ca.crt"], "Mismatched receiver CA")
    stage_inputs(pilot, records)


def write_state(path, value):
    import tempfile

    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    owner = path.parent.lstat()
    require(
        stat.S_ISDIR(owner.st_mode) and owner.st_uid == 0 and not owner.st_mode & 0o077,
        "Unsafe CNPG recovery evidence directory",
    )
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as output:
        json.dump(value, output)
        output.flush()
        os.fsync(output.fileno())
    os.replace(output.name, path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("database", choices=SOURCES)
    parser.add_argument(
        "action",
        choices=[
            "inspect",
            "prove",
            "cleanup",
            "prove-existing",
            "inspect-existing",
            "repair-first-wal",
            "inspect-first-wal",
            "inspect-ram-release",
            "repair-history",
            "inspect-history",
        ],
    )
    parser.add_argument("run")
    parser.add_argument("budget", type=int)
    parser.add_argument("base", nargs="?", default="")
    parser.add_argument("wal", nargs="?", default="")
    parser.add_argument("--ram-token")
    parser.add_argument("--continuous-archive", action="store_true")
    args = parser.parse_args()
    require(re.fullmatch(r"[a-z][a-z0-9]{0,11}", args.run), "Invalid run identifier")
    pilot = Pilot(args.database, args.run)
    pilot.ram_token = args.ram_token
    if args.continuous_archive:
        require(
            args.action in ("inspect-existing", "prove-existing")
            and args.ram_token
            and args.run != "continuous",
            "Continuous archive requires a separate RAM restore identity",
        )
        pilot.server = f"home-{pilot.db}-continuous"
    if pilot.ram_token:
        require(
            args.action in ("inspect-existing", "prove-existing", "inspect-ram-release"),
            "RAM workspace restricted to isolated archive recovery",
        )
        pilot.ram_manifest()
    if args.action == "inspect-ram-release":
        pilot.ram_released()
        return
    if args.action != "cleanup":
        before = pilot.inspect()
        if args.action in ("repair-history", "inspect-history"):
            require(
                re.fullmatch(r"[0-9A-F]{8}\.history", args.wal),
                "Explicit native history filename required",
            )
            pilot.timeline_history(
                args.base, repair=args.action == "repair-history", inspect=True, expected=args.wal
            )
            return
        if args.action in ("repair-first-wal", "inspect-first-wal"):
            require(re.fullmatch("[0-9A-F]{24}", args.wal), "Explicit first WAL filename required")
            pilot.base_coverage(
                args.base,
                repair=args.action == "repair-first-wal",
                inspect_repair=True,
                expected=args.wal,
            )
            return
        if args.action in ("prove-existing", "inspect-existing"):
            existing = pilot.existing_target(args.base)
            pilot.scratch_node = (
                "node-1" if pilot.ram_token or room("node-1") >= pilot.scratch * GIB else "node-2"
            )
        pilot.scratch_capacity()
    if args.action not in ("inspect", "inspect-existing"):
        import fcntl

        # One bounded load test across both sources. Interrupted runs need scoped cleanup.
        with open("/run/lock/soyspray-cnpg-home-pilot.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if args.action == "cleanup":
                pilot.cleanup()
                return
            require(
                not kube(
                    "get",
                    "clusters.postgresql.cnpg.io",
                    "-A",
                    "-l",
                    "soyspray.vip/cnpg-home-source",
                    "-o",
                    "name",
                ),
                "An earlier CNPG pilot still exists",
            )
            for ns, name in [(pilot.ns, pilot.replica), (pilot.drill, pilot.restored)]:
                for kind in [
                    "clusters.postgresql.cnpg.io",
                    "backups.postgresql.cnpg.io",
                    "objectstores.barmancloud.cnpg.io",
                    "networkpolicies",
                ]:
                    require(
                        not get(kind, ns, name),
                        "Scratch resource already exists; inspect/clean the earlier run",
                    )
                require(
                    not kube("get", "pvc", "-n", ns, "-l", f"cnpg.io/cluster={name}", "-o", "name"),
                    "A previous scratch claim exists",
                )
            if args.action == "prove":
                receiver_preflight(pilot, args.budget)
            try:
                if args.action == "prove-existing":
                    if pilot.ram_token:
                        pilot.ram_create()
                    else:
                        scratch_class()
                    pilot.workspace(pilot.drill, pilot.restored, False)
                    receipt = pilot.restore_proof(*existing)
                else:
                    receipt = pilot.prove(args.budget)
            finally:
                try:
                    if args.action == "prove-existing":
                        pilot.teardown(pilot.drill, pilot.restored)
                        if getattr(pilot, "ram_uid", None):
                            pilot.ram_remove_pv()
                    else:
                        pilot.cleanup()
                finally:
                    after = pilot.inspect()
                    require(
                        after[:3] == before[:3] and after[3] >= before[3],
                        "Production schedule, permanent slots or completed AWS backup regressed",
                    )
            write_state(Path("/var/lib/soyspray-cnpg-home") / f"{pilot.db}-proof.json", receipt)


if __name__ == "__main__":
    main()
