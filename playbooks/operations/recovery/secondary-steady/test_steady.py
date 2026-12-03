import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent


def module(name):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    item = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(item)
    return item


steady = module("steady")
health = module("health")
T = 1781874000
DAY = steady.utc_day(T)


def space(lane):
    cap = steady.SIZES[lane]
    return {
        "time": T,
        "capacity": cap - 10**6,
        "free": cap - 200 * 1024**2,
        "inodes": 120000,
        "free_inodes": 110000,
    }


def completed():
    return {
        "metadata": {
            "uid": "uid-1",
            "resourceVersion": "222",
            "namespace": "media",
            "name": "node-home-pilot",
            "labels": {"soyspray.vip/purpose": "node-home-pilot"},
            "annotations": {steady.FINGERPRINT: "exact"},
        },
        "status": {"succeeded": 1, "conditions": [{"type": "Complete", "status": "True"}]},
    }


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.env = {}
        self.go("now", return_value=T)
        self.pub = self.go("publish")
        self.space = self.go(
            "get_map", side_effect=lambda name, lane: {"data": {"report": json.dumps(space(lane))}}
        )

    def go(self, name, **kwargs):
        target = patch.object(steady, name, **kwargs)
        self.addCleanup(target.stop)
        return target.start()

    def test_reserve_boundaries_and_stale(self):
        for lane in steady.APPS:
            s = space(lane)
            for key, value in (
                ("time", T - 601),
                ("time", T + 1),
                ("capacity", steady.SIZES[lane] * 2),
                ("free_inodes", 2),
                ("free", steady.WORST[lane] + steady.SIZES[lane] // 5 - 1),
            ):
                with self.subTest(lane=lane, key=key), self.assertRaises(steady.Halt):
                    steady.capacity(lane, dict(s, **{key: value}), T)
            steady.capacity(lane, s, T)

    def test_node_full_write_and_reserve_threshold(self):
        sample = dict(space("node"), free=4_670_776_934)
        steady.capacity("node", sample, T)
        with self.assertRaisesRegex(steady.Halt, "receiver byte reserve"):
            steady.capacity("node", dict(sample, free=sample["free"] - 1), T)

    def test_capacity_blocks_writer_completely_and_caps_attempts(self):
        self.space.side_effect = None
        self.space.return_value = {"data": {"report": json.dumps(dict(space("obsidian"), free=10))}}
        writer = self.go("entry")
        for _ in range(3):
            with self.assertRaisesRegex(steady.Halt, "reserve"):
                steady.cycle("obsidian", HERE, self.folder, {})
        with self.assertRaisesRegex(steady.Halt, "exhausted"):
            steady.cycle("obsidian", HERE, self.folder, {})
        writer.assert_not_called()
        self.assertFalse(list(self.folder.glob("receipt*")))

    def test_written_point_retries_reader_and_saves_proof_before_retirement(self):
        self.go("fingerprint", return_value="exact")
        self.go("inspect_job", return_value=completed())
        writer = self.go("entry", return_value={"status": "completed", "snapshot_id": "f" * 64})
        proof = {"point": T, "verified_bytes": 123, "sqlite_tables": 2, "verified_files": 2}
        reader = self.go("check", side_effect=[steady.Halt("failed restore"), proof])

        def retire(ticket):
            saved = json.loads((self.folder / f"receipt-{DAY}.json").read_text())
            self.assertEqual(saved, ticket)
            self.assertEqual(saved["job_uid"], "uid-1")

        retired = self.go("retire", side_effect=retire)
        with self.assertRaisesRegex(steady.Halt, "failed restore"):
            steady.cycle("node", HERE, self.folder, {})
        retired.assert_not_called()
        self.assertFalse(list(self.folder.glob("receipt*")))
        steady.cycle("node", HERE, self.folder, {})
        steady.cycle("node", HERE, self.folder, {})
        self.assertEqual(writer.call_count, 1)
        self.assertEqual(reader.call_count, 2)
        self.assertEqual(retired.call_count, 2)

    def test_retirement_uses_preconditions_and_skips_new_owner(self):
        job = completed()
        self.go("inspect_job", return_value=job)
        api = self.go("kube")
        ticket = {"job_uid": "uid-1", "fingerprint": "exact"}
        steady.retire(ticket)
        self.assertEqual(
            api.call_args.kwargs["data"]["preconditions"],
            {"uid": "uid-1", "resourceVersion": "222"},
        )
        api.reset_mock()
        job["status"]["active"] = 1
        with self.assertRaises(steady.Halt):
            steady.retire(ticket)
        api.assert_not_called()
        job["metadata"]["uid"] = "new-owner"
        steady.retire(ticket)
        api.assert_not_called()

    def test_obsidian_reconciles_lost_write_without_reexporting(self):
        self.go("obsidian_object", side_effect=[None, 321])
        writer = self.go("entry", side_effect=TimeoutError)
        pending = self.folder / "pending.json"
        with self.assertRaises(TimeoutError):
            steady.obsidian_write(HERE, pending, {"run": "daily"}, {})
        ticket = json.loads(pending.read_text())
        self.assertEqual(
            steady.obsidian_write(HERE, pending, ticket, {}),
            {"status": "completed", "archive_bytes": 321},
        )
        writer.assert_called_once()

    def test_preexisting_obsidian_run_and_zero_attachments_fail(self):
        self.go("obsidian_object", return_value=123)
        writer = self.go("entry")
        with self.assertRaisesRegex(steady.Halt, "previously occupied"):
            steady.obsidian_write(HERE, self.folder / "pending", {"run": "old"}, {})
        writer.assert_not_called()
        writer.return_value = {
            "status": "passed",
            "documents": 2,
            "attachment_verified": True,
            "verified_attachment_bytes": 0,
        }
        with self.assertRaisesRegex(steady.Halt, "attachment bytes"):
            steady.check("obsidian", HERE, {"run": "old", "started": T}, {})

    def test_audit_reads_old_receipt_even_without_new_write(self):
        old = {"run": "old", "snapshot": "a" * 64, "started": T - 86400}
        steady.atomic(self.folder / "receipt-20000101.json", old)
        steady.atomic(self.folder / ("receipt-" + DAY + ".json"), {"run": "new"})
        reader = self.go("check", return_value={"point": T - 86400, "verified_files": 2})
        steady.audit("node", HERE, self.folder, {})
        self.assertEqual(reader.call_args.args[2], old)
        steady.audit("node", HERE, self.folder, {})
        reader.assert_called_once()

    def test_monitor_is_fail_closed_without_fresh_proof(self):
        for part, report in (
            ("proof", {"status": "passed", "point": T}),
            ("capacity", {"time": T, "admitted": True}),
            ("audit", {"status": "passed", "checked": T}),
        ):
            dest = self.folder / part
            dest.mkdir()
            (dest / "report").write_text(json.dumps(report))
        health.health(self.folder, T)
        for fail in (
            {"status": "failed", "point": T},
            {"status": "passed", "point": T - 26 * 3600 - 1},
        ):
            (self.folder / "proof" / "report").write_text(json.dumps(fail))
            with self.assertRaises(ValueError):
                health.health(self.folder, T)

    def test_entry_uses_normal_profile_and_filters_private_output(self):
        with patch.object(steady.subprocess, "run") as run:
            run.return_value.returncode = 0
            run.return_value.stdout = b'{"status":"passed"}\n'
            steady.entry(Path("/release"), "obsidian", "daily", {}, read=True)
            command = run.call_args.args[0]
            self.assertIn("restore-check", command)
            self.assertIn("APP=obsidian-offsite-backup", command)
            self.assertIn("PROFILE=home-pilot", command)
            run.return_value.returncode = 2
            run.return_value.stdout = b'{"status":"failed","cause":"private detail"}\n'
            with self.assertRaisesRegex(steady.Halt, "^independent restore failed$"):
                steady.entry(Path("/release"), "obsidian", "daily", {}, read=True)


if __name__ == "__main__":
    unittest.main()
