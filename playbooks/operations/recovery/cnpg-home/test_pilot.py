import gzip
import hashlib
import json
import os
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import ram
from pilot import (
    Pilot,
    denied,
    existing_scratch,
    historical_history_receipt,
    local_region,
    metadata_tail,
    receiver_preflight,
    sealed_target,
    signed_request,
    valid_history,
    validate_segment,
)


class PilotSafety(unittest.TestCase):
    def setUp(self):
        self.pilot = Pilot("authentik", "test")
        self.pilot.spec = {"imageName": "postgres", "postgresql": {}}
        self.pilot.certs = {"replicationTLSSecret": "replication", "serverCASecret": "ca"}
        self.pilot.scratch = 5

    def test_local_region_accepts_only_the_two_receiver_shapes(self):
        for name in ("", "us-east-1", "ap-southeast-2"):
            leaf = f"<LocationConstraint>{name}</LocationConstraint>"
            for xml in (leaf, f"<CreateBucketConfiguration>{leaf}</CreateBucketConfiguration>"):
                self.assertEqual(local_region(xml), name != "ap-southeast-2")
        self.assertFalse(local_region("<Error><LocationConstraint/></Error>"))
        self.assertFalse(local_region("<CreateBucketConfiguration/>"))

    def test_idle_tail_requires_every_decoded_byte_and_only_known_maintenance(self):
        boundary = 0x1000000
        observed = [(boundary + 40, 50, "metadata")]
        self.assertTrue(metadata_tail(observed, boundary, boundary + 96))
        self.assertFalse(metadata_tail(observed, boundary, boundary + 104))
        self.assertFalse(metadata_tail([(boundary + 48, 50, "metadata")], boundary, boundary + 104))
        self.assertFalse(metadata_tail([(boundary + 40, 50, "other")], boundary, boundary + 96))
        self.assertFalse(metadata_tail([], boundary, boundary + 40))

    def test_post_base_record_must_be_complete_in_sealed_timeline(self):
        with patch(
            "pilot.wal_records",
            return_value=[(96, 48, "metadata"), (152, 114, "metadata"), (272, 24, "other")],
        ):
            self.assertEqual(
                sealed_target("ns", "pod", "0/60", "000000070000000000000000", 7, 2**24), "0/98"
            )
            self.assertIsNone(
                sealed_target("ns", "pod", "0/60", "000000080000000000000000", 7, 2**24)
            )
        with patch("pilot.wal_records", return_value=[(96, 48, "metadata")]):
            self.assertIsNone(
                sealed_target("ns", "pod", "0/60", "000000070000000000000000", 7, 2**24)
            )

    def test_head_discards_entity_headers_without_capping_advertised_size(self):
        with patch(
            "pilot.subprocess.run", return_value=SimpleNamespace(returncode=0, stdout=b"\n200")
        ) as run:
            self.assertEqual(
                signed_request(
                    ("user", "scoped", "us-east-1"),
                    "/ca",
                    self.pilot.endpoint,
                    "bucket/wal.gz",
                    "--head",
                ),
                ("", "200"),
            )
        args = run.call_args.args[0]
        self.assertNotIn("--max-filesize", args)
        self.assertEqual(args[args.index("--output") + 1], "/dev/null")

    def test_conditional_put_keeps_wal_in_ram_and_credentials_off_command_line(self):
        def run(args, *, input, capture_output, pass_fds, timeout):
            self.assertIn("If-None-Match: *", args)
            self.assertNotIn("scoped-password", " ".join(args))
            self.assertIn(b"scoped-password", input)
            self.assertEqual(os.read(pass_fds[0], 6), b"sample")
            return SimpleNamespace(returncode=0, stdout=b"\n412")

        with patch("pilot.subprocess.run", side_effect=run):
            self.assertEqual(
                signed_request(
                    ("user", "scoped-password", "us-east-1"),
                    "/ca",
                    self.pilot.endpoint,
                    "bucket/path",
                    payload=b"sample",
                ),
                ("", "412"),
            )

    def test_wal_validation_matches_postgres_origin_and_all_raw_bytes(self):
        size = 16 * 1024**2
        header = struct.pack("<HHIQI4xQII", 0xD118, 2, 7, size, 0, 1234, size, 8192)
        raw = header + bytes(size - len(header))
        compressed = gzip.compress(raw)
        sha = hashlib.sha256(raw).hexdigest()
        validate_segment(compressed, "1234", 7, size, size, sha)
        with self.assertRaisesRegex(RuntimeError, "header"):
            validate_segment(compressed, "1235", 7, size, size, sha)
        with self.assertRaisesRegex(RuntimeError, "hash"):
            validate_segment(compressed, "1234", 7, size, size, "0" * 64)

    def test_missing_interior_wal_prevents_automatic_repair(self):
        first, last = "000000070000000000000000", "000000070000000000000001"
        catalog = (
            {
                "begin_wal": first,
                "end_wal": last,
                "begin_xlog": "0/28",
                "xlog_segment_size": "16777216",
                "end_xlog": "0/1000028",
            },
            "bucket/run/",
            7,
            2**24,
        )
        with (
            patch.object(self.pilot, "archive_catalog", return_value=catalog),
            patch.object(self.pilot, "timeline_history"),
            patch.object(self.pilot, "archive_signing", return_value=([], "/ca")),
            patch("pilot.signed_request", side_effect=[("", "200"), ("", "404")]),
            patch("pilot.sql") as sql,
        ):
            with self.assertRaisesRegex(RuntimeError, "Required local WAL missing"):
                self.pilot.base_coverage("20261203T023155", repair=True)
            sql.assert_not_called()

    def test_history_receipt_rejects_unprotected_or_mismatched_evidence(self):
        base = "20261203T041048"
        name = "00000007.history"
        receipt = {
            "system": "1234",
            "base": base,
            "timeline": 7,
            "history": name,
            "readback_verified_at": 1,
            "sha256": "a" * 64,
        }
        original_open, original_fstat = os.open, os.fstat
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root)
            path = directory / f"home-immich-{base}-history.json"
            path.write_text(json.dumps(receipt))
            os.chmod(path, 0o600)

            def open_redirect(path_arg, flags, *args, **kwargs):
                if path_arg == "/var/lib/soyspray-cnpg-home":
                    path_arg = root
                return original_open(path_arg, flags, *args, **kwargs)

            def root_owned(fd):
                info = original_fstat(fd)
                return SimpleNamespace(
                    st_uid=0, st_mode=info.st_mode, st_nlink=info.st_nlink, st_size=info.st_size
                )

            with (
                patch("pilot.os.open", side_effect=open_redirect),
                patch("pilot.os.fstat", side_effect=root_owned),
            ):
                args = ("home-immich", base, "1234", 7, name)
                self.assertEqual(historical_history_receipt(*args), "a" * 64)
                os.chmod(path, 0o644)
                with self.assertRaisesRegex(RuntimeError, "Unprotected history receipt"):
                    historical_history_receipt(*args)
                os.chmod(path, 0o600)
                for key, bad in (
                    ("system", "other"),
                    ("base", "20261203T094700"),
                    ("timeline", 8),
                    ("history", "00000008.history"),
                    ("sha256", "bad"),
                    ("readback_verified_at", 0),
                ):
                    path.write_text(json.dumps({**receipt, key: bad}))
                    with (
                        self.subTest(key=key),
                        self.assertRaisesRegex(RuntimeError, "identity mismatch"),
                    ):
                        historical_history_receipt(*args)
                path.unlink()
                path.symlink_to("missing")
                with self.assertRaises(OSError):
                    historical_history_receipt(*args)
                path.unlink()
                os.chmod(directory, 0o755)
                with self.assertRaisesRegex(RuntimeError, "Unprotected history receipt directory"):
                    historical_history_receipt(*args)

    def test_historical_history_requires_verified_archive_and_never_bypasses_repair_guard(self):
        base = "20261203T041048"
        raw = b"1\t0/10\torigin\n"
        catalog = ({"begin_xlog": "0/20"}, "archive/", 7, 2**24)
        self.pilot.system = "1234"
        self.pilot.primary = "primary"
        pod = {
            "spec": {
                "containers": [
                    {"name": "plugin-barman-cloud", "image": __import__("pilot").BARMAN_IMAGE}
                ]
            }
        }
        with (
            patch.object(self.pilot, "archive_catalog", return_value=catalog),
            patch.object(self.pilot, "archive_signing", return_value=([], "/ca")),
            patch("pilot.signed_request", return_value=(gzip.compress(raw), "200")),
            patch("pilot.get", return_value=pod),
            patch("pilot.sql", return_value="1234|000000080000000000000001"),
            patch(
                "pilot.historical_history_receipt", return_value=hashlib.sha256(raw).hexdigest()
            ) as receipt,
            patch("pilot.kube") as kube,
        ):
            self.pilot.timeline_history(base, historical=True)
            receipt.assert_called_once_with(self.pilot.server, base, "1234", 7, "00000007.history")
            kube.assert_not_called()
            receipt.return_value = "0" * 64
            with self.assertRaisesRegex(RuntimeError, "differs from prior"):
                self.pilot.timeline_history(base, historical=True)
            with self.assertRaisesRegex(RuntimeError, "original active timeline"):
                self.pilot.timeline_history(base, historical=True, repair=True)

    def test_history_binds_all_ancestors_before_base_without_echoing_reason(self):
        text = b"1\t0/10\tfirst\n4\t0/20\tsecond\n"
        self.assertEqual(valid_history(gzip.compress(text), 7, 32), text)
        for invalid in (
            b"2 0/10 bad",
            b"1 0/10 a\n1 0/20 b",
            b"1 0/21 ahead",
            b"1 0/10 a\n7 0/20 bad",
        ):
            with self.assertRaises(RuntimeError):
                valid_history(gzip.compress(invalid), 7, 32)

    def test_restore_scratch_includes_base_and_replay_but_not_primary_wal_spool(self):
        catalog = {"cluster_size": "187942144", "begin_wal": "0000001C00000076000000AB"}
        self.assertEqual(existing_scratch(catalog, 190119936, "76/AC08BA90", 2**24, 6), 3)
        self.assertEqual(
            existing_scratch(
                {**catalog, "cluster_size": "None"}, 190119936, "76/AC08BA90", 2**24, 6
            ),
            6,
        )
        self.assertGreater(
            existing_scratch(
                {**catalog, "cluster_size": str(4 * 2**30)}, 190119936, "76/AC08BA90", 2**24, 6
            ),
            4,
        )

    def test_memory_pv_prebinds_one_claim_on_only_node_one(self):
        self.pilot.ram_token = "af" * 16
        m = self.pilot.ram_manifest()
        self.assertEqual(
            m["spec"]["claimRef"], {"namespace": self.pilot.drill, "name": "pitr-test-1"}
        )
        self.assertEqual(
            m["spec"]["local"]["path"], "/run/soyspray-cnpg-ram-slot/data-" + "af" * 16
        )
        self.assertEqual(
            m["spec"]["nodeAffinity"]["required"]["nodeSelectorTerms"][0]["matchExpressions"][0][
                "values"
            ],
            ["node-1"],
        )
        self.pilot.scratch_node = "node-1"
        self.pilot.scratch = 4
        with self.assertRaisesRegex(RuntimeError, "3Gi"):
            self.pilot.ram_capacity()

    def test_interrupted_or_foreign_ram_slot_cannot_be_reclaimed(self):
        first, second = "a1" * 16, "b2" * 16
        with (
            tempfile.TemporaryDirectory() as home,
            patch("ram.SLOT", Path(home) / "slot") as slot,
            patch("ram.socket.gethostname", return_value="node-1"),
            patch("ram.check_host"),
        ):
            with (
                patch("sys.argv", ["ram", "prepare", first]),
                patch(
                    "ram.subprocess.run", side_effect=subprocess.CalledProcessError(1, ["mount"])
                ),
            ):
                with self.assertRaises(subprocess.CalledProcessError):
                    ram.main()
            self.assertEqual(list(slot.iterdir()), [])
            with (
                patch("sys.argv", ["ram", "prepare", second]),
                patch("ram.subprocess.run") as mount,
            ):
                with self.assertRaisesRegex(RuntimeError, "occupied"):
                    ram.main()
                mount.assert_not_called()
            with (
                patch("sys.argv", ["ram", "release", second]),
                patch(
                    "ram.mount_fields",
                    return_value=["soyspray-cnpg-" + first, "tmpfs", "nodev,nosuid,noexec"],
                ),
                patch("ram.subprocess.run") as umount,
            ):
                with self.assertRaisesRegex(RuntimeError, "Foreign"):
                    ram.main()
                umount.assert_not_called()
            self.assertTrue(slot.is_dir())

    def test_no_swap_and_memory_guard_before_any_mount(self):
        with (
            patch("ram.socket.gethostname", return_value="node-1"),
            patch(
                "ram.Path.read_text", return_value="SwapTotal: 1 kB\nMemAvailable: 25000000 kB\n"
            ),
            patch("ram.command") as command,
        ):
            with self.assertRaisesRegex(RuntimeError, "no-swap"):
                ram.check_host()
            command.assert_not_called()

    def test_promoted_restart_requires_native_exact_stop_and_real_rows(self):
        state = f"t|{self.pilot.system}|t||0000001D"
        with patch("pilot.sql", side_effect=[state, "28|76/AC08BB40|after|76/AC08BAD0"]):
            result = self.pilot.recovered_sql("pod", "76/AC08BAD0", 28)
            self.assertIsNone(result["reported_replay_lsn"])
            self.assertEqual(result["stop_lsn"], "76/AC08BAD0")
        for first, second in [
            (state, "27|76/AC08BB40|after|76/AC08BAD0"),
            (state, "28|76/AC08BB40|before|76/AC08BAD0"),
            (state, "28|76/AC08BB40|after|76/AC08BB10"),
            (state.replace("|t||", "|f||"), ""),
        ]:
            with patch("pilot.sql", side_effect=[first, second]), self.assertRaises(RuntimeError):
                self.pilot.recovered_sql("pod", "76/AC08BAD0", 28)

    def test_source_and_drill_have_disjoint_routes(self):
        seed = self.pilot.replica_spec()
        restore = self.pilot.restore_spec("20261202T033000", "75/9810392C", 26)
        self.assertEqual(seed["bootstrap"]["pg_basebackup"]["source"], "upstream")
        self.assertNotIn("plugin", seed["externalClusters"][0])
        self.assertTrue(seed["replica"]["enabled"])
        self.assertNotIn("plugins", restore)
        self.assertEqual(restore["bootstrap"]["recovery"]["recoveryTarget"]["targetTLI"], "26")
        self.assertNotIn("connectionParameters", restore["externalClusters"][0])
        self.pilot.create = Mock()
        self.pilot.workspace(self.pilot.drill, self.pilot.restored, False)
        rules = self.pilot.create.call_args_list[0].args[-1]
        self.assertNotIn(5432, [p["port"] for rule in rules["egress"] for p in rule["ports"]])
        config = self.pilot.create.call_args.args[-1]["configuration"]
        self.assertEqual(config["s3Credentials"]["accessKeyId"]["name"], "cnpg-home-reader")
        self.assertEqual(config["destinationPath"], "s3://cnpg-authentik-home/archive/")

    def test_deny_proof_rejects_bad_signature_or_allowed_put(self):
        self.assertFalse(denied(("<Error><Code>SignatureDoesNotMatch</Code></Error>", "403")))
        self.assertFalse(denied(("", "200")))
        self.assertTrue(denied(("<Error><Code>AccessDenied</Code></Error>", "403")))

    def test_current_small_receiver_blocks_before_accessing_credentials(self):
        mount = SimpleNamespace(stdout="/dev/mapper/soyspray-seagate-pilot\n")
        with patch("pilot.subprocess.run", return_value=mount), patch("pilot.get") as get:
            with self.assertRaisesRegex(RuntimeError, "dedicated"):
                receiver_preflight(self.pilot, 999)
        get.assert_not_called()
