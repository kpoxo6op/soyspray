"""Node-local continuous CNPG archive, explicitly enabled one proven source at a time."""

import argparse
import fcntl
import json
import os
import re
import stat
import subprocess
import time
from pathlib import Path

from pilot import (
    CAP_GIB,
    PG,
    PLUGIN,
    SOURCES,
    Pilot,
    get,
    kube,
    receiver_preflight,
    require,
    sql,
    write_state,
)

ROOT = Path("/var/lib/soyspray-cnpg-home")
CLASS = "cnpg-home-scratch-local-v1"
GIB = 1024**3
CLUSTER = "clusters.postgresql.cnpg.io"
SCHEDULE = "scheduledbackups.postgresql.cnpg.io"


def load(path):
    metadata = path.lstat()
    require(
        stat.S_ISREG(metadata.st_mode) and metadata.st_uid == 0 and not metadata.st_mode & 0o077,
        "Unsafe recovery evidence",
    )
    return json.loads(path.read_text())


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


class Steady(Pilot):
    def __init__(self, db):
        super().__init__(db, "continuous")
        self.labels = {"soyspray.vip/cnpg-home-continuous": db}
        self.path = ROOT / f"{db}-continuous.json"
        self.daily = self.replica + "-daily"

    def create(self, api, kind, ns, name, spec):
        return application(
            {
                "apiVersion": api,
                "kind": kind,
                "metadata": {"name": name, "namespace": ns, "labels": self.labels},
                "spec": spec,
            }
        )

    def cluster_spec(self):
        spec = super().cluster_spec()
        spec["storage"]["storageClass"] = CLASS
        spec["affinity"] = {"nodeSelector": {"kubernetes.io/hostname": "node-2"}}
        spec["resources"] = {
            "requests": {"cpu": "100m", "memory": "256Mi"},
            "limits": {"cpu": "1", "memory": "1Gi"},
        }
        return spec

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

    def capacity(self):
        mount = f"/run/soyspray-seagate-{self.lane}/data"
        actual = subprocess.run(
            ["findmnt", "-rnM", mount, "-o", "SOURCE"], capture_output=True, text=True
        )
        require(
            actual.stdout.strip() == "/dev/mapper/soyspray-seagate-" + self.lane,
            "Receiver mount unavailable",
        )
        statfs = os.statvfs(mount)
        require(
            23 * GIB
            < int(subprocess.check_output(["blockdev", "--getsize64", actual.stdout.strip()]))
            <= 24 * GIB,
            "Receiver hard bound changed",
        )
        return statfs.f_bavail * statfs.f_frsize

    def prepare(self):
        if self.path.exists() and load(self.path).get("phase") == "running":
            self.monitor()
            return
        evidence = load(ROOT / f"{self.db}-proof.json")
        require(
            evidence["source"] == self.uid
            and evidence["system_id"] == self.system
            and evidence["bucket"] == self.bucket
            and evidence["endpoint"] == self.endpoint
            and evidence["base"]
            and evidence["target_lsn"]
            and 0 <= time.time() - evidence["completed_at"] < 86400,
            "Fresh successful source-specific isolated PITR receipt required",
        )
        if self.path.exists():
            state = load(self.path)
            require(
                state.get("phase") == "starting" and state["proof"] == evidence,
                "Existing continuous archive needs inspection; activation never resumes a paused source",
            )
        else:
            require(
                not get(CLUSTER, self.ns, self.replica) and not get(SCHEDULE, self.ns, self.daily),
                "Existing unregistered standby or schedule",
            )
            require(
                room("node-2") >= self.scratch * GIB and room("node-1") >= self.scratch * GIB,
                "Insufficient schedulable space for a node-2 standby and independent node-1 restore",
            )
            sync = sql(self.ns, self.primary, "postgres", "SHOW synchronous_standby_names")
            require(
                "*" not in sync and self.replica not in sync,
                "Standby could change synchronous commit",
            )
            require(
                sql(
                    self.ns,
                    self.primary,
                    "postgres",
                    "SELECT current_setting('max_wal_senders')::int - count(*) >= 3 "
                    "FROM pg_stat_replication",
                )
                == "t",
                "Insufficient production WAL sender headroom",
            )
            policies = json.loads(kube("get", "networkpolicies", "-n", self.ns, "-o", "json"))[
                "items"
            ]
            require(
                all(
                    p["spec"]["podSelector"].get("matchLabels", {}).get("cnpg.io/cluster")
                    not in (None, self.replica)
                    for p in policies
                ),
                "Review policies selecting the continuous standby",
            )
            receiver_preflight(self, CAP_GIB)
            state = {
                "phase": "starting",
                "proof": evidence,
                "started": int(time.time()),
                "scratch": self.scratch,
                "slots": self.production_evidence()[2],
                "pending": [],
            }
            write_state(self.path, state)
        require(
            subprocess.run(
                ["systemctl", "is-active", "--quiet", f"soyspray-cnpg-home@{self.db}.timer"]
            ).returncode
            == 0,
            "Local guard timer must be active before bootstrapping",
        )
        require(self.capacity() >= 2 * state["scratch"] * GIB, "Insufficient receiver free space")
        self.scratch = state["scratch"]
        scratch_class()
        self.workspace(self.ns, self.replica, True)
        obj = self.create(PG, "Cluster", self.ns, self.replica, self.replica_spec())
        state["cluster_uid"] = obj["metadata"]["uid"]
        state["phase"] = "running"
        write_state(self.path, state)

    def stop(self, state, reason, alert=True):
        # Fail closed even if admission/API is transiently unavailable. The timer retries.
        state["phase"] = "paused"
        state["reason"] = reason
        write_state(self.path, state)
        for kind, name in [(CLUSTER, self.replica), (SCHEDULE, self.daily)]:
            o = get(kind, self.ns, name)
            if not o:
                continue
            m = o["metadata"]
            require(
                contains(m.get("labels", {}), self.labels), "Refusing to pause an unowned resource"
            )
            if kind == CLUSTER:
                require(
                    m["uid"] == state.get("cluster_uid") and o["spec"]["replica"]["enabled"],
                    "Unexpected standby identity",
                )
                anns = m.get("annotations", {})
                if anns.get("cnpg.io/hibernation") == "on":
                    continue
                change = {
                    "op": "add",
                    "path": "/metadata/annotations",
                    "value": {**anns, "cnpg.io/hibernation": "on"},
                }
            else:
                require(o["spec"]["cluster"]["name"] == self.replica, "Unexpected backup schedule")
                if o["spec"].get("suspend"):
                    continue
                change = {"op": "add", "path": "/spec/suspend", "value": True}
            patch = [
                {"op": "test", "path": "/metadata/resourceVersion", "value": m["resourceVersion"]},
                change,
            ]
            kube("patch", kind, name, "-n", self.ns, "--type=json", "-p", json.dumps(patch))
        if alert:
            raise RuntimeError(reason)
        print(reason)

    def monitor(self):
        if not self.path.exists():
            return
        state = load(self.path)
        if state["phase"] == "paused":
            self.stop(state, state["reason"])
        if state["phase"] == "starting":
            started = get(CLUSTER, self.ns, self.replica)
            if not started:
                require(
                    time.time() - state["started"] < 600,
                    "Interrupted activation; inspect and retry",
                )
                return
            require(
                contains(started["metadata"].get("labels", {}), self.labels)
                and started["spec"].get("replica", {}).get("enabled")
                and contains(started["spec"].get("plugins"), self.replica_spec_plugins()),
                "Unexpected interrupted standby",
            )
            state.update(phase="running", cluster_uid=started["metadata"]["uid"])
            write_state(self.path, state)
        try:
            free = self.capacity()
        except (ValueError, RuntimeError, subprocess.SubprocessError) as err:
            self.stop(state, str(err))
        now = int(time.time())
        # Keep room for at least one full scratch-sized base plus WAL, and at least 25% of the lane.
        floor = max(6 * GIB, (state["scratch"] + 2) * GIB)
        if free <= floor:
            self.stop(state, "Home archive reached its free-space reserve")
        local = get(CLUSTER, self.ns, self.replica)
        require(
            local
            and local["metadata"]["uid"] == state["cluster_uid"]
            and local["spec"]["replica"]["enabled"]
            and contains(local["spec"]["plugins"], self.replica_spec_plugins()),
            "Standby identity or archive changed",
        )
        store = get("objectstores.barmancloud.cnpg.io", self.ns, self.replica)
        location = store.get("spec", {}).get("configuration", {})
        if (
            location.get("endpointURL") != self.endpoint
            or location.get("destinationPath") != f"s3://{self.bucket}/archive/"
            or location.get("endpointCA") != {"name": "cnpg-home-ca", "key": "ca.crt"}
            or location.get("s3Credentials", {}).get("accessKeyId", {}).get("name")
            != "cnpg-home-writer"
            or store.get("spec", {}).get("retentionPolicy")
        ):
            self.stop(state, "Continuous archive endpoint, identity or retention changed")
        status = local.get("status", {})
        if status.get("readyInstances") != 1:
            if now - state.get("last_ready", state["started"]) > 1200:
                self.stop(state, "Standby unhealthy for 20 minutes")
            return
        pod = status["currentPrimary"]
        require(
            status["systemID"] == self.system
            and get("pod", self.ns, pod)["spec"]["nodeName"] == "node-2",
            "Standby system or node mismatch",
        )
        if state.get("placement_verified") != pod:
            self.verify_placement(self.ns, pod, "node-2")
            state["placement_verified"] = pod
        scratch_free = int(
            kube(
                "exec",
                "-n",
                self.ns,
                pod,
                "-c",
                "postgres",
                "--",
                "sh",
                "-ec",
                'df -B1 --output=avail "$PGDATA" | tail -1',
            )
        )
        if scratch_free < max(GIB // 2, state["scratch"] * GIB // 5):
            self.stop(state, "Standby PGDATA reached its free-space reserve")
        source = get(CLUSTER, self.ns, self.src)
        require(
            source["metadata"]["uid"] == self.uid and source["status"]["systemID"] == self.system,
            "Production identity changed",
        )
        self.primary = source["status"]["currentPrimary"]
        slots = sql(
            self.ns,
            self.primary,
            "postgres",
            "SELECT slot_type || ':' || slot_name FROM pg_replication_slots "
            "WHERE NOT temporary ORDER BY slot_name",
        ).splitlines()
        if slots != state["slots"]:
            self.stop(state, "Production replication slot set changed")
        pg = sql(
            self.ns,
            pod,
            "postgres",
            "SELECT pg_is_in_recovery(), current_setting('archive_mode'), "
            "current_setting('primary_slot_name'), coalesce(last_archived_wal,''), "
            "EXISTS (SELECT FROM pg_stat_wal_receiver WHERE status='streaming') FROM pg_stat_archiver",
        ).split("|")
        if pg[:3] != ["t", "always", ""] or pg[4] != "t":
            self.stop(state, "Standby streaming or archiving contract changed")
        frontier = sql(
            self.ns, self.primary, "postgres", "SELECT pg_walfile_name(pg_current_wal_flush_lsn())"
        )
        require(re.fullmatch("[0-9A-F]{24}", frontier), "Unexpected source WAL name")
        archived = pg[3]
        if state.get("timeline", frontier[:8]) != frontier[:8] or (
            re.fullmatch("[0-9A-F]{24}", archived) and archived[:8] != frontier[:8]
        ):
            self.stop(state, "Timeline changed; validate a fresh isolated restore")
        state["timeline"] = frontier[:8]
        pending = state["pending"]
        if not pending or pending[-1][0] != frontier:
            pending.append([frontier, now])
        if re.fullmatch("[0-9A-F]{24}", archived):
            pending = [sample for sample in pending if sample[0] > archived]
        lag = now - pending[0][1] if pending else 0
        if lag >= 300:
            state["last_rpo_breach"] = now
        state["maximum_observed_lag"] = max(state.get("maximum_observed_lag", 0), lag)
        state.update(
            last_ready=now,
            free_bytes=free,
            archive_file=archived,
            pending=pending[-512:],
            unarchived_observed_seconds=lag,
        )
        write_state(self.path, state)
        if re.fullmatch("[0-9A-F]{24}", archived):
            # Native controller performs daily backups. First creation requests an immediate base.
            self.create(
                PG,
                "ScheduledBackup",
                self.ns,
                self.daily,
                {
                    "cluster": {"name": self.replica},
                    "method": "plugin",
                    "pluginConfiguration": {"name": PLUGIN},
                    "immediate": True,
                    "backupOwnerReference": "self",
                    "schedule": "0 17 9 * * *" if self.db == "authentik" else "0 47 9 * * *",
                    "target": "primary",
                },
            )
        catalog = store.get("status", {})
        window = catalog.get("serverRecoveryWindow", {}).get(self.server, {})
        state["catalog"] = window
        write_state(self.path, state)
        require(lag < 300, f"{self.db}: observed source WAL remained unarchived {lag}s")
        last = window.get("lastSuccessfulBackupTime")
        if not last:
            require(
                now - state["started"] < 3600, "First completed home base missing after one hour"
            )
        else:
            from datetime import datetime

            require(
                now - datetime.fromisoformat(last.replace("Z", "+00:00")).timestamp() < 90000,
                "Latest home base is more than 25 hours old",
            )
        print(
            f"{self.db} free_bytes={free} observed_unarchived_s={lag} catalog={json.dumps(window)}"
        )

    def drill_archive(self):
        from datetime import datetime, timezone

        state = load(self.path)
        require(state["phase"] == "running", "Continuous archive is paused")
        self.inspect()
        self.scratch = max(self.scratch, state["scratch"])
        require(
            room("node-1") >= self.scratch * GIB, "Independent node-1 restore space unavailable"
        )
        namespace = get("namespace", self.drill, self.drill)
        require(
            namespace["metadata"]["labels"].get("soyspray.vip/cnpg-home-lane") == self.db,
            "Drill namespace owner mismatch",
        )
        self.restored = "pitr-ongoing"
        # Weekly jobs can recover from an interrupted earlier run; teardown
        # checks exact names, labels and Kubernetes UIDs before every deletion.
        self.teardown(self.drill, self.restored)
        for resource in ("pods", "services", "networkpolicies"):
            require(
                not kube("get", resource, "-n", self.drill, "-o", "name"),
                "Clean drill namespace required",
            )
        obj = get(CLUSTER, self.ns, self.replica)
        require(obj["metadata"]["uid"] == state["cluster_uid"], "Local archive source changed")
        backups = json.loads(
            kube(
                "get",
                "backups.postgresql.cnpg.io",
                "-n",
                self.ns,
                "-l",
                f"cnpg.io/scheduled-backup={self.daily}",
                "-o",
                "json",
            )
        )["items"]
        completed = sorted(
            (
                b["status"]
                for b in backups
                if b.get("status", {}).get("phase") == "completed"
                and b["status"].get("pluginMetadata", {}).get("clusterUID") == state["cluster_uid"]
            ),
            key=lambda b: b["stoppedAt"],
        )
        require(
            len(completed) >= 2, "Two completed home bases are required for an historical drill"
        )
        now = datetime.now(timezone.utc).timestamp()
        boundary = now - self.days * 86400
        # Test a real WAL location at or before the target age as soon as two
        # pre-boundary bases exist. During ramp-up test the oldest available pair.
        eligible = [
            idx
            for idx, item in enumerate(completed[1:], 1)
            if datetime.fromisoformat(item["startedAt"].replace("Z", "+00:00")).timestamp()
            <= boundary
        ]
        index = eligible[-1] if eligible else 1
        base, later = completed[index - 1], completed[index]
        target = later["beginLSN"]
        require(
            re.fullmatch("[0-9A-F]+/[0-9A-F]+", target)
            and base["endWal"][:8] == later["beginWal"][:8],
            "Review historical timeline transition",
        )
        history = (
            now - datetime.fromisoformat(later["startedAt"].replace("Z", "+00:00")).timestamp()
        ) / 86400
        self.restored = "pitr-ongoing"
        require(
            not get(CLUSTER, self.drill, self.restored),
            "A previous drill still owns scratch resources",
        )
        start = time.monotonic()
        try:
            self.workspace(self.drill, self.restored, False)
            spec = self.restore_spec(base["backupId"], target, int(later["beginWal"][:8], 16))
            spec["affinity"]["nodeSelector"]["kubernetes.io/hostname"] = "node-1"
            self.create(PG, "Cluster", self.drill, self.restored, spec)
            pod = self.ready(self.drill, self.restored)
            self.verify_placement(self.drill, pod, "node-1")
            require(
                sql(
                    self.drill,
                    pod,
                    self.db,
                    f"SELECT NOT pg_is_in_recovery() AND pg_last_wal_replay_lsn() "
                    f">= '{target}' AND EXISTS (SELECT FROM {self.table} LIMIT 1)",
                )
                == "t",
                "Historical post-base application and WAL verification failed",
            )
            result = {
                "system_id": self.system,
                "base": base["backupId"],
                "target_lsn": target,
                "target_date": later["startedAt"],
                "tested_days": round(history, 3),
                "seconds": round(time.monotonic() - start, 1),
                "sample_time": int(now),
            }
        finally:
            self.teardown(self.drill, self.restored)
        write_state(ROOT / f"{self.db}-historical.json", result)
        print(json.dumps(result))

    def replica_spec_plugins(self):
        return [
            {
                "name": PLUGIN,
                "isWALArchiver": True,
                "parameters": {"barmanObjectName": self.replica, "serverName": self.server},
            }
        ]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", choices=SOURCES)
    parser.add_argument("action", choices=["inspect", "activate", "monitor", "pause", "drill"])
    args = parser.parse_args()
    p = Steady(args.source)
    if args.action == "inspect":
        p.inspect()
        print(
            f"node2 standby headroom {room('node-2')} bytes; node1 isolated restore headroom {room('node-1')} bytes"
        )
        return
    ROOT.mkdir(mode=0o700, exist_ok=True)
    if args.action == "drill":
        # Share the isolated restore budget while allowing the WAL watchdog to continue.
        with (ROOT / "historical-drill.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            p.drill_archive()
        return
    with (ROOT / f"{p.db}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.action == "monitor":
            p.monitor()
        elif args.action == "activate":
            p.inspect()
            p.prepare()
        else:
            p.stop(load(p.path), "Operator paused continuous home archive", alert=False)


if __name__ == "__main__":
    main()
