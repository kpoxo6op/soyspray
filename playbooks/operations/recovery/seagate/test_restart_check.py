import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import restart_check as drill


class RestartTests(unittest.TestCase):
    def test_stop_never_unmounts_the_parent_or_closes_any_foreign_mapping(self):
        r = Mock(DATA=Path("/run/soyspray-seagate/data"), MAP="soyspray-seagate-pilot")
        r.DM.exists.return_value = False
        calls = []

        def run(*args):
            calls.append(args)
            if any(str(arg).startswith("--property=") for arg in args):
                return "\n".join("Id=" + unit for unit in drill.UNITS).encode()
            if "ActiveState" in args:
                return b"inactive\n"
            if args[0] == "dmsetup":
                return b"0\n"
            return b""

        with (
            patch.object(drill, "device", return_value=["original"]),
            patch.object(drill.os.path, "ismount", return_value=False),
            patch.object(drill, "run", run),
        ):
            drill.stop_inner(r, {"image": ["original"]})
        self.assertEqual([c for c in calls if c[0] == "umount"], [("umount", "--", r.DATA)])
        self.assertEqual(
            [c for c in calls if c[0] == "cryptsetup"], [("cryptsetup", "close", r.MAP)]
        )
        self.assertEqual(
            [c for c in calls if c[:2] == ("systemctl", "stop")],
            [("systemctl", "stop", *drill.UNITS)],
        )

    def test_extra_reverse_dependency_blocks_shutdown(self):
        units = "\n".join("Id=" + u for u in drill.UNITS) + "\nBoundBy=unrelated.service"
        with patch.object(drill, "run", return_value=units.encode()):
            with self.assertRaisesRegex(RuntimeError, "unknown unit"):
                drill.stop_scope()

    def test_identity_change_blocks_all_shutdown(self):
        with (
            patch.object(drill, "device", return_value=["changed"]),
            patch.object(drill, "run") as run,
        ):
            with self.assertRaisesRegex(RuntimeError, "identity changed"):
                drill.stop_inner(Mock(), {"image": ["original"]})
            run.assert_not_called()

    def test_active_or_ambiguous_repository_lock_blocks(self):
        for xml in [
            b"<ListBucketResult><Contents/><IsTruncated>false</IsTruncated></ListBucketResult>",
            b"<ListBucketResult><IsTruncated>true</IsTruncated></ListBucketResult>",
            b"<Error/>",
        ]:
            with patch.object(drill, "signed_read", return_value=xml):
                with self.assertRaises(RuntimeError):
                    drill.idle_repository(Mock())
        with patch.object(
            drill,
            "signed_read",
            return_value=b'<ListBucketResult xmlns="s3"><IsTruncated>false</IsTruncated></ListBucketResult>',
        ):
            drill.idle_repository(Mock())


if __name__ == "__main__":
    unittest.main()
