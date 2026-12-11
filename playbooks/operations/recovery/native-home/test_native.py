import importlib.util
import os
import stat
import tempfile
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

import native
import preflight
import secondary

SOURCE = Path(__file__).resolve().parent.parent / "seagate/receiver.py"
spec = importlib.util.spec_from_file_location("shared", SOURCE)
shared = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shared)


class NativeHomeTest(unittest.TestCase):
    def test_offline_scope_keeps_foreign_receiver_checks(self):
        def active(cmd):
            return SimpleNamespace(
                returncode=1 if cmd[-1] == "soyspray-seagate-proxy.socket" else 0
            )

        with (
            patch.object(native.subprocess, "run", side_effect=active),
            patch.object(
                native, "request", return_value=(403, b"<Error><Code>AccessDenied</Code></Error>")
            ) as request,
        ):
            with self.assertRaisesRegex(RuntimeError, "Immich receiver"):
                native.check_foreign_endpoints(Mock(), "obsidian", "reader", "writer", False)
            native.check_foreign_endpoints(Mock(), "obsidian", "reader", "writer", True)
            self.assertEqual(request.call_count, 2 * (len(native.PROFILES) - 1))
            request.return_value = (200, b"<ok/>")
            with self.assertRaisesRegex(RuntimeError, "Foreign receiver"):
                native.check_foreign_endpoints(Mock(), "obsidian", "reader", "writer", True)

    def test_isolated_storage_identities_and_caps(self):
        self.assertEqual(sum(p["gib"] for p in native.PROFILES.values()), 74)
        self.assertEqual(len({p["port"] for p in native.PROFILES.values()}), 5)
        source_key = b"x" * 32
        unique = set()
        for lane, p in native.PROFILES.items():
            clone = Mock()
            native.configure(clone, lane)
            self.assertEqual(clone.SIZE, p["gib"] * 1024**3)
            self.assertNotEqual(clone.ETC, shared.ETC)
            self.assertNotEqual(clone.OWNED, shared.OWNED)
            self.assertNotEqual(clone.DM, shared.DM)
            self.assertNotEqual(clone.DATA, shared.DATA)
            lane_key = shared.derive(source_key, "native/" + lane)
            unique.update(
                shared.derive(lane_key, role)
                for role in ("disk-key", "writer-secret", "reader-secret")
            )
        self.assertEqual(len(unique), 15)

    def test_reference_unit_only_opens_this_bucket_and_object_scope(self):
        for lane, p in native.PROFILES.items():
            if lane == "obsidian":
                continue
            read, write = [native.bucket_policy(lane, ro)["Statement"] for ro in (True, False)]
            arn = "arn:aws:s3:::" + p["bucket"]
            self.assertEqual(read[0]["Resource"], [arn])
            self.assertEqual(read[1]["Action"], ["s3:GetObject"])
            self.assertEqual(read[1]["Resource"], write[1]["Resource"])
            self.assertTrue(read[1]["Resource"][0].startswith(arn + "/" + p["object_prefix"]))
            self.assertIn("s3:AbortMultipartUpload", write[1]["Action"])
            self.assertEqual("s3:DeleteObject" in write[1]["Action"], lane == "longhorn")
            self.assertTrue(all("*" not in grant["Action"] for grant in read + write))

    def test_growth_and_all_lanes_counted_before_initializing(self):
        fake = Mock(f_blocks=1000, f_frsize=native.GIB, f_bavail=281)
        with patch.object(native.os, "statvfs", return_value=fake):
            with self.assertRaisesRegex(RuntimeError, "do not fit"):
                native.reserve(Mock(), 8)
            fake.f_bavail = 282
            native.reserve(Mock(), 8)

    def test_verified_prior_lane_reduces_remaining_capacity_once(self):
        usage = Mock(f_blocks=1000, f_frsize=native.GIB, f_bavail=266)
        owner = Mock(st_mode=stat.S_IFREG | 0o600, st_uid=0, st_nlink=1, st_size=32)
        with (
            patch.object(preflight.os, "statvfs", return_value=usage),
            patch.object(Path, "exists", lambda obj: "longhorn" in obj.name),
            patch.object(Path, "lstat", return_value=owner),
            patch.object(Path, "read_bytes", return_value=b"1" * 32),
            patch.object(preflight, "allocated", return_value=True) as verify,
        ):
            result = preflight.disk_budget(Path("/srv/media"), native.PROFILES, 8)
            self.assertEqual(result["remaining_staging_bytes"], 58 * native.GIB)
            self.assertEqual(result["verified_allocations"], ["longhorn"])
            verify.return_value = False
            with self.assertRaisesRegex(RuntimeError, "do not fit"):
                preflight.disk_budget(Path("/srv/media"), native.PROFILES, 8)

    def test_capacity_credit_requires_matching_marker_and_luks_uuid(self):
        root_seed = b"r" * 32
        seed = shared.derive(root_seed, "native/longhorn")
        with tempfile.TemporaryDirectory(dir="/dev/shm") as tmp:
            media = Path(tmp)
            store = media / ".soyspray-seagate-longhorn-v1"
            store.mkdir(mode=0o700)
            file = store / "native.luks"
            with file.open("xb") as stream:
                os.posix_fallocate(stream.fileno(), 0, 4096)
            file.chmod(0o600)
            marker = store / ".owner"
            marker.write_bytes(shared.derive(seed, "owner").hex().encode())
            lstat = Path.lstat

            def root_stat(path):
                st = lstat(path)
                return SimpleNamespace(
                    st_mode=st.st_mode,
                    st_uid=0,
                    st_nlink=st.st_nlink,
                    st_dev=st.st_dev,
                    st_size=st.st_size,
                    st_blocks=st.st_blocks,
                )

            luks = Mock(
                returncode=0,
                stdout=str(uuid.UUID(bytes=shared.derive(seed, "luks-uuid")[:16], version=4)),
            )
            with (
                patch.object(Path, "lstat", root_stat),
                patch.object(preflight.subprocess, "run", return_value=luks),
            ):
                self.assertTrue(preflight.allocated(media, "longhorn", 4096, root_seed))
                luks.stdout = str(uuid.uuid4())
                self.assertFalse(preflight.allocated(media, "longhorn", 4096, root_seed))
                marker.write_bytes(b"foreign")
                self.assertFalse(preflight.allocated(media, "longhorn", 4096, root_seed))

    def test_signed_marker_binds_real_port_and_rejects_modified_host(self):
        reader = {"AWS_ACCESS_KEY_ID": "A" * 20, "AWS_SECRET_ACCESS_KEY": "x" * 40}
        key = "longhorn-home/longhorn/.probe/marker"

        def signature(port):
            path = native.presign(f"192.168.20.10:{port}", key, reader, "20261203T010101Z")
            return parse_qs(urlsplit(path).query)["X-Amz-Signature"][0]

        self.assertNotEqual(signature(9444), signature(443))
        self.assertEqual(
            signature(9444), "ff6f8fde5a67786d2bcafd6a25ba6e21fafb2dce5dfa82042bde7af308ad8b56"
        )

    def test_secondary_rights_do_not_authorize_archive_deletion(self):
        node = native.bucket_policy("node", False)["Statement"]
        deletes = [s["Resource"] for s in node if "s3:DeleteObject" in s["Action"]]
        self.assertEqual(deletes, [["arn:aws:s3:::node-backup-home-pilot/node/locks/*"]])
        for reader, action in [(True, "s3:GetObject"), (False, "s3:PutObject")]:
            policy = native.bucket_policy("obsidian", reader)["Statement"]
            self.assertEqual(
                policy,
                [
                    {
                        "Effect": "Allow",
                        "Action": [action],
                        "Resource": ["arn:aws:s3:::obsidian-home-pilot/pilot/*/obsidian-main.json"],
                    }
                ],
            )

    def test_node_repo_initialization_only_for_exact_probe_prefix(self):
        xml = b"<ListBucketResult><IsTruncated>false</IsTruncated><Contents><Key>node/.soyspray-native-probe/marker-v1</Key></Contents></ListBucketResult>"
        self.assertTrue(secondary.fresh_node_prefix(xml))
        self.assertFalse(secondary.fresh_node_prefix(xml.replace(b"false", b"true")))
        self.assertFalse(
            secondary.fresh_node_prefix(
                xml.replace(b".soyspray-native-probe/marker-v1", b"data/old-pack")
            )
        )

    def test_refuses_to_adopt_a_foreign_node_secret(self):
        creds = {
            "AWS_ACCESS_KEY_ID": "test",
            "AWS_SECRET_ACCESS_KEY": "test",
            "AWS_REGION": "us-east-1",
            "ca.crt": "CA",
        }
        with patch.object(
            secondary,
            "kube",
            return_value={"immutable": True, "data": {}, "metadata": {"labels": {}}},
        ) as kube:
            with self.assertRaisesRegex(RuntimeError, "foreign or differs"):
                secondary.node_secret(shared, b"0" * 32, creds)
            self.assertEqual(kube.call_count, 1)


if __name__ == "__main__":
    unittest.main()
