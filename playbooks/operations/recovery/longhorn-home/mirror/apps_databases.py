"""Native offline database verification. All private responses remain in node-1 memory."""

import base64
import importlib
import json
import os
import re
import secrets
import sys
import time
from pathlib import Path
from urllib.parse import quote, urlencode

COUCH = "couchdb@sha256:2817ad50b5c5cf7461f5963670466197426605a790a19a6208068c509a2d8a59"
PG = "ghcr.io/cloudnative-pg/postgresql@sha256:b1deeed2aa998b2f381e39c5cadb9ec06127708c8bd62965743af19abf21628f"
BINDIR = "/usr/lib/postgresql/17/bin/"
MEDIA = {".m3u", ".m3u8", ".ts", ".mp4", ".mkv", ".jpg", ".jpeg", ".png", ".webp"}


def ownerfile(path, text, uid, mode=0o600):
    with path.open("x") as handle:
        handle.write(text)
    os.chown(path, uid, uid)
    os.chmod(path, mode)


def poll(fn):
    end = time.monotonic() + 65
    while time.monotonic() < end:
        if fn():
            return
        time.sleep(1)
    raise ValueError("Native startup timed out")


def reference_checks():
    here = Path(__file__).resolve()
    roots = [here.parent, here.parents[5]] if len(here.parents) > 5 else [here.parent]
    for root in roots:
        if (root / "apps/obsidian-livesync/check_restore.py").is_file() and (
            root / "scripts/restore_common.py"
        ).is_file():
            sys.path.insert(0, str(root))
            return importlib.import_module("apps.obsidian-livesync.check_restore")
    raise ImportError("Missing maintained Obsidian data validator")


def inspect_couch(fetch, require, progress=None):
    if progress is None:
        progress = {}
    progress["database_opened"] = False
    db = fetch("/obsidian-main")
    expected = db.get("doc_count")
    require(
        isinstance(expected, int)
        and 0 < expected <= 100000
        and db.get("db_name") == "obsidian-main"
    )
    progress.update(database_opened=True, expected_documents=expected, inventory_rows=0)
    listing = fetch("/obsidian-main/_all_docs?include_docs=true&attachments=true&conflicts=true")
    entries = listing.get("rows")
    require(isinstance(entries, list) and len(entries) == listing.get("total_rows") == expected)
    progress["inventory_rows"] = len(entries)
    check = reference_checks()
    report, incomplete = check.inspect_documents({"rows": entries})
    progress.update({k: v for k, v in report.items() if type(v) is int})
    incomplete_ids = {doc["_id"] for doc in incomplete}
    note = next(
        row["doc"]
        for row in entries
        if row["doc"].get("type") == "plain"
        and not row["doc"].get("deleted")
        and not row["doc"].get("_deleted")
        and row["doc"].get("_rev")
        and row["id"] not in incomplete_ids
    )
    progress["missing_chunk_notes"] = len(incomplete)
    revision_path = (
        "/obsidian-main/"
        + quote(note["_id"], safe="")
        + "?"
        + urlencode({"rev": note["_rev"], "attachments": "true", "conflicts": "true"})
    )
    doc = fetch(revision_path)
    progress["native_object_read"] = (
        doc.get("_id") == note["_id"] and doc.get("_rev") == note["_rev"]
    )
    progress["revision_body_equal"] = doc == note
    progress["consistent_update_sequence"] = (
        fetch("/obsidian-main").get("update_seq") == db["update_seq"]
    )
    progress["failed_stage"] = 5
    binary_check = importlib.import_module("apps.obsidian-offsite-backup.home.pilot")
    indexed = {row["id"]: row["doc"] for row in entries}
    active_attachments = decoded_bytes = conflict_documents = 0
    for source_doc in indexed.values():
        conflict_documents += bool(source_doc.get("_conflicts"))
        for att in source_doc.get("_attachments", {}).values():
            decoded_bytes += len(binary_check.native_data(att))
            active_attachments += 1
        if (
            source_doc.get("type") == "newnote"
            and not source_doc.get("deleted")
            and not source_doc.get("_deleted")
        ):
            count, _ = binary_check.binary_data(source_doc, indexed)
            decoded_bytes += count
            active_attachments += 1
    progress.update(
        all_current_document_rows=len(entries),
        active_attachment_docs=active_attachments,
        binary_attachments_decoded=active_attachments > 0,
        decoded_attachment_bytes=decoded_bytes,
        documents_with_conflicts=conflict_documents,
        original_admin_identity_verified=False,
        all_note_data_verified=report["complete_note_recovery"]["value"] == "passed",
    )
    require(
        progress["native_object_read"]
        and progress["revision_body_equal"]
        and progress["consistent_update_sequence"]
        and not conflict_documents
    )
    return progress


def obsidian(h, src, work, report):
    uid = 5984
    h.need(any(src.glob("shards/*/obsidian-main.*.couch")))
    report["writable_copy_bytes"] = h.copy_tree(src, work / "db", uid)
    password = secrets.token_hex(24)
    cfg = work / "cfg"
    cfg.mkdir(mode=0o700)
    os.chown(cfg, uid, uid)
    ownerfile(
        cfg / "99-proof.ini",
        "[chttpd]\nbind_address = 127.0.0.1\n[admins]\nproof = "
        + password
        + "\n[couchdb]\nsingle_node = true\n[log]\nwriter = stderr\n",
        uid,
    )
    ownerfile(work / ".erlang.cookie", secrets.token_hex(24), uid, 0o400)
    auth = base64.b64encode(("proof:" + password).encode()).decode()
    report["failed_stage"] = 3
    mounts = [
        "-v",
        str(work / "db") + ":/opt/couchdb/data:rw",
        "-v",
        str(cfg) + ":/opt/couchdb/etc/local.d:rw",
    ]
    with h.isolated(
        COUCH,
        uid,
        work,
        mounts,
        "/opt/couchdb/bin/couchdb",
        [],
        ["HOME=/w", "ERL_FLAGS=+S 2:2 -name couchdb@127.0.0.1"],
    ) as name:

        def fetch(path):
            h.need(path.startswith("/") and not any(c in path for c in '\r\n"\\'))
            conf = f'header = "Authorization: Basic {auth}"\nurl = "http://127.0.0.1:5984{path}"\n'.encode()
            raw = h.bounded_stdout(
                h.NERD
                + [
                    "exec",
                    "-i",
                    name,
                    "curl",
                    "--noproxy",
                    "*",
                    "--silent",
                    "--fail",
                    "--max-time",
                    "20",
                    "--max-filesize",
                    "67108864",
                    "--config",
                    "-",
                ],
                data=conf,
                limit=64 * h.MIB,
            )
            h.need(0 < len(raw) <= 64 * h.MIB)
            return json.loads(raw)

        def ready():
            try:
                return fetch("/_session").get("userCtx", {}).get("name") == "proof"
            except (ValueError, OSError):
                return False

        poll(ready)
        report["ephemeral_admin_auth"] = True
        report["failed_stage"] = 4
        report.update(inspect_couch(fetch, h.need, report))


def dispatcharr(h, src, work, report):
    uid = 26
    pgdata = src / "db"
    version = pgdata / "PG_VERSION"
    h.need(
        pgdata.resolve() == pgdata
        and version.resolve() == version
        and version.is_file()
        and version.stat().st_size <= 8
        and version.read_bytes().strip() == b"17"
        and not any((pgdata / n).exists() for n in ("standby.signal", "recovery.signal"))
    )
    report["source_pg_major"] = 17
    report["writable_copy_bytes"] = h.copy_tree(
        pgdata,
        work / "db",
        uid,
        (
            "postmaster.pid",
            "postmaster.opts",
            "postgresql.auto.conf",
            "postgresql.conf",
            "pg_hba.conf",
            "pg_ident.conf",
        ),
    )
    ownerfile(work / "hba", "local all all trust\n", uid)
    ownerfile(work / "ident", "", uid)
    ownerfile(
        work / "pg.conf",
        "listen_addresses=''\nunix_socket_directories='/w'\nhba_file='/w/hba'\nident_file='/w/ident'\n"
        "archive_mode=off\nssl=off\nautovacuum=off\nlogging_collector=off\nshared_buffers='64MB'\n",
        uid,
    )
    # Prevent the image's Dockerfile VOLUME from creating a host-backed anonymous volume.
    mounts = ["-v", str(work / "db") + ":/var/lib/postgresql/data:rw"]
    report["failed_stage"] = 3
    with h.isolated(
        PG,
        uid,
        work,
        mounts,
        BINDIR + "postgres",
        ["-D", "/w/db", "-c", "config_file=/w/pg.conf"],
        ["HOME=/w", "TMPDIR=/w"],
    ) as name:

        def psql(db, q, check=True):
            return h.run(
                h.NERD
                + [
                    "exec",
                    name,
                    BINDIR + "psql",
                    "-XAtqw",
                    "-v",
                    "ON_ERROR_STOP=1",
                    "-h",
                    "/w",
                    "-U",
                    "dispatch",
                    "-d",
                    db,
                    "-c",
                    q,
                ],
                check=check,
            )

        poll(lambda: psql("postgres", "SELECT 1", False).stdout.strip() == b"1")
        major = psql("postgres", "SHOW server_version_num").stdout.strip()
        h.need(major.isdigit() and int(major) // 10000 == 17)
        dbs = (
            psql(
                "postgres",
                "SELECT datname FROM pg_database WHERE datallowconn AND NOT datistemplate AND datname<>'postgres'",
            )
            .stdout.decode()
            .splitlines()
        )
        h.need(len(dbs) == 1 and re.fullmatch("[a-zA-Z_][a-zA-Z0-9_]{0,62}", dbs[0]))
        report["failed_stage"] = 4
        h.run(
            h.NERD
            + [
                "exec",
                name,
                BINDIR + "pg_amcheck",
                "--host=/w",
                "--username=dispatch",
                "--all",
                "--install-missing",
                "--jobs=1",
                "--no-password",
            ],
            timeout=120,
        )
        report.update(
            native_pg17_sql=True, all_databases_amcheck=True, external_stream_playback_checked=False
        )
        rows = (
            psql(
                dbs[0],
                "SELECT count(DISTINCT c.id),count(DISTINCT s.id),count(DISTINCT a.id),"
                "count(*) FILTER (WHERE s.url ~* '^https?://') FROM public.dispatcharr_channels_channel c "
                "JOIN public.dispatcharr_channels_channelstream l ON l.channel_id=c.id JOIN public.dispatcharr_channels_stream s ON s.id=l.stream_id "
                "JOIN public.m3u_m3uaccount a ON a.id=s.m3u_account_id",
            )
            .stdout.decode()
            .strip()
            .split("|")
        )
        h.need(len(rows) == 4 and all(s.isdigit() for s in rows))
        report.update(
            zip(
                ("linked_channels", "linked_streams", "referenced_accounts", "http_source_links"),
                map(int, rows),
                strict=True,
            )
        )
        h.need(all(int(value) > 0 for value in rows))
    report["failed_stage"] = 5
    media_files = media_bytes = 0
    for f, size in h.regular_files(src, skip_root=("db",)):
        if f.relative_to(src).parts[0] == "db" or f.suffix.lower() not in MEDIA:
            continue
        media_files += 1
        media_bytes += size
        h.need(media_bytes <= 2 * h.GIB)
        n = 0
        with f.open("rb") as handle:
            while chunk := handle.read(h.MIB):
                n += len(chunk)
        h.need(n == size)
    report.update(local_media_files_read=media_files, local_media_bytes_read=media_bytes)
