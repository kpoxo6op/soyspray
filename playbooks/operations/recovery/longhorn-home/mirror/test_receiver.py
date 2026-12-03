"""Offline regressions: transport is replaced; AWS requests and credential access are unnecessary."""

import hashlib
import tempfile
import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from email.message import Message
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import urlencode

import receiver as r
from bridge import Point

V = "synthetic-volume"
P = Point(V, "backup-synthetic", "snapshot-synthetic", "t", "t", 4 * r.MIB, 2 * r.MIB)
KEY = P.prefix + "volume.cfg"
NOW = datetime(2026, 12, 3, 12, tzinfo=timezone.utc).timestamp()


def grant(key=KEY, **override):
    params = {
        "X-Amz-Algorithm": "AWS4-HMAC-SHA256",
        "X-Amz-Credential": "EXAMPLEONLYFAKEKEY01/20261203/ap-southeast-2/s3/aws4_request",
        "X-Amz-Date": "20261203T120000Z",
        "X-Amz-Expires": "120",
        "X-Amz-SignedHeaders": "host",
        "X-Amz-Signature": "a" * 64,
    }
    params.update(override)
    return "https://" + r.HOST + "/longhorn/" + key + "?" + urlencode(params)


def headers(**data):
    out = Message()
    for key, value in data.items():
        out[key.replace("_", "-")] = value
    return out


@contextmanager
def scratch():
    with tempfile.TemporaryDirectory() as tmp, r.fd_open(tmp, r.DIR) as root:
        yield Path(tmp), root


class Protocol(unittest.TestCase):
    def test_signed_target_and_rejections(self):
        self.assertTrue(r.signed_target(grant(), KEY, NOW).startswith("/longhorn/" + KEY + "?"))
        for u, key, now in [
            (grant().replace(r.HOST, r.HOST + ".example"), KEY, NOW),
            (grant().replace("https:", "http:"), KEY, NOW),
            (grant().replace(r.HOST, "user@" + r.HOST), KEY, NOW),
            (grant().replace(r.HOST, r.HOST + ":443"), KEY, NOW),
            (grant(KEY.replace("volumes", "..")), KEY.replace("volumes", ".."), NOW),
            (grant().replace("/volume.cfg?", "/%2e%2e/volume.cfg?"), KEY, NOW),
            (grant(KEY + "x"), KEY, NOW),
            (grant() + "&X-Amz-Date=x", KEY, NOW),
            (grant(**{"X-Amz-Expires": "121"}), KEY, NOW),
            (grant(**{"X-Amz-SignedHeaders": "host;range"}), KEY, NOW),
            (
                grant(**{"X-Amz-Credential": "X" * 20 + "/20261203/us-east-1/s3/aws4_request"}),
                KEY,
                NOW,
            ),
            (grant(), KEY, NOW + 120),
            (grant(), KEY, NOW - 1),
        ]:
            with self.assertRaises(ValueError):
                r.signed_target(u, key, now)

    def test_response_framing(self):
        self.assertEqual(r.read_response(headers(Content_Length="21"), 21), 21)
        duplicate = headers(Content_Length="21")
        duplicate["Content-Length"] = "21"
        for h in [
            Message(),
            duplicate,
            headers(Content_Length="22"),
            headers(Content_Length="00"),
            headers(Content_Length="2", Transfer_Encoding="chunked"),
            headers(Content_Length="2", Content_Range="bytes 0-1/2"),
            headers(Content_Length="2", Content_Encoding="gzip"),
        ]:
            with self.assertRaises(ValueError):
                r.read_response(h, 21)

    def test_failed_or_partial_response_never_retried(self):
        target = "/bounded"
        for status, data in ((302, b""), (200, b"x"), (200, b"xyz"), (200, b"xy")):
            with patch.object(r.http.client, "HTTPSConnection") as factory:
                conn = factory.return_value
                resp = conn.getresponse.return_value.__enter__.return_value
                resp.status, resp.headers = status, headers(Content_Length="2")
                resp.read.return_value = data
                if status == 200 and data == b"xy":
                    self.assertEqual(r.fetch(target, 2), data)
                else:
                    with self.assertRaises(ValueError):
                        r.fetch(target, 2)
                self.assertEqual(conn.request.call_count, 1)
                self.assertEqual(conn.request.call_args.args, ("GET", target))
                self.assertEqual(resp.read.call_count, int(status == 200))
                conn.close.assert_called_once()


class Accounting(unittest.TestCase):
    def test_get_failure_reserved_across_restart_and_exhaustion(self):
        with (
            scratch() as (_, root),
            patch.object(r, "GETS", 2),
            patch.object(r, "BYTES", 2 * r.MIB),
        ):
            for index in range(3):
                with r.grant_ledger(root) as ledger:
                    g = r.Grants(P, ledger, Mock())
                    with (
                        patch.object(r, "exchange", return_value=grant()),
                        patch.object(r.time, "time", return_value=NOW),
                        patch.object(r, "fetch", side_effect=OSError("synthetic")) as fetch,
                    ):
                        with self.assertRaises((OSError, ValueError)):
                            g.get(KEY, r.MIB)
                        self.assertEqual(fetch.call_count, int(index < 2))
                    self.assertEqual(
                        (ledger.gets, ledger.bytes), (min(index + 1, 2), min(index + 1, 2) * r.MIB)
                    )

    def test_byte_cap_and_broken_journal(self):
        with scratch() as (p, root), patch.object(r, "BYTES", r.MIB):
            with r.grant_ledger(root) as ledger:
                with self.assertRaises(ValueError):
                    ledger.reserve(KEY, r.MAX_PACKED)
                self.assertEqual(ledger.gets, 0)
                ledger.reserve(KEY, r.MIB)
            (p / "grant-v1" / "001").write_bytes(b"")
            with self.assertRaises(ValueError), r.grant_ledger(root):
                pass

    def test_lock_and_symlinks(self):
        with scratch() as (p, root):
            with r.grant_ledger(root), r.fd_open(p, r.DIR) as other:
                with self.assertRaises(BlockingIOError), r.grant_ledger(other):
                    pass
            journal = p / "grant-v1"
            goal = p / "other"
            goal.write_text("unchanged")
            (journal / "001").symlink_to(goal)
            with self.assertRaises(OSError), r.grant_ledger(root):
                pass
            (journal / "001").unlink()
            journal.rmdir()
            journal.symlink_to(p)
            with self.assertRaises(OSError), r.grant_ledger(root):
                pass
            self.assertEqual(goal.read_text(), "unchanged")

    def test_map_admission_no_unknown_block_or_wrong_charge(self):
        g = r.Grants(P, Mock(), Mock())
        h = hashlib.sha256(b"synthetic").hexdigest()
        key = P.prefix + f"blocks/{h[:2]}/{h[2:4]}/{h}.blk"
        with patch.object(r, "exchange", return_value="accepted") as channel:
            with self.assertRaises(ValueError):
                g.get(key, r.MAX_PACKED)
            with self.assertRaises(ValueError):
                g.get(KEY, 1)
            g.admit_blocks(P, "a" * 64, [h])
            with self.assertRaises(ValueError):
                g.get(KEY, r.MIB)
            with self.assertRaises(ValueError):
                g.get(key.replace(h, "0" * 64), r.MAX_PACKED)
            self.assertEqual(channel.call_count, 1)
            g.ledger.reserve.assert_not_called()

    def test_synthetic_full_mirror_no_refetch_and_durable_confirmations(self):
        import json

        from bridge import checksum, mirror
        from fixture import content, pack

        block = content(b"A")
        h = checksum(block)
        b = {
            "VolumeName": P.volume,
            "Name": P.backup,
            "SnapshotName": P.snapshot,
            "SnapshotCreatedAt": P.captured,
            "CreatedTime": P.created,
            "CompressionMethod": "lz4",
            "Size": str(P.mapped),
            "Blocks": [{"Offset": 0, "BlockChecksum": h}],
        }
        payloads = {
            KEY: json.dumps({"Name": P.volume, "Size": str(P.size)}).encode(),
            P.prefix + "backups/backup_" + P.backup + ".cfg": json.dumps(b).encode(),
            P.prefix + f"blocks/{h[:2]}/{h[2:4]}/{h}.blk": pack(block),
        }
        issued = []

        def issue(m):
            if m["phase"] == "blocks":
                self.assertEqual(m["keys"], [h])
                return "accepted"
            issued.append(m["key"])
            return grant(m["key"])

        with (
            scratch() as (tmp, root),
            patch.object(r, "exchange", side_effect=issue),
            patch.object(r.time, "time", return_value=NOW),
            patch.object(r, "fetch", side_effect=lambda target, limit: payloads[issued[-1]]),
        ):
            for expected in (1, 0):
                with r.grant_ledger(root) as ledger:
                    g = r.Grants(P, ledger, Mock())
                    self.assertEqual(mirror(root, P, g.get, g.admit_blocks), expected)
                    self.assertEqual(
                        ledger.totals(),
                        {
                            "reserved_gets": 3,
                            "reserved_bytes": 2 * r.MIB + r.MAX_PACKED,
                            "confirmed_http_200": 3,
                            "confirmed_body_bytes": sum(map(len, payloads.values())),
                            "reservations_without_confirmed_response": 0,
                        },
                    )
            self.assertEqual(issued, list(payloads))
            self.assertTrue((tmp / "points" / V / P.backup / "complete.json").is_file())

    def test_space_checks_before_signing_or_spending(self):
        g = r.Grants(P, Mock(), Mock(side_effect=ValueError("capacity")))
        with patch.object(r, "exchange") as channel, self.assertRaises(ValueError):
            g.get(KEY, r.MIB)
        channel.assert_not_called()
        g.ledger.reserve.assert_not_called()


if __name__ == "__main__":
    unittest.main()
