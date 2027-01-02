"""Restore one node snapshot locally and verify its real content manifest."""

import argparse
import hashlib
import json
import os
import re
import shutil
import socket
import sqlite3
import ssl
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import yaml


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--profile", choices=("aws", "home-pilot"), default="aws")
    parser.add_argument(
        "--without-artwork",
        action="store_true",
        help="Verify a rewritten AWS snapshot without Jellyfin artwork",
    )
    args = parser.parse_args()
    home = args.profile == "home-pilot"
    if args.without_artwork and (home or not re.fullmatch("[0-9a-f]{64}", args.snapshot)):
        parser.exit(2, "An artwork-free restore requires a full AWS snapshot ID.\n")
    if home and (
        socket.gethostname().split(".")[0] != "node-1"
        or not re.fullmatch("[0-9a-f]{64}", args.snapshot)
    ):
        parser.exit(2, "Use node-1 and the full home snapshot ID.\n")
    os.umask(0o077)
    root = Path(__file__).resolve().parents[2]
    recovery = Path.home() / ".config/soyspray/recovery"
    state = Path.home() / ".local/state/soyspray/restores/node-backup"
    output = state / datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    output.mkdir(parents=True, mode=0o700)
    report = {"status": "failed", "snapshot": args.snapshot, "cleanup": "pending"}
    try:
        if home and os.environ.get("SOYSPRAY_SECONDARY_ESCROW") == "1":
            sys.path.insert(0, str(root / "playbooks/operations/recovery/secondary-home"))
            from secondary_escrow import read

            vault = read("node-backup-home-reader")
        else:
            values = subprocess.check_output(
                [
                    str(root / "soyspray-venv/bin/ansible-vault"),
                    "view",
                    "--vault-password-file",
                    str(recovery / "vault-password"),
                    str(
                        recovery
                        / ("node-backup-home-reader.vault.yml" if home else "node-backup.vault.yml")
                    ),
                ],
                stderr=subprocess.PIPE,
            )
            vault = yaml.safe_load(values)
        credentials = vault["node_backup_home_credentials" if home else "node_backup_credentials"]
        flags = []
        if home:
            required = {
                "RESTIC_REPOSITORY",
                "RESTIC_PASSWORD",
                "AWS_ACCESS_KEY_ID",
                "AWS_SECRET_ACCESS_KEY",
                "AWS_REGION",
            }
            if (
                set(credentials) != required
                or credentials["RESTIC_REPOSITORY"]
                != "s3:https://192.168.20.10:9447/node-backup-home-pilot/node"
            ):
                raise ValueError("Unexpected home credentials.")
            ca = Path(vault["ca_file"])
            pem = ca.read_text().strip()
            if (
                pem.count("-----BEGIN CERTIFICATE-----") != 1
                or hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest() != vault["ca_sha256"]
            ):
                raise ValueError("Unexpected home CA.")
            if shutil.disk_usage(output).free < 5 * 1024**3:
                raise ValueError("Insufficient independent scratch storage.")
            flags = ["--no-lock", "--cacert", str(ca), "--no-cache"]
        env = {**os.environ, **credentials}
        binary = str(Path.home() / ".local/bin/restic")
        if args.without_artwork:
            selected = json.loads(
                subprocess.check_output(
                    [binary, "snapshots", "--json", args.snapshot],
                    env=env,
                    stderr=subprocess.PIPE,
                    timeout=60,
                )
            )
            if (
                len(selected) != 1
                or selected[0].get("id") != args.snapshot
                or selected[0].get("hostname") != "soyspray-node-0"
                or sorted(selected[0].get("tags", [])) != ["node-local", "rewrite"]
                or not re.fullmatch("[0-9a-f]{64}", selected[0].get("original", ""))
            ):
                raise ValueError("Expected the compact node backup")
        if home:
            if not os.access(binary, os.X_OK):
                binary = shutil.which("restic")
                if not binary:
                    raise ValueError("Restic missing on the independent executor.")
            env["NO_PROXY"] = "192.168.20.10"
            selected = json.loads(
                subprocess.check_output(
                    [
                        binary,
                        *flags,
                        "snapshots",
                        "--json",
                        "--host",
                        "soyspray-node-0",
                        "--tag",
                        "node-local",
                        args.snapshot,
                    ],
                    env=env,
                    stderr=subprocess.DEVNULL,
                    timeout=60,
                )
            )
            if (
                len(selected) != 1
                or selected[0].get("id") != args.snapshot
                or selected[0].get("hostname") != "soyspray-node-0"
                or "node-local" not in selected[0].get("tags", [])
            ):
                raise ValueError("Unexpected home snapshot identity.")
        with tempfile.TemporaryDirectory(dir=None if args.without_artwork else output) as temporary:
            destination = Path(temporary)
            if args.without_artwork:
                env["RESTIC_CACHE_DIR"] = str(destination / "cache")
                env["TMPDIR"] = temporary
                destination = destination / "restore"
                destination.mkdir()
            for command in (
                ["check"],
                [
                    "restore",
                    args.snapshot,
                    *(["--verify"] if home else []),
                    "--target",
                    str(destination),
                ],
            ):
                subprocess.run(
                    [binary, *flags, *command],
                    env=env,
                    check=True,
                    capture_output=True,
                    timeout=3600,
                )
            manifests = list(destination.rglob("content-manifest.json"))
            if len(manifests) != 1:
                raise ValueError("Expected one restored content manifest")
            manifest = json.loads(manifests[0].read_text())
            base = manifests[0].parent
            count = 0
            total = 0
            if args.without_artwork:
                if os.path.lexists(base / "jellyfin/metadata"):
                    raise ValueError("Artwork unexpectedly present")
                report["omitted_artwork"] = 0
            for item in manifest["files"]:
                path = base / item["path"]
                if not path.parent.resolve().is_relative_to(base.resolve()):
                    raise ValueError("Restored path escapes the snapshot")
                if (
                    args.without_artwork
                    and item["type"] == "file"
                    and path.is_relative_to(base / "jellyfin/metadata")
                    and ".." not in path.parts
                    and path.suffix.lower() in {".jpg", ".png", ".svg"}
                ):
                    report["omitted_artwork"] += 1
                    continue
                if item["type"] == "symlink":
                    if not path.is_symlink() or os.readlink(path) != item["target"]:
                        raise ValueError("Restored link differs")
                else:
                    if path.is_symlink() or not path.is_file():
                        raise ValueError("Restored regular file differs from the manifest.")
                    with path.open("rb") as stream:
                        digest = hashlib.file_digest(stream, "sha256").hexdigest()
                    if path.stat().st_size != item["bytes"] or digest != item["sha256"]:
                        raise ValueError("Restored file differs from the backup manifest")
                    count += 1
                    total += item["bytes"]
            if args.without_artwork and not report["omitted_artwork"]:
                raise ValueError("No omitted artwork in source manifest")
            db_path = base / "jellyfin/data/jellyfin.db"
            if not db_path.is_file() or not db_path.resolve().is_relative_to(base.resolve()):
                raise ValueError("Restored Jellyfin database missing.")
            db = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)
            try:
                if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise ValueError("Restored Jellyfin SQLite failed integrity check")
                tables = [
                    r[0]
                    for r in db.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                    )
                ]
                report["sqlite_rows"] = {
                    t: db.execute('SELECT count(*) FROM "' + t.replace('"', '""') + '"').fetchone()[
                        0
                    ]
                    for t in tables
                }
                if home:
                    report["sqlite_tables"] = len(report.pop("sqlite_rows"))
                    if report["sqlite_tables"] == 0:
                        raise ValueError("Restored Jellyfin database has no application tables.")
            finally:
                db.close()
            report.update(
                status="passed",
                verified_files=count,
                verified_bytes=total,
                recovery_point=manifest["started_at"],
            )
    except Exception as error:
        report["cause"] = type(error).__name__ if home else type(error).__name__ + ": " + str(error)
    finally:
        report["cleanup"] = (
            "completed" if not list(output.iterdir()) else "inspect remaining workspace"
        )
        (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps({"report": str(output / "report.json"), **report}))
    return 0 if report["status"] == "passed" and report["cleanup"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(run())
