import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import receiver


class PilotTest(unittest.TestCase):
    def test_iam_never_authorizes_sibling_prefixes(self):
        writer, reader = receiver.policy(), receiver.policy(readonly=True)
        for policy in (writer, reader):
            listing = next(s for s in policy["Statement"] if "s3:ListBucket" in s["Action"])
            self.assertEqual(listing["Condition"]["StringLike"]["s3:prefix"], ["immich/*"])
            for s in policy["Statement"]:
                self.assertEqual(s["Effect"], "Allow")
                self.assertNotIn("*", s["Action"])
                for resource in s["Resource"]:
                    self.assertIn(
                        resource,
                        [
                            "arn:aws:s3:::soyspray-home-pilot",
                            "arn:aws:s3:::soyspray-home-pilot/immich/*",
                        ],
                    )
                if "s3:GetObject" in s["Action"]:
                    self.assertEqual(s["Resource"], ["arn:aws:s3:::soyspray-home-pilot/immich/*"])
        self.assertEqual(reader["Statement"][-1]["Action"], ["s3:GetObject"])
        self.assertIn("s3:PutObject", writer["Statement"][-1]["Action"])

    def test_independent_credentials_allow_same_repository_restore(self):
        material = bytes(range(32))
        a = receiver.client_config(material, "fixture-CA")
        b = receiver.client_config(material, "fixture-CA", readonly=True)
        self.assertEqual(b["access_key"], "f0bb62b1bce2888f4228")
        self.assertNotEqual(a["access_key"], b["access_key"])
        self.assertNotEqual(a["secret_key"], b["secret_key"])
        self.assertEqual(a["restic_password"], b["restic_password"])
        self.assertEqual(a, receiver.client_config(material, "fixture-CA"))
        self.assertNotEqual(a["restic_password"], receiver.derive(material, "disk-key").hex())

    def test_reboot_never_recreates_lost_image_or_directory(self):
        cwd = os.getcwd()
        try:
            with tempfile.TemporaryDirectory(dir="/dev/shm") as tmp:
                os.chdir(tmp)
                with (
                    patch.object(receiver, "select_media"),
                    patch.object(receiver, "seed", return_value=bytes(32)),
                ):
                    with self.assertRaisesRegex(RuntimeError, "Pilot directory missing"):
                        receiver.storage()
                    self.assertFalse(receiver.OWNED.exists())
        finally:
            os.chdir(cwd)

    def test_changed_device_or_transport_rejected_before_writing(self):
        with tempfile.TemporaryDirectory(dir="/dev/shm") as tmp:
            identity = Path(tmp) / "id"
            identity.write_text("e74fcbd2-d5e9-46d1-b0a7-65b03a7da504")
            with (
                patch.object(receiver, "FS_ID", identity),
                patch.object(
                    receiver,
                    "run",
                    side_effect=[
                        b"/dev/example ext4 e74fcbd2-d5e9-46d1-b0a7-65b03a7da504 /",
                        b"sda",
                        b"Other",
                        b"usb",
                    ],
                ),
                patch.object(receiver.os, "chdir") as chdir,
            ):
                with self.assertRaisesRegex(RuntimeError, "approved Seagate"):
                    receiver.select_media()
                chdir.assert_not_called()


if __name__ == "__main__":
    unittest.main()
