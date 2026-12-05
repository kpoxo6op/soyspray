"""Seal and verify post-base WAL for the explicitly selected maintenance proof."""

import re
import socket
import sys

from node_maintenance import PAUSED, identity, wait_for
from pilot import lsn_number, require, sealed_target, signed_request, sql, wal_bounds
from steady import ROOT, Steady, get, load


def main(db, token, base):
    require(
        socket.gethostname().split(".")[0] == "node-0"
        and db in ("authentik", "immich")
        and re.fullmatch(r"[a-z][a-z0-9]{0,11}", token)
        and re.fullmatch(r"\d{8}T\d{6}", base),
        "Invalid maintenance proof identity",
    )
    p = Steady(db)
    state = load(p.path)
    selected = load(ROOT / f"{db}-{token}-base.json")
    saved = load(ROOT / f"node-2-{token}-before.json")[db]
    source, home, daily = identity(p, saved)
    primary = source["status"]["currentPrimary"]
    pod = home["status"]["currentPrimary"]
    backup = get("backups.postgresql.cnpg.io", p.ns, p.replica + "-" + token)
    report = backup["status"]
    timeline = selected["timeline"]
    require(
        state["phase"] == "paused"
        and state["reason"] == PAUSED
        and daily["spec"]["suspend"]
        and selected["base"] == report["backupId"] == base
        and report["phase"] == "completed"
        and backup["spec"]["cluster"]["name"] == p.replica
        and backup["metadata"]["labels"].get("soyspray.vip/cnpg-home-continuous") == db
        and re.fullmatch(r"[0-9A-F]{8}", timeline)
        and report["endWal"].startswith(timeline)
        and home["status"]["systemID"] == p.system
        and not home["spec"]["externalClusters"][0].get("plugin"),
        "Expected the original streaming sibling and its maintenance base",
    )
    p.inspect()
    require(
        sql(
            p.ns,
            pod,
            "postgres",
            "SELECT pg_is_in_recovery() AND EXISTS "
            "(SELECT FROM pg_stat_wal_receiver WHERE status='streaming')",
        )
        == "t",
        "Backup replica is not streaming",
    )
    size = 16 * 1024**2
    current = sql(p.ns, primary, "postgres", "SELECT pg_walfile_name(pg_current_wal_insert_lsn())")
    require(
        current.startswith(timeline)
        and lsn_number(report["endLSN"]) <= wal_bounds(current, size)[1],
        "Source has moved to a different timeline or precedes the backup",
    )
    reader, ca = p.archive_signing("reader")

    def covered():
        archived = sql(p.ns, pod, "postgres", "SELECT last_archived_wal FROM pg_stat_archiver")
        if not re.fullmatch(timeline + "[0-9A-F]{16}", archived) or archived < report["endWal"]:
            return False
        target = sealed_target(p.ns, pod, report["endLSN"], archived, int(timeline, 16), size)
        if not target:
            return False
        end_wal = report["endWal"]
        path = f"{p.bucket}/archive/{p.server}/wals/{end_wal[:16]}/{end_wal}.gz"
        return signed_request(reader, ca, p.endpoint, path, "--head")[1] == "200"

    if not covered():
        # A switch on an idle primary returns without writing a record.
        sql(
            p.ns,
            primary,
            "postgres",
            f"SELECT pg_create_restore_point('soyspray_{db}_{token}_{base}')",
        )
        sql(p.ns, primary, "postgres", "SELECT pg_switch_wal()")
        wait_for("a sealed post-base record on the local archive", covered, 300)
    print(f"Verified the local archive and a post-base record for {db} backup {base}")


if __name__ == "__main__":
    main(*sys.argv[1:])
