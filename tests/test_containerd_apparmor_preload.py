"""Protect the narrow, enforced containerd AppArmor preload."""

import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "playbooks/operations/nodes/containerd-apparmor-preload.py"
BASELINE = ROOT / "playbooks/operations/nodes/containerd-235-baseline.profile"
SPEC = importlib.util.spec_from_file_location("containerd_apparmor_preload", SOURCE)
preload = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(preload)


class AppArmorPreloadTests(unittest.TestCase):
    def test_only_two_upstream_peer_rules_are_added_to_exact_baseline(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            original = BASELINE.read_bytes()
            (root / "baseline.profile").write_bytes(original)
            with (
                patch.object(preload, "ROOT", root),
                patch.object(preload, "compile_policy", side_effect=lambda b: b),
            ):
                before, after, patched = preload.policies()
        signal = b"\n  signal (send,receive) peer=cri-containerd.apparmor.d//&unconfined,"
        ptrace = (
            b"\n  ptrace (trace,tracedby,read,readby) peer=cri-containerd.apparmor.d//&unconfined,"
        )
        self.assertEqual(before, original)
        self.assertEqual(after, patched)
        self.assertEqual(patched.count(signal), 1)
        self.assertEqual(patched.count(ptrace), 1)
        self.assertEqual(patched.replace(signal, b"").replace(ptrace, b""), original)

    def test_unknown_loaded_policy_is_never_replaced(self):
        with (
            patch.object(preload, "loaded", return_value=b"unknown"),
            patch.object(preload, "cmd") as parser,
            self.assertRaisesRegex(RuntimeError, "differs from pinned"),
        ):
            preload.enforce(b"baseline", b"patched", b"source")
        parser.assert_not_called()


if __name__ == "__main__":
    unittest.main()
