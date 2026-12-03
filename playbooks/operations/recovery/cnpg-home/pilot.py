"""Run on node-0. Create only disposable CNPG pilot resources."""

import argparse
import base64
import hashlib
import json
import math
import os
import re
import secrets
import stat
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree

PLUGIN = "barman-cloud.cloudnative-pg.io"
PG = "postgresql.cnpg.io/v1"
BARMAN = "barmancloud.cnpg.io/v1"
LANES = {
    "authentik": ("authentik", 9445, "authentik-postgresql-daily", "0 30 3 * * *"),
    "immich": ("immich-cnpg", 9446, "immich-db-daily-a", "0 47 4 * * *"),
}
CAP_GIB = 24
CLASS = "cnpg-home-scratch-local-v1"
GIB = 1024**3
KUBE = ["kubectl", "--kubeconfig=/etc/kubernetes/admin.conf", "--request-timeout=20s"]
SOURCES = {
    "authentik": (
        "authentik",
        "authentik-postgresql",
        "7671630058247364631",
        5,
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
            and spec["postgresql"]["parameters"]["archive_timeout"] == "5min",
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
        print(
            f"{self.db}: production healthy, AWS WAL timeout 5min, retention {self.days}d, "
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
        standby_gib = self.scratch
        clone_bytes = pgdata_bytes(self.ns, pod)
        self.scratch = scratch_size(clone_bytes)
        self.teardown(self.ns, self.replica)
        return self.restore_proof(backup, lsn, timeline, standby_gib, completion_delay)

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
        reader, trust = [get("secret", self.drill, n) for n in ("cnpg-home-reader", "cnpg-home-ca")]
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
                print(
                    f"Verified existing local catalog: {self.server} base {base_id}, system {self.system}, "
                    f"timeline {timeline}, completed post-base record {target}",
                    flush=True,
                )
                return {"backupId": base_id}, target, timeline
        raise RuntimeError(
            "No verified complete post-base record in the bounded local archive range"
        )

    def restore_proof(self, backup, lsn, timeline, standby_gib=None, completion_delay=None):
        self.scratch_node = "node-1" if room("node-1") >= self.scratch * GIB else "node-2"
        self.scratch_capacity()
        spec = self.restore_spec(backup["backupId"], lsn, timeline)
        restore_started = time.monotonic()
        self.create(PG, "Cluster", self.drill, self.restored, spec)
        restored = self.ready(self.drill, self.restored)
        self.verify_placement(self.drill, restored, self.scratch_node)
        proof = sql(
            self.drill,
            restored,
            self.db,
            f"SELECT NOT pg_is_in_recovery() AND pg_last_wal_replay_lsn() >= '{lsn}' "
            f"AND EXISTS (SELECT FROM {self.table} LIMIT 1)",
        )
        require(
            proof == "t", "Isolated recovery did not verify the WAL target and application data"
        )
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
            "sealed_target_wait_seconds": completion_delay,
            "restore_seconds": restore_seconds,
            "standby_gib": standby_gib,
            "restore_bytes": restored_bytes,
            "restore_gib": max(self.scratch, scratch_size(restored_bytes)),
            "restore_node": self.scratch_node,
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


def signed_request(signing, ca, endpoint, path, *options):
    access, password, region = signing
    # curl 7.81 needs canonical port 443 for SigV4, then routes to the
    # real receiver. SDKs still use the advertised endpoint unmodified.
    target = urlsplit(endpoint)
    require(
        target.scheme == "https"
        and target.hostname == "192.168.20.10"
        and target.port in (9443, 9445, 9446),
        "Unexpected receiver endpoint",
    )
    res = subprocess.run(
        [
            "curl",
            "--silent",
            "--max-time",
            "10",
            "--noproxy",
            "*",
            "--cacert",
            ca,
            "--connect-to",
            f"{target.hostname}:443:{target.hostname}:{target.port}",
            "--header",
            "x-amz-content-sha256: " + hashlib.sha256(b"").hexdigest(),
            "--max-filesize",
            "131072",
            "--aws-sigv4",
            f"aws:amz:{region}:s3",
            "--config",
            "-",
            "-w",
            "\n%{http_code}",
            *options,
            f"https://{target.hostname}/{path}",
        ],
        input=f'user = "{access}:{password}"\n',
        capture_output=True,
        text=True,
    )
    require(res.returncode == 0, "Receiver TLS/S3 request failed")
    return res.stdout.rsplit("\n", 1)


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
        "action", choices=["inspect", "prove", "cleanup", "prove-existing", "inspect-existing"]
    )
    parser.add_argument("run")
    parser.add_argument("budget", type=int)
    parser.add_argument("base", nargs="?", default="")
    args = parser.parse_args()
    require(re.fullmatch(r"[a-z][a-z0-9]{0,11}", args.run), "Invalid run identifier")
    pilot = Pilot(args.database, args.run)
    if args.action != "cleanup":
        before = pilot.inspect()
        if args.action in ("prove-existing", "inspect-existing"):
            existing = pilot.existing_target(args.base)
            pilot.scratch_node = "node-1" if room("node-1") >= pilot.scratch * GIB else "node-2"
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
                    scratch_class()
                    pilot.workspace(pilot.drill, pilot.restored, False)
                    receipt = pilot.restore_proof(*existing)
                else:
                    receipt = pilot.prove(args.budget)
            finally:
                try:
                    if args.action == "prove-existing":
                        pilot.teardown(pilot.drill, pilot.restored)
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
