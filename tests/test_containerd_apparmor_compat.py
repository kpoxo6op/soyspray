"""Safety checks for the temporary containerd AppArmor boot hook."""

import importlib.util
import io
import runpy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

PATH = (
    Path(__file__).resolve().parents[1] / "playbooks/operations/nodes/containerd-apparmor-compat.py"
)
SPEC = importlib.util.spec_from_file_location("containerd_apparmor_compat", PATH)
compat = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(compat)


class AppArmorHookTests(unittest.TestCase):
    def test_hook_install_rejects_joined_upgrade_target_before_writes(self):
        with (
            patch.object(compat, "write_owned") as write_owned,
            patch.object(compat, "cmd") as cmd,
            self.assertRaisesRegex(RuntimeError, "removed before installing"),
        ):
            compat.install_hook("node-1", "false")
        write_owned.assert_not_called()
        cmd.assert_not_called()

    def test_boot_hook_failure_does_not_stop_containerd(self):
        error = io.StringIO()
        with (
            patch.object(sys, "argv", [str(PATH), "boot"]),
            patch("os.geteuid", return_value=1000),
            patch.object(sys, "stderr", error),
            self.assertRaises(SystemExit) as result,
        ):
            runpy.run_path(str(PATH), run_name="__main__")
        self.assertEqual(result.exception.code, 0)
        self.assertIn("did not apply", error.getvalue())


if __name__ == "__main__":
    unittest.main()
