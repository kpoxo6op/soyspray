"""Safety contracts for the incident-specific CNPG maintenance operation."""

import importlib.util
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

PATH = Path(__file__).resolve().parents[1] / "playbooks/operations/nodes/cnpg-maintenance.py"
SPEC = importlib.util.spec_from_file_location("cnpg_maintenance", PATH)
maintenance = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(maintenance)


class MaintenanceSafetyTests(unittest.TestCase):
    def test_synchronous_replicas_catch_one_fixed_flushed_watermark(self):
        def pod(name, node):
            return {
                "metadata": {
                    "name": name,
                    "uid": "uid-" + name,
                    "labels": {"cnpg.io/podRole": "instance"},
                },
                "spec": {"nodeName": node},
                "status": {"conditions": [{"type": "Ready", "status": "True"}]},
            }

        pods = {
            p["metadata"]["name"]: p
            for p in (pod("primary", "node-0"), pod("s1", "node-1"), pod("s2", "node-2"))
        }
        cluster = {
            "metadata": {"uid": "cluster"},
            "status": {"currentPrimary": "primary", "targetPrimary": "primary"},
        }
        queries = []

        def fake_sql(ns, primary, query):
            queries.append(query)
            if "pg_current_wal_flush_lsn" in query:
                return "80/1234"
            if "pg_wal_lsn_diff" in query:
                if sum("pg_wal_lsn_diff" in q for q in queries) == 1:
                    return "s1|streaming|quorum|-20\ns2|streaming|quorum|-5"
                return "s1|streaming|quorum|0\ns2|streaming|quorum|16"
            return "f|system"

        def fake_get(ns, kind, *args):
            return {"items": list(pods.values())} if kind == "pods" else cluster

        with (
            patch.object(maintenance, "sql", side_effect=fake_sql),
            patch.object(maintenance, "get", side_effect=fake_get),
            patch.object(maintenance.time, "monotonic", return_value=0),
            patch.object(maintenance.time, "sleep"),
        ):
            self.assertEqual(
                maintenance.confirmed_replay(
                    "authentik", "db", "cluster", "system", "primary", pods
                ),
                "80/1234",
            )
        replay_queries = [q for q in queries if "pg_wal_lsn_diff" in q]
        self.assertEqual(len(replay_queries), 2)
        self.assertTrue(all("'80/1234'::pg_lsn" in q for q in replay_queries))

    def test_async_replica_cannot_satisfy_the_watermark(self):
        cluster = {
            "metadata": {"uid": "cluster"},
            "status": {"currentPrimary": "primary", "targetPrimary": "primary"},
        }
        with (
            patch.object(
                maintenance,
                "sql",
                side_effect=["80/1234", "s1|streaming|async|0\ns2|streaming|quorum|0"],
            ),
            patch.object(maintenance, "get", return_value=cluster),
            patch.object(maintenance.time, "monotonic", side_effect=[0, 21]),
            self.assertRaisesRegex(RuntimeError, "did not reach"),
        ):
            maintenance.confirmed_replay(
                "authentik",
                "db",
                "cluster",
                "system",
                "primary",
                {"primary": {}, "s1": {}, "s2": {}},
            )

    def test_expired_receipt_cannot_authorize_a_drain(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            (state / "node1-cnpg-ready").write_text(
                json.dumps({"target": "node-1", "time": time.time() - 601})
            )
            with (
                patch.object(maintenance, "STATE", state),
                patch.object(maintenance, "gates") as gates,
                patch.object(sys, "argv", ["script", "check", "node-1"]),
                self.assertRaisesRegex(RuntimeError, "stale"),
            ):
                maintenance.run()
            gates.assert_not_called()

    def test_changed_cluster_version_blocks_promotion(self):
        item = {
            "namespace": "authentik",
            "cluster": "authentik-postgresql",
            "uid": "cluster-uid",
            "resourceVersion": "17",
            "primary": "old",
            "preferred": "new",
        }
        changed = {
            "metadata": {"uid": "cluster-uid", "resourceVersion": "18"},
            "status": {"currentPrimary": "old", "targetPrimary": "old"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            with (
                patch.object(maintenance, "STATE", state),
                patch.object(maintenance, "LOCK", state / "lock"),
                patch.object(maintenance, "verify_plugin_binary"),
                patch.object(maintenance, "gates", return_value={"clusters": [item]}),
                patch.object(maintenance, "get", return_value=changed),
                patch.object(maintenance, "command") as promote,
                patch.object(sys, "argv", ["script", "apply", "node-1"]),
                self.assertRaisesRegex(RuntimeError, "changed after preflight"),
            ):
                maintenance.run()
            promote.assert_not_called()
            self.assertFalse((state / "node1-authentik-cnpg-promotion-issued").exists())

    def test_uncertain_promotion_is_not_issued_twice(self):
        item = {
            "namespace": "authentik",
            "cluster": "authentik-postgresql",
            "uid": "cluster-uid",
            "resourceVersion": "17",
            "primary": "old",
            "preferred": "new",
        }
        live = {
            "metadata": {"uid": "cluster-uid", "resourceVersion": "17"},
            "status": {"currentPrimary": "old", "targetPrimary": "old"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            with (
                patch.object(maintenance, "STATE", state),
                patch.object(maintenance, "LOCK", state / "lock"),
                patch.object(maintenance, "verify_plugin_binary"),
                patch.object(maintenance, "gates", return_value={"clusters": [item]}),
                patch.object(maintenance, "get", return_value=live),
                patch.object(
                    maintenance,
                    "command",
                    side_effect=subprocess.TimeoutExpired("promote", 90),
                ) as promote,
                patch.object(sys, "argv", ["script", "apply", "node-1"]),
            ):
                with self.assertRaises(subprocess.TimeoutExpired):
                    maintenance.run()
                self.assertTrue((state / "node1-authentik-cnpg-promotion-issued").is_file())
                with self.assertRaises(FileExistsError):
                    maintenance.run()
                self.assertEqual(promote.call_count, 1)


if __name__ == "__main__":
    unittest.main()
