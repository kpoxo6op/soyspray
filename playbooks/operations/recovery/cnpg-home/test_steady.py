import json
import unittest
from unittest.mock import Mock, patch

from steady import (
    CLASS,
    CLUSTER,
    SCHEDULE,
    Steady,
    capacity_runway,
    closed_wal_sample,
    record_rpo_sample,
)


class ContinuousArchiveSafety(unittest.TestCase):
    def setUp(self):
        self.worker = Steady("authentik")
        self.worker.scratch = 5
        self.worker.spec = {"imageName": "postgres", "postgresql": {}}
        self.worker.certs = {"replicationTLSSecret": "replication", "serverCASecret": "ca"}

    def test_standby_and_restore_can_be_separated_from_production_ssds(self):
        spec = self.worker.replica_spec()
        self.assertEqual(spec["storage"], {"storageClass": CLASS, "size": "5Gi"})
        self.assertEqual(spec["affinity"]["nodeSelector"]["kubernetes.io/hostname"], "node-2")
        self.assertTrue(spec["replica"]["enabled"])
        self.assertEqual(spec["plugins"][0]["parameters"]["barmanObjectName"], self.worker.replica)
        self.assertNotIn("slot", spec["externalClusters"][0]["connectionParameters"])

    def test_latched_stop_only_targets_owned_home_resources_and_uses_version_tests(self):
        state = {"cluster_uid": "local-uid"}
        local = {
            "metadata": {"uid": "local-uid", "labels": self.worker.labels, "resourceVersion": "42"},
            "spec": {"replica": {"enabled": True}},
        }
        schedule = {
            "metadata": {"labels": self.worker.labels, "resourceVersion": "41"},
            "spec": {"cluster": {"name": self.worker.replica}},
        }
        api = Mock(side_effect=[local, schedule])
        with (
            patch("steady.get", api),
            patch("steady.write_state") as record,
            patch("steady.kube") as patch_api,
        ):
            self.worker.stop(state, "test", alert=False)
            record.assert_called_once()
        self.assertEqual(state["phase"], "paused")
        self.assertEqual(
            [c.args[1:3] for c in patch_api.call_args_list],
            [(CLUSTER, self.worker.replica), (SCHEDULE, self.worker.daily)],
        )
        for call in patch_api.call_args_list:
            self.assertEqual(json.loads(call.args[-1])[0]["path"], "/metadata/resourceVersion")

    def test_only_inaugural_base_can_bootstrap_and_failure_is_not_recorded(self):
        bases = [
            {"backupId": "20261203T000000", "beginWal": "a", "endWal": "b"},
            {"backupId": "20261204T000000", "beginWal": "b", "endWal": "c"},
        ]
        state = {}
        with (
            patch.object(self.worker, "completed_bases", return_value=bases),
            patch.object(
                self.worker, "base_coverage", side_effect=[("a", "b"), RuntimeError("missing")]
            ) as verify,
            patch("steady.write_state"),
        ):
            with self.assertRaisesRegex(RuntimeError, "missing"):
                self.worker.check_base_wal(state, {})
            self.assertEqual([x.kwargs["repair"] for x in verify.call_args_list], [True, False])
            self.assertEqual(
                state["covered_bases_with_history"], {bases[0]["backupId"]: ["a", "b"]}
            )

    def test_observation_gap_resets_rpo_window_even_after_wal_catches_up(self):
        state = {"last_ready": 1000, "rpo_observed_since": 900}
        self.assertEqual(record_rpo_sample(state, 1301, 0, True), 301)
        self.assertEqual(state["last_unobserved_interval"], [1000, 1301])
        self.assertEqual(state["rpo_observed_since"], 1301)
        state["last_ready"] = 1301
        record_rpo_sample(state, 1361, 301, True)
        self.assertNotIn("rpo_observed_since", state)
        record_rpo_sample(state, 1362, 0, False)
        self.assertNotIn("rpo_observed_since", state)

    def test_closed_wal_checks_every_segment_once_and_never_credits_missing_history(self):
        state = {"rpo_observed_since": 80}
        t = "0000001C00000076000000"
        lookup = Mock(return_value=1000)

        def accepted(seg, at):
            return closed_wal_sample(state, t + seg, at, 16 * 1024**2, lookup)

        self.assertFalse(accepted("F0", 1000))
        record_rpo_sample(state, 1010, 0, False)
        self.assertNotIn("rpo_observed_since", state)
        self.assertFalse(accepted("F1", 1300))
        self.assertEqual(state["last_unqualified_closed_wal"]["upper_seconds"], 300)
        lookup.return_value = 1300
        self.assertTrue(accepted("F2", 1599.999))
        self.assertTrue(accepted("F2", 1599.999))
        self.assertEqual(lookup.call_count, 2)
        self.assertFalse(accepted("F4", 1500))
        lookup.return_value = None
        self.assertFalse(accepted("F5", 1600))
        lookup.side_effect = RuntimeError("WAL no longer available")
        self.assertFalse(accepted("F6", 1700))

    def test_capacity_needs_seven_complete_days_and_restarts_after_observation_gap(self):
        state = {}
        start = 1700000000
        usage = capacity_runway(state, start, 2100, 1000, 30, "2023-11-14T22:13:20Z")
        for day in range(1, 8):
            now = start + 86400 * day
            usage["last_sample"] = now - 60
            usage = capacity_runway(state, now, 2100 - day * 100, 1000, 30, "2023-11-14T22:13:20Z")
            if day < 7:
                self.assertIsNone(usage["forecast_days"])
        self.assertEqual(usage["forecast_days"], 4)
        self.assertTrue(usage["warn"])
        self.assertEqual(usage["worst_measured_bytes_per_day"], 100)
        usage = capacity_runway(state, now + 300, 1400, 1000, 30, "2023-11-14T22:13:20Z")
        self.assertEqual(len(usage["days"]), 7)
        self.assertEqual(usage["complete_recent_days"], 0)
        self.assertIsNone(usage["forecast_days"])
        self.assertFalse(usage["warn"])

    def test_size_inventory_rejects_partial_or_cross_prefix_results(self):
        base = "20261203T040912"
        prefix = "archive/home-authentik-continuous/base/" + base + "/"
        xml = (
            "<ListBucketResult><IsTruncated>false</IsTruncated><Contents><Key>"
            + prefix
            + "backup.info</Key><Size>12</Size></Contents>"
            "<Contents><Key>"
            + prefix
            + "data.tar.gz</Key><Size>40</Size></Contents></ListBucketResult>"
        )
        with patch.object(self.worker, "archive_signing", return_value=([], "/ca")):
            with patch("steady.signed_request", return_value=(xml, "200")):
                self.assertEqual(self.worker.base_object_bytes(base), {"bytes": 52, "objects": 2})
            for other in [
                xml.replace("false", "true"),
                xml.replace(prefix + "data.tar.gz", "other/data.tar.gz"),
            ]:
                with (
                    patch("steady.signed_request", return_value=(other, "200")),
                    self.assertRaises(RuntimeError),
                ):
                    self.worker.base_object_bytes(base)

    def test_foreign_standby_cannot_be_hibernated(self):
        wrong = {
            "metadata": {"labels": self.worker.labels, "uid": "foreign"},
            "spec": {"replica": {"enabled": True}},
        }
        with (
            patch("steady.get", side_effect=[wrong]),
            patch("steady.write_state"),
            patch("steady.kube") as api,
        ):
            with self.assertRaisesRegex(RuntimeError, "identity"):
                self.worker.stop({"cluster_uid": "local"}, "guard")
            api.assert_not_called()
