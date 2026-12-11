"""Resume one retained home standby after a planned node-2 OS maintenance window."""

import fcntl
import json
import re
import socket
import sys
import time
from pathlib import Path

from maintenance_wal import prepare
from pilot import GIB, PG, PLUGIN, get, kube, require, sql, write_state
from steady import CLUSTER, ROOT, SCHEDULE, Steady, load

PAUSED = "Operator paused continuous home archive"


def patch(resource, obj, path, old, new):
    meta = obj["metadata"]
    ops = [
        {"op": "test", "path": "/metadata/uid", "value": meta["uid"]},
        {"op": "test", "path": "/metadata/resourceVersion", "value": meta["resourceVersion"]},
        {"op": "test", "path": path, "value": old},
        {"op": "replace", "path": path, "value": new},
    ]
    kube(
        "patch",
        resource,
        meta["name"],
        "-n",
        meta["namespace"],
        "--type=json",
        "-p",
        json.dumps(ops),
    )


def identity(p, saved):
    source = get(CLUSTER, p.ns, p.src)
    home = get(CLUSTER, p.ns, p.replica)
    daily = get(SCHEDULE, p.ns, p.daily)
    pvc = get("pvc", p.ns, p.replica + "-1")
    volume = get("volumes.longhorn.io", "longhorn-system", saved["pv"])
    require(
        source["metadata"]["uid"] == p.uid == saved["sourceuid"]
        and source["status"]["systemID"] == p.system == saved["system"]
        and source["status"]["readyInstances"] == 3
        and set(source["status"]["instanceNames"]) == set(saved["originalInstances"])
        and home["metadata"]["uid"] == saved["uid"]
        and home["spec"]["replica"] == {"enabled": True, "source": "upstream"}
        and home["spec"]["affinity"]["nodeSelector"]["kubernetes.io/hostname"] == "node-2"
        and daily["metadata"]["uid"] == saved["schedule"]
        and daily["spec"]["cluster"]["name"] == p.replica
        and pvc["metadata"]["uid"] == saved["pvc"]
        and pvc["spec"]["volumeName"] == saved["pv"]
        and volume["metadata"]["uid"] == saved["volume"]
        and volume["spec"]["dataLocality"] == "strict-local",
        "Source, registered standby, schedule or retained storage changed",
    )
    return source, home, daily


def wait_for(description, check, seconds=600):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(5)
    raise RuntimeError("Timed out waiting for " + description)


def restore(p, saved, state, token, archive_catchup=False):
    source, home, daily = identity(p, saved)
    require(
        state["phase"] == "paused"
        and state["reason"] == PAUSED
        and state["cluster_uid"] == saved["uid"]
        and state["timeline"] == saved["state"]["timeline"]
        and daily["spec"]["suspend"]
        and p.capacity() > max(6, state["scratch"] + 2) * GIB,
        "Missing maintenance pause, previous timeline or receiver reserve",
    )
    p.inspect()
    primary = source["status"]["currentPrimary"]
    prefix = source["spec"]["replicationSlots"]["highAvailability"]["slotPrefix"]
    require(prefix == "_cnpg_", "Unexpected physical slot prefix")
    expected_slots = sorted(
        "physical:" + prefix + name.replace("-", "_")
        for name in saved["originalInstances"]
        if name != primary
    )
    slots = sql(
        p.ns,
        primary,
        "postgres",
        "SELECT slot_type||':'||slot_name FROM pg_replication_slots WHERE NOT temporary ORDER BY slot_name",
    ).splitlines()
    require(slots == expected_slots, "Unregistered source replication slots")
    timeline = sql(
        p.ns, primary, "postgres", "SELECT left(pg_walfile_name(pg_current_wal_flush_lsn()),8)"
    )
    require(
        int(timeline, 16) in (int(state["timeline"], 16), int(state["timeline"], 16) + 1),
        "Unexpected timeline change",
    )
    original = home["spec"]["externalClusters"]
    if archive_catchup:
        require(
            len(original) == 1 and original[0]["name"] == "upstream",
            "Unexpected external cluster configuration",
        )
        plugin = prepare(p, source, saved, token)
        home = get(CLUSTER, p.ns, p.replica)
        current = home["spec"]["externalClusters"]
        require(
            len(current) == 1 and current[0].get("plugin") in (None, plugin),
            "Unexpected recovery source",
        )
        original = [{k: v for k, v in current[0].items() if k != "plugin"}]
        augmented = [{**original[0], "plugin": plugin}]
        if current != augmented:
            patch(CLUSTER, home, "/spec/externalClusters", original, augmented)
        home = get(CLUSTER, p.ns, p.replica)
    try:
        patch(CLUSTER, home, "/metadata/annotations/cnpg.io~1hibernation", "on", "off")
        pod = p.ready(p.ns, p.replica)
        p.verify_placement(p.ns, pod, "node-2")
        boundary = sql(p.ns, primary, "postgres", "SELECT pg_current_wal_flush_lsn()")
        require(re.fullmatch(r"[0-9A-F]+/[0-9A-F]+", boundary), "Invalid WAL boundary")

        def caught_up():
            try:
                return (
                    sql(
                        p.ns,
                        pod,
                        "postgres",
                        "SELECT pg_is_in_recovery() AND current_setting('archive_mode')='always' "
                        "AND current_setting('primary_slot_name')='' AND EXISTS "
                        "(SELECT FROM pg_stat_wal_receiver WHERE status='streaming') "
                        f"AND pg_last_wal_replay_lsn()>='{boundary}'::pg_lsn",
                    )
                    == "t"
                )
            except RuntimeError as error:
                # CNPG can recreate this pod when the recovery plugin is removed.
                # Retry only the SQL transport error through the normal time limit.
                if str(error).startswith("kubectl exec failed ("):
                    return False
                raise

        wait_for(
            "streaming replay past the post-maintenance source boundary",
            caught_up,
            3600 if archive_catchup else 600,
        )
    finally:
        if archive_catchup:
            home = get(CLUSTER, p.ns, p.replica)
            patch(CLUSTER, home, "/spec/externalClusters", augmented, original)
    wait_for("streaming on the original upstream after CNPG reconciliation", caught_up, 300)
    name = p.replica + "-" + token
    spec = {
        "cluster": {"name": p.replica},
        "method": "plugin",
        "pluginConfiguration": {"name": PLUGIN},
        "target": "primary",
    }
    backup = get("backups.postgresql.cnpg.io", p.ns, name)
    if not backup:
        p.create(PG, "Backup", p.ns, name, spec)

    def completed():
        b = get("backups.postgresql.cnpg.io", p.ns, name)
        require(
            b["metadata"]["labels"].get("soyspray.vip/cnpg-home-continuous") == p.db
            and b["spec"]["cluster"]["name"] == p.replica,
            "Foreign maintenance backup",
        )
        s = b.get("status", {})
        require(s.get("phase") != "failed", "Native backup failed")
        return s if s.get("phase") == "completed" else None

    base = wait_for("native home backup", completed)
    require(
        re.fullmatch(r"\d{8}T\d{6}", base["backupId"]) and base["beginWal"].startswith(timeline),
        "Wrong base or timeline",
    )
    sql(p.ns, primary, "postgres", "SELECT pg_switch_wal()")
    started = int(time.time())
    write_state(
        ROOT / f"{p.db}-{token}-base.json",
        {"base": base["backupId"], "timeline": timeline, "started": started},
    )

    def independent_restore():
        proof = load(ROOT / f"{p.db}-proof.json")
        return (
            proof
            if (
                proof["base"] == base["backupId"]
                and proof["run"] == token
                and proof["source"] == p.uid
                and proof["system_id"] == p.system
                and proof["completed_at"] >= started
                and proof["restore_node"] == "node-1"
                and proof["restore_bytes"] > 0
                and proof["postgres_stop"]["application_row_exists"]
                and int(proof["timeline"]) == int(timeline, 16)
            )
            else None
        )

    proof = wait_for("isolated node-1 recovery of this exact new base", independent_restore, 2400)
    _, _, daily = identity(p, saved)
    require(caught_up(), "Standby lost its streaming connection during verification")
    archived = sql(p.ns, pod, "postgres", "SELECT last_archived_wal FROM pg_stat_archiver")
    require(
        archived.startswith(timeline) and archived >= base["endWal"],
        "Standby did not archive new-timeline WAL",
    )
    state["maintenance_recovery"] = {
        "old_timeline": state["timeline"],
        "old_slots": state["slots"],
        "base": proof["base"],
        "timeline": timeline,
        "completed_at": proof["completed_at"],
    }
    state.update(
        slots=slots,
        timeline=timeline,
        phase="running",
        pending=[],
        observed_rpo_since=None,
        proof=proof,
    )
    state.pop("reason", None)
    patch(SCHEDULE, daily, "/spec/suspend", True, False)
    write_state(p.path, state)
    # The next native minute sample records the unsampled interval.


def main():
    db, token, path, mode = sys.argv[1:]
    require(mode in ("stream", "archive-catchup"), "Unknown recovery mode")
    require(
        socket.gethostname().split(".")[0] == "node-0"
        and db in ("authentik", "immich")
        and re.fullmatch(r"[a-z][a-z0-9]{0,11}", token),
        "Unexpected receiver or run",
    )
    saved = load(Path(path))[db]
    p = Steady(db)
    with (ROOT / f"{db}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = load(p.path)
        if state.get("phase") == "running" and state.get("proof", {}).get("run") == token:
            p.monitor()
            return
        identity(p, saved)
        try:
            restore(p, saved, state.copy(), token, mode == "archive-catchup")
        except Exception:
            p.stop(state, PAUSED, alert=False)
            raise


if __name__ == "__main__":
    main()
