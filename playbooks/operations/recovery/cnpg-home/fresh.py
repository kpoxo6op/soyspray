"""One explicit post-repair Authentik base and a proof from a subsequent local WAL record."""

import argparse
import json
import os
import re
import secrets
import socket
import time
from contextlib import ExitStack
from datetime import datetime, timezone

import offline
import pilot as p
import steady

EVIDENCE = "authentik-fresh-20261204"
TS = 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'
PERIOD = re.compile(r"20\d\d-[01]\d-[0-3]\dT[0-2]\d:[0-5]\d:[0-5]\d(?:\.\d{1,6})?Z")
LSN = re.compile(r"[0-9A-F]{1,8}/[0-9A-F]{1,8}")


def utc(value):
    p.require(PERIOD.fullmatch(value), "Invalid UTC boundary")
    return datetime.fromisoformat(value.removesuffix("Z") + "+00:00")


def record(stage):
    path = offline.ROOT / (EVIDENCE + "-" + stage + ".json")
    return offline.registry(path.name) if os.path.lexists(path) else None


def save(stage, value):
    offline.publish(offline.ROOT / (EVIDENCE + "-" + stage + ".json"), value)


def sql(x, ns, pod, statement):
    return p.sql(
        ns,
        pod,
        x.db,
        "BEGIN READ ONLY; SET LOCAL statement_timeout='5s'; SET LOCAL lock_timeout='1s'; "
        + statement
        + "; COMMIT",
    )


class Fresh(offline.Offline):
    def __init__(self, token):
        super().__init__(token)
        self.run = "f" + token[:11]
        self.restored = "pitr-" + self.run
        self.labels = {
            "soyspray.vip/cnpg-home-source": self.db,
            "soyspray.vip/cnpg-home-run": self.run,
            "soyspray.vip/fresh-pitr": token,
        }
        self.marker = None

    def recovered_sql(self, pod, target, timeline):
        result = super().recovered_sql(pod, target, timeline)
        p.require(
            has_marker(self, self.drill, pod, self.marker),
            "Committed post-base marker absent in recovered DB",
        )
        return dict(result, post_base_marker=True)


def inspect(x, after, timeline):
    p.require(
        utc(after) <= datetime.now(timezone.utc) and 0 < timeline <= 0xFFFFFFFF,
        "Invalid repair boundary",
    )
    before = x.inspect()
    p.require(
        x.spec["imageName"] == offline.PG_IMAGE + ":17.5"
        and not x.spec["postgresql"].get("shared_preload_libraries"),
        "Original database image or required extensions changed",
    )
    x.spec = {**x.spec, "imageName": offline.PG_IMAGE + ":17.5@sha256:" + offline.DIGEST}
    sc = p.get("storageclass", "default", p.RAM)
    p.require(
        sc.get("provisioner") == "kubernetes.io/no-provisioner"
        and sc.get("reclaimPolicy") == "Retain"
        and sc.get("volumeBindingMode") == "WaitForFirstConsumer"
        and sc["metadata"]["labels"].get("soyspray.vip/cnpg-home-scratch") == "true"
        and not p.get("pv", "default", x.ram_manifest()["metadata"]["name"]),
        "Existing bounded scratch class and available private PV required",
    )
    x.scratch = 3
    x.ram_capacity()
    offline.empty(x)
    p.require(
        not p.kube(
            "get",
            "clusters.postgresql.cnpg.io",
            "-A",
            "-l",
            "soyspray.vip/cnpg-home-source",
            "-o",
            "name",
        ),
        "Earlier isolated CNPG pilot exists",
    )
    s = offline.registry("authentik-continuous.json")
    h = steady.Steady(x.db)
    cluster = p.get(steady.CLUSTER, x.ns, h.replica)
    spec, st = cluster["spec"], cluster["status"]
    registered = s["proof"]
    p.require(
        s["phase"] == "running"
        and 0 <= time.time() - s["last_ready"] <= 180
        and s["unarchived_observed_seconds"] < 300
        and registered["source"] == x.uid
        and registered["system_id"] == x.system
        and registered["timeline"] == timeline
        and s["slots"] == before[2]
        and registered["endpoint"] == x.endpoint
        and registered["bucket"] == x.bucket
        and s["timeline"] == f"{timeline:08X}"
        and cluster["metadata"]["uid"] == s["cluster_uid"]
        and not cluster["metadata"].get("deletionTimestamp")
        and spec["replica"]["enabled"]
        and p.contains(spec["plugins"], h.replica_spec_plugins())
        and st.get("readyInstances") == 1
        and st["systemID"] == x.system,
        "Continuous archive identity or timeline changed",
    )
    store = p.get("objectstore.barmancloud.cnpg.io", x.ns, h.replica)
    c = store["spec"]["configuration"]
    p.require(
        c["destinationPath"] == "s3://" + x.bucket + "/archive/"
        and c["endpointURL"] == x.endpoint
        and c["endpointCA"] == {"name": "cnpg-home-ca", "key": "ca.crt"}
        and c["s3Credentials"]["accessKeyId"]["name"] == "cnpg-home-writer"
        and not store["spec"].get("retentionPolicy"),
        "Unexpected home archive location or retention",
    )
    schedule = p.get("scheduledbackup.postgresql.cnpg.io", x.ns, h.daily)
    p.require(
        not schedule["metadata"].get("deletionTimestamp")
        and not schedule["spec"].get("suspend")
        and schedule["spec"]["backupOwnerReference"] == "self"
        and schedule["spec"]["schedule"] == "0 17 9 * * *"
        and schedule["spec"]["target"] == "primary"
        and schedule["spec"]["cluster"]["name"] == h.replica
        and schedule["spec"]["method"] == "plugin"
        and schedule["spec"]["pluginConfiguration"] == {"name": p.PLUGIN},
        "Home schedule unavailable",
    )
    p.require(
        h.capacity() > max(6, s["scratch"] + 2) * p.GIB,
        "Local archive below its ordinary free-space reserve",
    )
    source, flush = sql(
        x,
        x.ns,
        x.primary,
        "SELECT left(pg_walfile_name(pg_current_wal_flush_lsn()),8), pg_current_wal_flush_lsn() WHERE NOT pg_is_in_recovery()",
    ).split("|")
    replica = st["currentPrimary"]
    recv, replay, archived = sql(
        x,
        x.ns,
        replica,
        "SELECT received_tli,pg_last_wal_replay_lsn(),last_archived_wal "
        "FROM pg_stat_wal_receiver,pg_stat_archiver WHERE status='streaming' AND pg_is_in_recovery() "
        "AND coalesce(slot_name,'')='' AND current_setting('archive_mode')='always'",
    ).split("|")
    p.require(
        source == f"{timeline:08X}"
        and recv == str(timeline)
        and p.lsn_number(flush) - p.lsn_number(replay) <= 1024**2
        and re.fullmatch(f"{timeline:08X}[0-9A-F]{{16}}", archived)
        and p.wal_bounds(archived, 16 * 1024**2)[1]
        >= p.lsn_number(flush) // (16 * 1024**2) * (16 * 1024**2)
        and p.get("pod", x.ns, replica)["spec"]["nodeName"] == "node-2",
        "Wrong active source/standby timeline",
    )
    return {
        "source_uid": x.uid,
        "system": x.system,
        "timeline": timeline,
        "after": after,
        "home_uid": s["cluster_uid"],
        "schedule_uid": schedule["metadata"]["uid"],
        "store_uid": store["metadata"]["uid"],
    }, before


def daily_eligible(obj, x, identity):
    m, s = obj["metadata"], obj.get("status", {})
    return (
        not m.get("deletionTimestamp")
        and s.get("phase") == "completed"
        and m.get("labels", {}).get("cnpg.io/scheduled-backup") == x.server + "-daily"
        and any(
            r.get("kind") == "ScheduledBackup"
            and r.get("uid") == identity["schedule_uid"]
            and r.get("name") == x.server + "-daily"
            for r in m.get("ownerReferences", [])
        )
        and obj["spec"].get("cluster", {}).get("name") == x.server
        and obj["spec"].get("method") == "plugin"
        and obj["spec"].get("pluginConfiguration") == {"name": p.PLUGIN}
        and s.get("pluginMetadata", {}).get("clusterUID") == identity["home_uid"]
        and s["pluginMetadata"].get("timeline") == str(identity["timeline"])
        and utc(s["startedAt"]) >= utc(identity["after"])
    )


def registered_backup(x, intent):
    obj = p.get("backup.postgresql.cnpg.io", x.ns, intent["name"])
    p.require(
        obj and daily_eligible(obj, x, intent) and obj["metadata"]["uid"] == intent["daily_uid"],
        "Scheduled Backup identity changed",
    )
    return obj


def request_base(x, identity):
    intent = record("intent")
    if intent is None:
        rows = json.loads(
            p.kube(
                "get",
                "backups.postgresql.cnpg.io",
                "-n",
                x.ns,
                "-l",
                "cnpg.io/scheduled-backup=" + x.server + "-daily",
                "-o",
                "json",
            )
        )["items"]
        eligible = [b for b in rows if daily_eligible(b, x, identity)]
        p.require(eligible, "No completed scheduled home base newer than the repair yet")
        m = max(eligible, key=lambda b: utc(b["status"]["startedAt"]))["metadata"]
        intent = dict(identity, nonce=secrets.token_hex(16), name=m["name"], daily_uid=m["uid"])
        save("intent", intent)
    p.require(
        all(intent[k] == v for k, v in identity.items()),
        "Existing capture belongs to another repair",
    )
    registered_backup(x, intent)
    return intent


def completed(x, intent):
    obj = registered_backup(x, intent)
    s = obj.get("status", {})
    bid = s["backupId"]
    p.require(
        re.fullmatch(r"[0-9]{8}T[0-9]{6}", bid)
        and s["pluginMetadata"]["clusterUID"] == intent["home_uid"]
        and s["pluginMetadata"]["name"] == p.PLUGIN
        and s["pluginMetadata"]["timeline"] == str(intent["timeline"])
        and utc(s["stoppedAt"]) >= utc(intent["after"])
        and utc(s["startedAt"]) >= utc(intent["after"])
        and utc(s["startedAt"]) <= utc(s["stoppedAt"])
        and s["beginWal"][:8] == s["endWal"][:8] == f"{intent['timeline']:08X}",
        "Base is stale or from another home archive",
    )
    return {
        "id": bid,
        "uid": intent["daily_uid"],
        "begin": s["beginWal"],
        "end": s["endWal"],
        "end_lsn": s["endLSN"],
        "stopped": s["stoppedAt"],
    }


def stamp(x):
    row = sql(
        x,
        x.ns,
        x.primary,
        f"SELECT to_char(clock_timestamp() AT TIME ZONE 'UTC','{TS}'),pg_snapshot_xmax(pg_current_snapshot())::text",
    )
    ts, xmax = row.split("|")
    utc(ts)
    p.require(xmax.isdecimal() and 0 < int(xmax) < 2**63, "Invalid source transaction fence")
    return {"time": ts, "xmax": int(xmax)}


def marker_sql(nonce):
    p.require(re.fullmatch("[0-9a-f]{32}", nonce), "Invalid private nonce")
    return f"encode(sha256(convert_to('{nonce}:'||id::text,'UTF8')),'hex')"


def capture_marker(x, base, gate, nonce):
    boundary, full_xid = gate["time"], gate["xmax"]
    p.require(type(full_xid) is int and 0 < full_xid < 2**63, "Invalid persisted XID fence")
    p.require(utc(boundary) > utc(base["stopped"]), "Marker boundary must follow base completion")
    # Query just the id and timestamp of an already committed ordinary Authentik task log.
    # The UUID and task contents never cross the database connection.
    row = sql(
        x,
        x.ns,
        x.primary,
        f"""SELECT to_char("timestamp" AT TIME ZONE 'UTC','{TS}'),{marker_sql(nonce)},
            pg_current_wal_insert_lsn()::text FROM public.authentik_tasks_tasklog
            WHERE "timestamp" > '{boundary}'::timestamptz AND "timestamp" <= statement_timestamp()
            AND (pg_snapshot_xmax(pg_current_snapshot())::text::bigint >> 32) = {full_xid >> 32}
            AND xmin::text::bigint >= {full_xid & 0xFFFFFFFF}
            AND xmin::text::bigint < (pg_snapshot_xmax(pg_current_snapshot())::text::bigint & 4294967295)
            ORDER BY "timestamp",id LIMIT 1""",
    )
    if not row:
        return None
    ts, h, lsn = row.split("|")
    p.require(
        utc(ts) > utc(boundary)
        and re.fullmatch("[0-9a-f]{64}", h)
        and LSN.fullmatch(lsn)
        and p.lsn_number(lsn) > p.lsn_number(base["end_lsn"]),
        "Invalid post-base marker coordinate",
    )
    return {"timestamp": ts, "nonce": nonce, "fingerprint": h, "lsn": lsn, "base": base["id"]}


def has_marker(x, ns, pod, marker):
    ts, h = marker["timestamp"], marker["fingerprint"]
    utc(ts)
    p.require(re.fullmatch("[0-9a-f]{64}", h), "Invalid stored marker")
    return (
        sql(
            x,
            ns,
            pod,
            f"""SELECT EXISTS(SELECT 1 FROM public.authentik_tasks_tasklog
        WHERE "timestamp"='{ts}'::timestamptz AND {marker_sql(marker["nonce"])}='{h}')""",
        )
        == "t"
    )


def choose_target(x, base, marker, tli):
    v, root, timeline, size = x.archive_catalog(base["id"])
    p.require(
        timeline == tli
        and v["begin_wal"] == base["begin"]
        and v["end_wal"] == base["end"]
        and v["end_xlog"] == base["end_lsn"]
        and size == 16 * 1024**2,
        "Local catalog/Backup disagreement",
    )
    signing, ca = x.archive_signing("reader")
    low = p.lsn_number(marker["lsn"])
    first, _ = p.wal_bounds(base["begin"], size)
    p.require(first <= low < first + 64 * size, "Post-base marker outside the bounded WAL span")
    for start in range(
        low // size * size, min(first + 64 * size, low // size * size + 3 * size), size
    ):
        wal = f"{timeline:08X}{start >> 32:08X}{(start & 0xFFFFFFFF) // size:08X}"
        _, code = p.signed_request(
            signing, ca, x.endpoint, root + f"wals/{wal[:16]}/{wal}.gz", "--head"
        )
        p.require(code in ("200", "404"), "Local WAL reader denied")
        if code == "404":
            return None
        target = p.sealed_target(x.ns, x.primary, marker["lsn"], wal, timeline, size)
        if target:
            p.require(low < p.lsn_number(target), "Stop precedes committed marker")
            x.base_coverage(base["id"], through_lsn=target)
            p.require(
                p.existing_scratch(
                    v, p.pgdata_bytes(x.ns, x.primary, exclude_wal=True), target, size, 4
                )
                == 3,
                "Registered base and WAL no longer fit bounded RAM",
            )
            return target
    return None


def capture(x, identity):
    intent = request_base(x, identity)
    base = completed(x, intent)
    gate = record("boundary")
    if gate is None:
        gate = {**stamp(x), "base": base["id"]}
        p.require(utc(gate["time"]) > utc(base["stopped"]), "Post-base clock has not advanced")
        save("boundary", gate)
    p.require(gate["base"] == base["id"], "Baseline changed")
    marker = record("marker")
    if marker is None:
        marker = p.wait(
            "natural Authentik task commit after local base",
            lambda: capture_marker(x, base, gate, intent["nonce"]),
            600,
        )
        save("marker", marker)
    p.require(
        marker["base"] == base["id"] and has_marker(x, x.ns, x.primary, marker),
        "Post-base marker unavailable on source",
    )
    target = p.wait(
        "local sealed WAL after the committed marker",
        lambda: choose_target(x, base, marker, identity["timeline"]),
        900,
    )
    result = {
        "base": base,
        "target": target,
        "timeline": identity["timeline"],
        "name": intent["name"],
    }
    previous = record("point")
    if previous is None:
        save("point", result)
    else:
        p.require(previous == result, "Provenance of the captured point changed")
    return result, marker


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["inspect", "capture", "restore", "released", "commit"])
    parser.add_argument("after")
    parser.add_argument("timeline", type=int)
    parser.add_argument("token")
    args = parser.parse_args()
    p.require(
        os.geteuid() == 0 and socket.gethostname().split(".")[0] == "node-0", "Wrong operator host"
    )
    p.require(utc(args.after) >= utc("2026-12-04T08:03:31Z"), "Boundary predates this repair")
    x = Fresh(args.token)
    if args.action == "released":
        x.ram_released()
        offline.empty(x)
        return
    if args.action == "inspect":
        final = record("proof")
        if final is not None:
            p.require(
                final["repair_boundary"] == args.after
                and final["timeline"] == args.timeline
                and final["source"] == x.uid
                and final["scratch_released"] is True
                and final["postgres_stop"]["post_base_marker"] is True,
                "A completed proof exists for a different repair boundary",
            )
            print("Existing complete fresh PITR receipt verified")
            return
        inspect(x, args.after, args.timeline)
        print(
            "Verified current source, streaming home standby, receiver capacity and bounded scratch"
        )
        return
    with ExitStack() as stack:
        offline.locks(stack)
        if args.action == "commit":
            x.ram_released()
            offline.empty(x)
            value = record("verified-" + args.token)
            p.require(
                value
                and value["postgres_stop"]["post_base_marker"] is True
                and value["timeline"] == args.timeline
                and value["repair_boundary"] == args.after
                and value["source"] == x.uid
                and value["token"] == args.token
                and value["kind"] == "scheduled",
                "Wrong verified run",
            )
            receipt = {**value, "scratch_released": True}
            final = record("proof")
            if final is None:
                save("proof", receipt)
            else:
                p.require(final == receipt, "A prior immutable proof already exists")
            print("Fresh Authentik PITR, post-base committed marker and scratch release verified")
            return
        identity, before = inspect(x, args.after, args.timeline)
        if args.action == "capture":
            point, _ = capture(x, identity)
            print(f"Fresh scheduled local base {point['base']['id']} and post-commit WAL ready")
            return
        intent = record("intent")
        point = record("point")
        marker = record("marker")
        p.require(
            intent
            and point
            and marker
            and all(intent[k] == v for k, v in identity.items())
            and marker["base"] == point["base"]["id"]
            and point["timeline"] == args.timeline
            and completed(x, intent) == point["base"]
            and point["name"] == intent["name"]
            and marker["nonce"] == intent["nonce"]
            and has_marker(x, x.ns, x.primary, marker),
            "Missing or changed post-repair capture",
        )
        p.require(
            choose_target(x, point["base"], marker, args.timeline) == point["target"],
            "WAL evidence changed",
        )
        x.marker = marker
        try:
            x.ram_create()
            x.workspace(x.drill, x.restored, False)
            result = x.restore_proof(
                {"backupId": point["base"]["id"]}, point["target"], args.timeline
            )
        finally:
            x.cleanup_owned()
        current, after = inspect(x, args.after, args.timeline)
        p.require(
            current == identity and before[:3] == after[:3] and after[3] >= before[3],
            "Original production schedule or slots changed",
        )
        result.update(
            token=args.token,
            kind="scheduled",
            backup_name=intent["name"],
            backup_uid=intent["daily_uid"],
            archive_server=x.server,
            home_uid=intent["home_uid"],
            repair_boundary=args.after,
            begin_wal=point["base"]["begin"],
            end_wal=point["base"]["end"],
        )
        save("verified-" + args.token, result)
        print("Verified exact post-base WAL and marker in the isolated database")


if __name__ == "__main__":
    import resource

    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    main()
