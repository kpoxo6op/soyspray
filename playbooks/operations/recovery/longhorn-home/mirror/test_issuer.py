"""Synthetic allowlist, SigV4 and native config checks. No production key access."""

import os
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from anchor import OFFLINE_POINTS
from bridge import PrivateTree, mapping
from issuer import HOST, Grant, url


class Grants(unittest.TestCase):
    def setUp(self):
        self.g = Grant()
        self.p = next(iter(OFFLINE_POINTS.values()))
        self.key = "a" * 64
        self.map = {
            "phase": "blocks",
            "volume": self.p.volume,
            "backup_sha256": "b" * 64,
            "keys": [self.key],
        }
        self.obj = self.p.prefix + f"blocks/aa/aa/{self.key}.blk"

    def ask(self, phase, key):
        return self.g.request({"phase": phase, "volume": self.p.volume, "key": key})

    def test_only_bound_members(self):
        with self.assertRaises(ValueError):
            self.ask("block", self.obj)
        with self.assertRaises(ValueError):
            self.ask("config", self.p.prefix + "backups/backup_other.cfg")
        self.assertEqual(
            self.ask("config", self.p.prefix + "volume.cfg"), self.p.prefix + "volume.cfg"
        )
        self.assertIsNone(self.g.request(self.map))
        self.assertEqual(self.ask("block", self.obj), self.obj)
        for phase, key in (
            ("block", self.obj),
            ("block", self.obj.replace("aa/", "cc/")),
            ("config", self.p.prefix + "volume.cfg"),
        ):
            with self.assertRaises(ValueError):
                self.ask(phase, key)

    def test_reject_oversize_and_aliases(self):
        with self.assertRaises(ValueError):
            self.g.request(dict(self.map, keys=[self.key] * 255))
        with self.assertRaises(ValueError):
            mapping(self.p, b'{"Size":"10", "siZe":"11"}', b"{}")
        with self.assertRaises(ValueError):
            mapping(self.p, b'{"backingimagename":"hidden"}', b"{}")

    def test_known_sdk_signature(self):
        # Generated independently by AWS CLI v2 s3 presign with fabricated credentials.
        role = {
            "AWS_ACCESS_KEY_ID": "AKIAEXAMPLEEXAMPLE12",
            "AWS_SECRET_ACCESS_KEY": "synthetic-only-no-real-access-1234567890",
        }
        key = self.p.prefix + "volume.cfg"
        v = urlsplit(url(key, role, "20261203T042520Z"))
        values = parse_qs(v.query)
        self.assertEqual(v.netloc, HOST)
        self.assertEqual(values["X-Amz-Expires"], ["120"])
        self.assertEqual(values["X-Amz-SignedHeaders"], ["host"])
        self.assertEqual(
            values["X-Amz-Signature"],
            ["f8baf80326fd5f23021662aad1982b98af3d0f385f0a718672a73a72e5eca870"],
        )

    def test_private_tree_symlinks_hardlinks_size(self):
        with tempfile.TemporaryDirectory(dir="/dev/shm") as d:
            p = Path(d)
            fd = os.open(p, PrivateTree.dirflags)
            try:
                tree = PrivateTree(fd)
                tree.publish("cache/a", b"abc")
                tree.link("cache/a", "point/a")
                self.assertEqual(tree.read("point/a", 3), b"abc")
                with self.assertRaises(ValueError):
                    tree.read("point/a", 2)
                (p / "symlink").symlink_to(p / "cache")
                with self.assertRaises(OSError):
                    tree.read("symlink/a", 3)
                (p / "end").symlink_to(p / "cache/a")
                with self.assertRaises(OSError):
                    tree.read("end", 3)
            finally:
                os.close(fd)
