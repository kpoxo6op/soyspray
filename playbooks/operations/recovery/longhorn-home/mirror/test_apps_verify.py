"""Synthetic fixtures only. Never contact a recovered or live database."""

import contextlib
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import unquote, urlsplit

import apps_books
import apps_databases as native
import apps_verify as runner


class DetachedApps(unittest.TestCase):
    def test_books_checks_every_file_and_validates_epub_members(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with zipfile.ZipFile(root / "sample.epub", "w") as z:
                z.writestr("mimetype", b"application/epub+zip")
                z.writestr(
                    "META-INF/container.xml",
                    b'<container><rootfile full-path="book.opf"/></container>',
                )
                z.writestr("book.opf", b"<package/>")
            (root / "other.txt").write_bytes(b"side")
            report = apps_books.check(root, runner.regular_files)
            self.assertEqual(report["regular_files"], 2)
            self.assertEqual(report["zip_books"], 1)
            self.assertEqual(report["other_files"], 1)
            self.assertFalse(report["config_database_verified"])
            (root / "broken.pdf").write_bytes(b"%PDF-1.4\ntruncated")
            with self.assertRaises(ValueError):
                apps_books.check(root, runner.regular_files)

    def test_symlinks_and_special_files_never_enter_copy_or_reads(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "link").symlink_to("/etc")
            with self.assertRaises(ValueError):
                list(runner.regular_files(root))
            (root / "link").unlink()
            os.mkfifo(root / "fifo")
            with self.assertRaises(ValueError):
                list(runner.regular_files(root))

    @staticmethod
    def fixture_fetch(incomplete=False, change_revision=False):
        docs = [
            {
                "_id": "note",
                "_rev": "1-ok",
                "type": "plain",
                "size": 3,
                "children": ["leaf"],
                "path": "fixture",
            },
            {"_id": "leaf", "_rev": "1-ok", "type": "leaf", "data": "abc"},
        ]
        if incomplete:
            docs.append(
                {
                    "_id": "missing",
                    "_rev": "1-ok",
                    "type": "plain",
                    "size": 3,
                    "children": ["absent"],
                    "path": "fixture",
                }
            )

        def fetch(path):
            route = unquote(urlsplit(path).path)
            if route == "/obsidian-main":
                return {
                    "doc_count": len(docs),
                    "db_name": "obsidian-main",
                    "update_seq": "snapshot",
                }
            if route.endswith("/_all_docs"):
                return {
                    "total_rows": len(docs),
                    "rows": [{"id": doc["_id"], "doc": doc} for doc in docs],
                }
            if route.endswith("/note"):
                return {**docs[0], "_rev": "2-other" if change_revision else "1-ok"}
            raise AssertionError("Unexpected object read")

        return fetch

    def test_full_document_and_exact_revision_required(self):
        row = native.inspect_couch(self.fixture_fetch(), runner.need)
        self.assertTrue(row["native_object_read"] and row["all_note_data_verified"])
        self.assertEqual(row["all_current_document_rows"], 2)
        self.assertFalse(row["binary_attachments_decoded"])
        with self.assertRaises(ValueError):
            native.inspect_couch(self.fixture_fetch(change_revision=True), runner.need)
        row = native.inspect_couch(self.fixture_fetch(incomplete=True), runner.need)
        self.assertEqual(row["missing_chunk_notes"], 1)
        self.assertFalse(row["all_note_data_verified"])

    def test_offline_sql_requires_joined_sources_and_successful_all_db_amcheck(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "work"
            work.mkdir()
            src = Path(tmp) / "origin"
            (src / "db").mkdir(parents=True)
            (src / "db" / "PG_VERSION").write_text("17")
            (src / "recording.mp4").write_bytes(b"fixture")
            h = Mock(
                need=runner.need,
                regular_files=runner.regular_files,
                MIB=runner.MIB,
                GIB=runner.GIB,
                NERD=["nerdctl"],
            )
            h.isolated.return_value = contextlib.nullcontext("fixture")
            h.copy_tree.return_value = 5

            def command(args, **kw):
                if any("pg_amcheck" in arg for arg in args):
                    self.assertIn("--all", args)
                    self.assertIn("--install-missing", args)
                    return SimpleNamespace(stdout=b"")
                q = args[-1]
                if "server_version_num" in q:
                    s = b"170005"
                elif "pg_database" in q:
                    s = b"testdb"
                elif "m3u_m3uaccount" in q:
                    self.assertIn("channels_channelstream", q)
                    self.assertIn("^https?://", q)
                    s = b"2|3|1|4"
                else:
                    s = b"1"
                return SimpleNamespace(stdout=s)

            h.run.side_effect = command
            report = {}
            with patch("apps_databases.os.chown"):
                native.dispatcharr(h, src, work, report)
            self.assertTrue(report["all_databases_amcheck"])
            self.assertEqual(report["linked_streams"], 3)
            self.assertEqual(report["local_media_files_read"], 1)
            self.assertFalse(report["external_stream_playback_checked"])
            args = h.isolated.call_args.args
            self.assertEqual(args[0], native.PG)
            self.assertNotIn(str(src), json.dumps(args, default=str))

    def test_container_contract_uses_cached_origin_and_no_network(self):
        token = "ab" * 16
        calls = []

        def command(args, **kw):
            calls.append(args)
            if args[3:5] == ["image", "inspect"]:
                return SimpleNamespace(stdout=json.dumps([native.PG]).encode())
            if args[3:5] == ["container", "inspect"]:
                return SimpleNamespace(stdout=token.encode(), returncode=0)
            return SimpleNamespace(stdout=b"", returncode=0)

        with (
            patch("apps_verify.uuid.uuid4", return_value=SimpleNamespace(hex=token)),
            patch("apps_verify.run", side_effect=command),
        ):
            with runner.isolated(native.PG, 26, Path("/scratch/work"), [], "/bin/true", []):
                pass
        create = next(args for args in calls if "create" in args)
        for flag in (
            "--pull=never",
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--memory-swap=1g",
        ):
            self.assertIn(flag, create)
        self.assertNotIn("--privileged", create)
