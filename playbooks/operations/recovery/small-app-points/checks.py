"""Semantic inspection of nonexecuting, private restored application inputs."""

import configparser
import json
import sqlite3
from contextlib import closing

import yaml
from fileset import need


def check(claim, root, info):
    if claim == "qbittorrent-config":
        config = configparser.ConfigParser(interpolation=None, strict=False)
        with (root / "qBittorrent/qBittorrent.conf").open(encoding="utf-8-sig") as f:
            config.read_file(f)
        need(
            config.has_section("Preferences") or config.has_section("BitTorrent"),
            "Restored qBittorrent preferences missing",
        )
        return {
            "configuration_sections": len(config.sections()),
            "application_scope": "preferences and session files",
        }
    if claim == "lazylibrarian-config":
        config = configparser.ConfigParser(interpolation=None, strict=False)
        config.read(root / "config.ini")
        need(config.sections(), "Restored LazyLibrarian configuration is missing")
        with closing(
            sqlite3.connect((root / "lazylibrarian.db").as_uri() + "?mode=ro", uri=True)
        ) as db:
            need(
                db.execute("pragma integrity_check").fetchall() == [("ok",)]
                and not db.execute("pragma foreign_key_check").fetchall(),
                "LazyLibrarian SQLite integrity check failed",
            )
            n = db.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
        need(n > 0, "LazyLibrarian database has no tables")
        return {
            "sqlite_tables": n,
            "configuration_sections": len(config.sections()),
            "application_scope": "configuration database",
        }
    if claim == "zigbee2mqtt-data":
        conf = yaml.safe_load((root / "configuration.yaml").read_text())
        state = json.loads((root / "state.json").read_bytes())
        coordinator = json.loads((root / "coordinator_backup.json").read_bytes())
        database = [
            json.loads(line)
            for line in (root / "database.db").read_bytes().splitlines()
            if line.strip()
        ]
        need(
            isinstance(conf, dict)
            and "mqtt" in conf
            and isinstance(coordinator.get("metadata"), dict)
            and isinstance(coordinator.get("network_key"), dict)
            and isinstance(state, dict)
            and database
            and any(isinstance(d, dict) and d.get("type") == "Coordinator" for d in database),
            "Zigbee coordinator or pairing data missing",
        )
        return {
            "database_records": len(database),
            "state_entries": len(state),
            "coordinator_backup": True,
            "application_scope": "pairing state and coordinator archive; radio untested",
        }
    if claim == "booklore-data":
        need(info["files"] > 0, "BookLore asset directory is empty")
        return {"application_scope": "separate asset PVC; database and books outside this point"}
    if claim in ("booklore-config", "lazylibrarian-books"):
        return {
            "empty_at_capture": info["files"] == 0,
            "application_scope": "dedicated filesystem only",
        }
    raise ValueError("Unexpected source")
