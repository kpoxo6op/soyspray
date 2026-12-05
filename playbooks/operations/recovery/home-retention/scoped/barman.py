"""Use official Barman against only the registered local archive and its proven recovery window."""

import argparse
import fcntl
import gzip
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import authority as auth
import handoff as ch

sys.path.append("/opt/soyspray-cnpg-home")


ROOT = Path("/var/lib/soyspray-cnpg-home")


def parse_time(t):
    value = datetime.fromisoformat(t.replace("Z", "+00:00"))
    return int((value if value.tzinfo else value.replace(tzinfo=timezone.utc)).timestamp())


def eligible(ids, now, days, evidence, history):
    proof = evidence["proof"]
    if not (
        history
        and history["system_id"] == proof["system_id"]
        and history["tested_days"] >= days
        and 0 <= now - history["sample_time"] < 8 * 86400
        and evidence.get("rpo_observed_since", now) > 0
        and now - evidence.get("rpo_observed_since", now) >= days * 86400
        and evidence.get("capacity_usage", {}).get("complete_recent_days", 0) >= 7
    ):
        return None
    before = [
        i
        for i in ids
        if datetime.strptime(i, "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc).timestamp()
        < now - (days + 9) * 86400
    ]
    # Retain the edge anchor and its predecessor, plus nine days for the following weekly drill.
    if len(before) < 3:
        return None
    return next(
        (bid for bid in before[:-2] if bid not in (history["base"], proof["base"])),
        None,
    )


class Catalog:
    def __init__(self, lane, mode):
        from pilot import BARMAN_IMAGE, SOURCES

        self.image = BARMAN_IMAGE
        self.sources = SOURCES
        self.lane = auth.Lane(lane)
        self.db = "authentik" if lane == "authentik" else "immich"
        self.days = 30 if self.db == "authentik" else 60
        self.server = "home-" + self.db + "-continuous"
        self.mode = mode
        auth.need(
            self.lane.prefix == "archive/" + self.server + "/",
            "Source server identity differs",
        )
        self.tmp = tempfile.TemporaryDirectory(dir="/dev/shm", prefix="soyspray-barman-maint-")
        p = Path(self.tmp.name)
        role = (
            self.lane.creds
            if self.lane.drop.exists()
            else self.lane.native.identity(self.lane.shared, self.lane.shared.seed(), "reader")
        )
        (p / "credentials").write_text(
            "[default]\naws_access_key_id="
            + role["AWS_ACCESS_KEY_ID"]
            + "\naws_secret_access_key="
            + role["AWS_SECRET_ACCESS_KEY"]
            + "\n"
        )
        (p / "ca.pem").write_text(role["ca.crt"])

    def cli(self, tool, args):
        cp = subprocess.run(
            [
                "/usr/local/bin/nerdctl",
                "--namespace",
                "k8s.io",
                "run",
                "--rm",
                "--pull=never",
                "--net=host",
                "--read-only",
                "--user=0:0",
                "--log-driver=none",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--memory=384m",
                "--memory-swap=384m",
                "--pids-limit=64",
                "--ulimit",
                "core=0:0",
                "--tmpfs",
                "/tmp:rw,nosuid,nodev,noexec,size=64m",
                "--volume",
                self.tmp.name + ":/inputs:ro",
                "--env",
                "AWS_EC2_METADATA_DISABLED=true",
                "--env",
                "AWS_SHARED_CREDENTIALS_FILE=/inputs/credentials",
                "--env",
                "AWS_DEFAULT_REGION=us-east-1",
                "--env",
                "AWS_CA_BUNDLE=/inputs/ca.pem",
                "--entrypoint",
                tool,
                self.image,
                "--endpoint-url",
                f"https://192.168.20.10:{self.lane.port}",
                *args,
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=120,
        )
        auth.need(
            cp.returncode == 0 and len(cp.stdout) + len(cp.stderr) < 8 * 1024**2,
            "Local Barman " + tool + " failed",
        )
        return cp.stdout.decode()

    def ancestor_forks(self, current):
        from pilot import get, lsn_number, sql, valid_history
        from steady import Steady

        probe = Steady(self.db)
        source = get("clusters.postgresql.cnpg.io", probe.ns, probe.src)
        auth.need(
            source["metadata"]["uid"] == probe.uid and source["status"]["systemID"] == probe.system,
            "Production system identity changed",
        )
        pod = source["status"]["currentPrimary"]
        name, flush = sql(
            probe.ns,
            pod,
            "postgres",
            "SELECT pg_walfile_name(pg_current_wal_flush_lsn()), pg_current_wal_flush_lsn() "
            "WHERE NOT pg_is_in_recovery()",
        ).split("|")
        auth.need(
            re.fullmatch(r"[0-9A-F]{24}", name) and name[:8] == f"{current:08X}",
            "Recorded and source timelines differ",
        )
        raw = sql(probe.ns, pod, "postgres", f"SELECT pg_read_file('pg_wal/{current:08X}.history')")
        valid_history(gzip.compress(raw.encode()), current, lsn_number(flush))
        return {
            int(parts[0]): lsn_number(parts[1])
            for line in raw.splitlines()
            if line.strip() and not line.lstrip().startswith("#") and (parts := line.split())
        }

    def catalog(self, require_wal=True):
        output = json.loads(
            self.cli(
                "barman-cloud-backup-list",
                [
                    "--format",
                    "json",
                    "s3://" + self.lane.bucket + "/archive",
                    self.server,
                ],
            )
        )
        rows = output["backups_list"]
        auth.need(len(rows) < 180, "Unexpected local base count")
        ids = []
        state = json.loads((ROOT / (self.db + "-continuous.json")).read_text())
        current = int(state["timeline"], 16)
        self.catalog_timelines = {int(b["timeline"]) for b in rows}
        forks = self.ancestor_forks(current) if self.catalog_timelines - {current} else {}
        from pilot import lsn_number

        for b in rows:
            bid = b["backup_id"]
            timeline = int(b["timeline"])
            auth.need(
                re.fullmatch(r"\d{8}T\d{6}", bid)
                and b["status"] == "DONE"
                and b["server_name"] == "cloud"
                and str(b["systemid"]) == str(self.sources[self.db][2])
                and (
                    timeline == current
                    or (
                        timeline in forks
                        and b.get("end_xlog")
                        and lsn_number(b["end_xlog"]) <= forks[timeline]
                    )
                )
                and all(
                    re.fullmatch(f"{timeline:08X}" + r"[0-9A-F]{16}", b[k] or "")
                    for k in ("begin_wal", "end_wal")
                )
                and (
                    not require_wal
                    or [b["begin_wal"], b["end_wal"]]
                    == state["covered_bases_with_history"].get(bid)
                )
                and not b.get("parent_backup_id")
                and not b.get("children_backup_ids")
                and not b.get("snapshots_info"),
                "Unsupported or incomplete Barman base",
            )
            ids.append(bid)
        auth.need(len(ids) == len(set(ids)), "Duplicate Barman base")
        return sorted(ids)

    def run(self):
        now = int(time.time())
        state = json.loads((ROOT / (self.db + "-continuous.json")).read_text())
        orig = state["proof"]
        auth.need(
            orig["bucket"] == self.lane.bucket
            and orig["endpoint"] == f"https://192.168.20.10:{self.lane.port}"
            and orig["source"] == self.sources[self.db][5]
            and orig["system_id"] == self.sources[self.db][2],
            "Outside registered PITR proof",
        )
        fresh = state["phase"] == "running" and 0 <= now - state["last_ready"] < 180
        self.lane.storage(max(6, state["scratch"] + 2) * 1024**3)
        ids = self.catalog(require_wal=fresh)
        if not fresh:
            return {
                "source": self.db,
                "bases": len(ids),
                "validated_wal_ranges": len(set(ids) & set(state["covered_bases_with_history"])),
                "status": "source-unavailable",
            }
        auth.need(
            ids and set(ids) <= set(state["covered_bases_with_history"]),
            "Require per-base first and last WAL checks",
        )
        args = [
            "--minimum-redundancy",
            "2",
            "--batch-size",
            "4",
            "s3://" + self.lane.bucket + "/archive",
            self.server,
        ]
        if not self.lane.drop.exists():
            return {"source": self.db, "bases": len(ids), "status": "reader-only"}
        hpath = ROOT / (self.db + "-historical.json")
        history = json.loads(hpath.read_text()) if hpath.exists() else None
        journal = ROOT / (self.db + "-retention-pending.json")
        pending = json.loads(ch.private(journal)) if journal.exists() else {}
        candidate = eligible(ids, now, self.days, state, history)
        if len(self.catalog_timelines) > 1:
            # New authority to delete across promotions is outside this recovery.
            # Keep the established single-timeline restriction for actual retirement.
            auth.need(
                not pending and not candidate,
                "A retention operation is due across timelines; retain the catalog for review",
            )
        if pending:
            auth.need(
                pending["server"] == self.server
                and pending["system"] == orig["system_id"]
                and pending["timeline"] == state["timeline"]
                and set(pending["retained"]) <= set(ids),
                "Unresolved archive transaction",
            )
            if pending["retire"] not in ids:
                self.verify_edges(pending["edges"], state)
                if self.mode == "apply":
                    ch.remove(journal, ch.digest(ch.private(journal)))
                return {
                    "source": self.db,
                    "bases": len(ids),
                    "status": "verified-prior-retirement",
                }
            auth.need(
                candidate == pending["retire"],
                "Existing operation no longer matches the approved window",
            )
        if not candidate:
            # Vendor catalog-policy evaluation is read-only and also exercises prefix/list IAM.
            self.cli(
                "barman-cloud-backup-delete",
                [
                    "--dry-run",
                    "--retention-policy",
                    f"RECOVERY WINDOW OF {self.days + 9} DAYS",
                    *args,
                ],
            )
            return {"source": self.db, "bases": len(ids), "status": "awaiting-window"}
        target = ["--backup-id", candidate, *args]
        planned = self.cli("barman-cloud-backup-delete", ["--dry-run", *target])
        auth.need(
            candidate in planned and "Skipping deletion" in planned,
            "Unexpected Barman plan",
        )
        if self.mode == "apply":
            self.lane.live()
            with (ROOT / "historical-drill.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                latest = json.loads((ROOT / (self.db + "-continuous.json")).read_text())
                auth.need(
                    self.catalog() == ids
                    and latest["phase"] == "running"
                    and 0 <= time.time() - latest["last_ready"] < 180
                    and latest["timeline"] == state["timeline"]
                    and int(latest["timeline"], 16) == orig["timeline"]
                    and latest.get("unarchived_observed_seconds", 999) < 300,
                    "Catalog, timeline or RPO changed",
                )
                retained = [i for i in ids if i != candidate]
                edges = sorted({retained[0], retained[-1], history["base"]})
                auth.need(
                    set(edges) <= set(retained),
                    "Historical baseline missing from retained catalog",
                )
                self.verify_edges(edges, latest)
                if not pending:
                    ch.atomic(
                        journal,
                        {
                            "server": self.server,
                            "system": orig["system_id"],
                            "timeline": latest["timeline"],
                            "retire": candidate,
                            "retained": retained,
                            "edges": edges,
                        },
                    )
                self.cli("barman-cloud-backup-delete", target)
                auth.need(self.catalog() == retained, "Unexpected retained Barman inventory")
                self.verify_edges(edges, latest)
                ch.remove(journal, ch.digest(ch.private(journal)))
        return {
            "source": self.db,
            "bases": len(ids),
            "eligible": 1,
            "status": "retired" if self.mode == "apply" else "dry-run",
        }

    def verify_edges(self, edges, state):
        from pilot import get
        from steady import Steady

        probe = Steady(self.db)
        primary = get("clusters.postgresql.cnpg.io", probe.ns, probe.src)
        auth.need(primary["metadata"]["uid"] == probe.uid, "Production identity changed")
        probe.primary = primary["status"]["currentPrimary"]
        for bid in edges:
            expected = state["covered_bases_with_history"][bid]
            auth.need(list(probe.base_coverage(bid)) == expected, "Retained base WAL differs")


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("mode", choices=["apply", "plan"])
    args.add_argument("lane", choices=["authentik", "immich-cnpg"])
    a = args.parse_args()
    try:
        os.umask(0o077)
        auth.need(
            os.geteuid() == 0 and socket.gethostname().split(".")[0] == "node-0",
            "Wrong receiver",
        )
        catalog = Catalog(a.lane, a.mode)
        try:
            report = catalog.run()
        finally:
            catalog.tmp.cleanup()
        if a.mode == "apply" and report["status"] not in (
            "source-unavailable",
            "reader-only",
        ):
            sys.path.insert(0, "/opt/soyspray-home-retention")
            sys.path.insert(1, "/opt/soyspray-durable-home-proof")
            from importlib.util import module_from_spec, spec_from_file_location

            import watch

            spec = spec_from_file_location("lease_api", "/opt/soyspray-durable-home-proof/pilot.py")
            api = module_from_spec(spec)
            spec.loader.exec_module(api)
            watch.lease(api.Api(), a.lane, "retention", datetime.now(timezone.utc))
        print(json.dumps(report))
    except Exception as exc:
        print(
            str(exc) if type(exc) is RuntimeError else type(exc).__name__,
            file=sys.stderr,
        )
        sys.exit(1)
