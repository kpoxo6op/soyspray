"""Node-local continuous CNPG archive, explicitly enabled one proven source at a time."""

import argparse
import fcntl
import json
import math
import os
import re
import stat
import subprocess
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
from xml.etree import ElementTree

from pilot import (
    CAP_GIB,
    CLASS,
    GIB,
    PG,
    PLUGIN,
    SOURCES,
    Pilot,
    application,
    contains,
    get,
    kube,
    lsn_number,
    metadata_tail,
    pgdata_bytes,
    receiver_preflight,
    require,
    room,
    scratch_class,
    scratch_size,
    signed_request,
    sql,
    wal_bounds,
    wal_records,
    write_state,
)

ROOT = Path("/var/lib/soyspray-cnpg-home")
CLUSTER = "clusters.postgresql.cnpg.io"
SCHEDULE = "scheduledbackups.postgresql.cnpg.io"


def load(path):
    metadata = path.lstat()
    require(
        stat.S_ISREG(metadata.st_mode) and metadata.st_uid == 0 and not metadata.st_mode & 0o077,
        "Unsafe recovery evidence",
    )
    return json.loads(path.read_text())


def record_rpo_sample(state, now, lag, verified_base):
    # A recovered receiver may already be caught up. Its current frontier cannot
    # retrospectively certify intervals in which the observer made no samples.
    previous = state.get("last_ready")
    gap = max(0, now - previous) if previous is not None else 0
    if gap >= 300:
        state["last_unobserved_interval"] = [previous, now]
        state["maximum_observation_gap"] = max(gap, state.get("maximum_observation_gap", 0))
    if lag >= 300 or gap >= 300 or not verified_base:
        state.pop("rpo_observed_since", None)
    if lag < 300 and verified_base:
        state.setdefault("rpo_observed_since", now)
    return gap


def closed_wal_sample(state, archived, accepted, size, previous_commit):
    # A commit in the preceding segment was inserted before changes in this one
    # could reach a client. Its timestamp bounds the age at the time PostgreSQL
    # confirmed successful publication to the Seagate archive.
    last = state.get("closed_wal")
    if last and archived == last["file"]:
        return last["verified"]
    if not last and state.get("rpo_observed_since"):
        state["superseded_sampled_series_start"] = state["rpo_observed_since"]
    receipt = {"file": archived, "accepted": accepted, "verified": False}
    if (
        last
        and accepted > last["accepted"]
        and archived[:8] == last["file"][:8]
        and (wal_bounds(last["file"], size)[1] == wal_bounds(archived, size)[0])
    ):
        try:
            previous = previous_commit(last["file"])
            if previous is not None:
                bound = accepted - previous
                receipt.update(upper_seconds=round(bound, 6), verified=0 <= bound < 300)
        except (RuntimeError, ValueError, subprocess.SubprocessError):
            pass  # Missing WAL or an unreadable timestamp cannot qualify a period.
    if not receipt["verified"]:
        state["last_unqualified_closed_wal"] = receipt.copy()
    state["closed_wal"] = receipt
    return receipt["verified"]


def preceding_commit(ns, pod, file):
    # Decode one sealed file on the home standby once per archive advance.
    # Transaction details stay in the pod. Only the last commit time leaves it.
    script = r"""set -eo pipefail
export TZ=UTC LC_ALL=C
"$(pg_config --bindir)/pg_waldump" --path="$PGDATA/pg_wal" --rmgr=Transaction "$1" "$1" |
sed -nE 's/^.*desc: COMMIT ([0-9-]+ [0-9:.]+) UTC.*$/\1/p' | tail -n 1"""
    result = kube("exec", "-n", ns, pod, "-c", "postgres", "--", "bash", "-c", script, "wal", file)
    return datetime.fromisoformat(result.strip() + "+00:00").timestamp() if result.strip() else None


def capacity_runway(state, now, free, floor, days, first_point):
    # Whole-lane allocation includes all home WAL, bases, metadata and filesystem overhead.
    # Preserve at most one retention window of completed intervals, without forecasting
    # until there are seven consecutive fully observed 24-hour intervals.
    usage = state.setdefault("capacity_usage", {"days": []})
    usage.update(headroom_bytes=max(0, free - floor), floor_bytes=floor)
    since = usage.get("interval_start")
    last = usage.get("last_sample")
    if since is None or last is None or not 0 <= now - last < 300:
        usage.update(
            interval_start=now,
            start_free=free,
            minimum_free=free,
            consecutive_since=now,
            forecast_days=None,
            warn=False,
        )
    usage["last_sample"] = now
    usage["minimum_free"] = min(usage["minimum_free"], free)
    elapsed = now - usage["interval_start"]
    if elapsed >= 86400:
        consumed = usage["start_free"] - usage["minimum_free"]
        usage["days"].append(
            {
                "start": usage["interval_start"],
                "end": now,
                "start_free": usage["start_free"],
                "end_free": free,
                "peak_growth": consumed,
                "bytes_per_day": math.ceil(consumed * 86400 / elapsed),
            }
        )
        usage["days"] = usage["days"][-max(7, days) :]
        usage.update(interval_start=now, start_free=free, minimum_free=free)
    recent = [row for row in usage["days"] if row["start"] >= usage["consecutive_since"]][-7:]
    usage["complete_recent_days"] = len(recent)
    usage["forecast_days"] = None
    usage["warn"] = False
    usage.pop("days_to_first_edge", None)
    if len(recent) == 7:
        rate = max(row["bytes_per_day"] for row in recent)
        usage["worst_measured_bytes_per_day"] = rate
        if rate and first_point:
            first = datetime.fromisoformat(first_point.replace("Z", "+00:00")).timestamp()
            remaining = max(0, days - (now - first) / 86400)
            runway = usage["headroom_bytes"] / rate
            usage.update(
                forecast_days=round(runway, 2),
                days_to_first_edge=round(remaining, 2),
                warn=runway < max(7, remaining),
            )
    else:
        usage.pop("worst_measured_bytes_per_day", None)
        usage.pop("days_to_first_edge", None)
    return usage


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
                room("node-2") >= self.scratch * GIB
                and room("node-1")
                >= max(
                    evidence.get("restore_gib", self.scratch),
                    scratch_size(pgdata_bytes(self.ns, self.primary, exclude_wal=True)),
                )
                * GIB,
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
            unavailable = now - state.get("last_ready", state["started"])
            if unavailable > 1200:
                self.stop(state, "Standby unhealthy for 20 minutes")
            require(
                not state.get("last_ready") or unavailable < 300,
                "Standby unavailable for five minutes; recent recovery point unverified",
            )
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
            "EXISTS (SELECT FROM pg_stat_wal_receiver WHERE status='streaming'), "
            "coalesce(extract(epoch from last_archived_time), 0) FROM pg_stat_archiver",
        ).split("|")
        if pg[:3] != ["t", "always", ""] or pg[4] != "t":
            self.stop(state, "Standby streaming or archiving contract changed")
        flush, frontier, segsize, timeout_seconds = sql(
            self.ns,
            self.primary,
            "postgres",
            "SELECT lsn, pg_walfile_name(lsn), "
            "pg_size_bytes(current_setting('wal_segment_size')), "
            "(SELECT setting FROM pg_settings WHERE name='archive_timeout') "
            "FROM pg_current_wal_flush_lsn() lsn",
        ).split("|")
        require(re.fullmatch("[0-9A-F]{24}", frontier), "Unexpected source WAL name")
        archived = pg[3]
        if state.get("timeline", frontier[:8]) != frontier[:8] or (
            re.fullmatch("[0-9A-F]{24}", archived) and archived[:8] != frontier[:8]
        ):
            self.stop(state, "Timeline changed; validate a fresh isolated restore")
        state["timeline"] = frontier[:8]
        pending = state["pending"]
        evidence = "unverified-tail"
        if re.fullmatch("[0-9A-F]{24}", archived):
            pending = [sample for sample in pending if sample[0] > archived]
            if frontier <= archived:
                evidence = "archived"
            else:
                _, boundary = wal_bounds(archived, int(segsize))
                flushed = lsn_number(flush)
                fingerprint = [archived, flush, state["timeline"]]
                if state.get("idle_tail") == fingerprint:
                    evidence = "verified-metadata-only"
                elif 0 < flushed - boundary <= 65536:
                    # A bounded, complete decode distinguishes a harmless idle
                    # checkpoint from unarchived application/system changes.
                    # Unavailable WAL or an unrecognized layout remains unverified.
                    try:
                        rows = wal_records(
                            self.ns, self.primary, int(frontier[:8], 16), boundary, flushed
                        )
                    except (RuntimeError, ValueError, subprocess.SubprocessError):
                        rows = []
                    if metadata_tail(rows, boundary, flushed):
                        state["idle_tail"] = fingerprint
                        evidence = "verified-metadata-only"
        if evidence == "unverified-tail":
            if not pending or pending[-1][0] != frontier:
                pending.append([frontier, now])
        elif evidence == "verified-metadata-only":
            pending = [sample for sample in pending if sample[0] != frontier]
        state["tail_classification"] = evidence
        state["source_flush_lsn"] = flush
        lag = now - pending[0][1] if pending else 0
        if lag >= 300:
            state["last_rpo_breach"] = now
        state["maximum_observed_lag"] = max(state.get("maximum_observed_lag", 0), lag)
        closed_ok = True
        if self.db == "authentik":
            closed_ok = (
                timeout_seconds == "270"
                and bool(re.fullmatch("[0-9A-F]{24}", archived))
                and closed_wal_sample(
                    state,
                    archived,
                    float(pg[5]),
                    int(segsize),
                    lambda file: preceding_commit(self.ns, pod, file),
                )
            )
        previous = state.get("last_ready")
        gap = record_rpo_sample(
            state, now, lag, closed_ok and bool(state.get("covered_bases_with_history"))
        )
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
        state.pop("catalog", None)
        write_state(self.path, state)
        # The plugin reports DONE when the first segment can still be missing.
        # Publish a catalog only after checking the native first/last WAL range.
        covered = self.check_base_wal(state, window)
        if covered and lag < 300 and closed_ok:
            state.setdefault("rpo_observed_since", now)
        state["catalog"] = window
        usage = capacity_runway(
            state, now, free, floor, self.days, window.get("firstRecoverabilityPoint")
        )
        write_state(self.path, state)
        require(
            gap < 300,
            f"{self.db}: no completed recovery-point sample from {previous} to {now} ({gap}s)",
        )
        require(lag < 300, f"{self.db}: observed source WAL remained unarchived {lag}s")
        require(closed_ok, f"{self.db}: closed WAL publication interval is unqualified")
        last = window.get("lastSuccessfulBackupTime")
        if not last:
            require(
                now - state["started"] < 3600, "First completed home base missing after one hour"
            )
        else:
            require(
                now - datetime.fromisoformat(last.replace("Z", "+00:00")).timestamp() < 90000,
                "Latest home base is more than 25 hours old",
            )
        require(
            not usage["warn"],
            f"{self.db}: observed lane growth projects {usage['forecast_days']} days to capacity floor; inspect available headroom",
        )
        print(
            f"{self.db} free_bytes={free} observed_unarchived_s={lag} tail={evidence} catalog={json.dumps(window)}"
        )

    def completed_bases(self, state):
        backups = json.loads(
            kube("get", "backups.postgresql.cnpg.io", "-n", self.ns, "-o", "json")
        )["items"]
        return sorted(
            (
                b["status"]
                for b in backups
                if (
                    b["metadata"].get("labels", {}).get("cnpg.io/scheduled-backup") == self.daily
                    or b["metadata"].get("labels", {}).get("soyspray.vip/cnpg-home-continuous")
                    == self.db
                )
                and b.get("status", {}).get("phase") == "completed"
                and b.get("spec", {}).get("cluster", {}).get("name") == self.replica
                and b["status"].get("pluginMetadata", {}).get("clusterUID") == state["cluster_uid"]
            ),
            key=lambda b: b["stoppedAt"],
        )

    def base_object_bytes(self, base_id):
        read, ca = self.archive_signing("reader")
        prefix = f"archive/{self.server}/base/{base_id}/"
        xml, code = signed_request(
            read,
            ca,
            self.endpoint,
            self.bucket + "?list-type=2&max-keys=100&prefix=" + quote(prefix, safe=""),
        )
        require(code == "200", "Local base-size inventory unavailable")
        root = ElementTree.fromstring(xml)
        require(
            root.tag.rsplit("}", 1)[-1] == "ListBucketResult"
            and root.findtext("{*}IsTruncated") == "false",
            "Incomplete bounded local base-size response",
        )
        rows = root.findall("{*}Contents")
        require(
            0 < len(rows) <= 100
            and all((r.findtext("{*}Key") or "").startswith(prefix) for r in rows)
            and any(r.findtext("{*}Key") == prefix + "backup.info" for r in rows),
            "Wrong native base-size inventory",
        )
        return {"bytes": sum(int(r.findtext("{*}Size")) for r in rows), "objects": len(rows)}

    def check_base_wal(self, state, window):
        completed = self.completed_bases(state)
        require(
            completed or not window.get("lastSuccessfulBackupTime"),
            "Local catalog advertises a base without an owned completed Backup",
        )
        covered = state.setdefault("covered_bases_with_history", {})
        for index, base in enumerate(completed):
            base_id = base["backupId"]
            require(re.fullmatch(r"\d{8}T\d{6}", base_id), "Malformed home base ID")
            if base_id in covered:
                continue
            inaugural = index == 0 and not covered
            first, last = self.base_coverage(base_id, repair=inaugural)
            require(
                (first, last) == (base["beginWal"], base["endWal"]),
                "Home manifest/Backup WAL range mismatch",
            )
            covered[base_id] = [first, last]
            write_state(self.path, state)
        if completed:
            sizes = state.setdefault("base_object_sizes", {})
            newest = completed[-1]["backupId"]
            if newest not in sizes:
                try:
                    sizes[newest] = self.base_object_bytes(newest)
                except (
                    RuntimeError,
                    ValueError,
                    TypeError,
                    ElementTree.ParseError,
                    subprocess.SubprocessError,
                ):
                    sizes[newest] = {"status": "unavailable"}
                    print(
                        f"{self.db}: optional bounded size inventory unavailable for {newest}",
                        flush=True,
                    )
                state["base_object_sizes"] = {
                    key: sizes[key] for key in sorted(sizes)[-self.days - 1 :]
                }
        return covered

    def drill_archive(self):
        from datetime import datetime, timezone

        state = load(self.path)
        require(state["phase"] == "running", "Continuous archive is paused")
        self.inspect()
        self.scratch = max(
            state["proof"].get("restore_gib", state["scratch"]),
            scratch_size(pgdata_bytes(self.ns, self.primary, exclude_wal=True)),
        )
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
        completed = self.completed_bases(state)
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
        self.base_coverage(base["backupId"], historical=True)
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
            proof = self.recovered_sql(pod, target, int(later["beginWal"][:8], 16))
            result = {
                "postgres_stop": proof,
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
