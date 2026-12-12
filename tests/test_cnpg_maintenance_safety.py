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
