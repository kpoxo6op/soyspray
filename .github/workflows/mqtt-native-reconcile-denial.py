"""Exercise the actual reconciliation entry point against a missing native namespace."""

import json
import os
import subprocess
import sys
import types
from pathlib import Path

root = Path(os.environ["GITHUB_WORKSPACE"])
sys.path.insert(0, str(root / "playbooks/operations/recovery/longhorn-home/durable"))
pilot = types.ModuleType("pilot")


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


pilot.require = require
pilot.matches = lambda expected, actual: expected == actual
sys.modules["pilot"] = pilot
operation = types.ModuleType("operation")
operation.LH = "longhorn-system"
operation.TAG = "fixture"
operation.TARGET = "default"
operation.path = lambda kind: kind
operation.stable_identity = lambda *args: None
operation.space_for_receiver = lambda *args: None
operation.MIB = 1048576
operation.legacy_reader = lambda *args: None
operation.reader_spec = lambda *args: None
sys.modules["operation"] = operation
from mqtt_empty_guard import reconcile_empty  # noqa: E402


def get(kind, name, ns=None):
    command = ["kubectl", "get", kind, name, "-o", "json", "--ignore-not-found"]
    if ns:
        command += ["-n", ns]
    result = subprocess.run(command, check=True, capture_output=True, text=True)
    return json.loads(result.stdout) if result.stdout.strip() else None


class Op:
    ns = "missing-reconcile-proof"
    api = types.SimpleNamespace(get=get)

    def ticket(self, name, value=None):
        assert value is None, "denied reconciliation must not write receipts"
        return {"source": "fixture"} if name == "source-point" else None


def backups():
    result = subprocess.run(
        ["kubectl", "-n", "longhorn-system", "get", "backups", "-o", "json"],
        check=True,
        capture_output=True,
        text=True,
    )
    return {
        (b["metadata"]["name"], b["metadata"]["uid"]) for b in json.loads(result.stdout)["items"]
    }


before = backups()
try:
    reconcile_empty(Op())
    raise AssertionError("missing source namespace was accepted")
except RuntimeError as exc:
    assert "Original proof namespace absent" in str(exc)
assert backups() == before
print("Actual reconciliation refused missing native namespace without creating a backup")


class ChangedSource(Op):
    """A source receipt changing after selection must stop before submission."""

    ns = "longhorn-proof"

    def __init__(self):
        self.reads = 0

    def pin(self, namespace):
        assert namespace["metadata"]["name"] == self.ns

    def ticket(self, name, value=None):
        assert value is None, "changed source must not write receipts"
        if name == "source-point":
            self.reads += 1
            return {"source": "first" if self.reads == 1 else "changed"}
        return None


before = backups()
try:
    reconcile_empty(ChangedSource())
    raise AssertionError("changed source was accepted")
except RuntimeError as exc:
    assert "Active source record changed" in str(exc)
assert backups() == before
print("Actual reconciliation refused a changed source without creating a backup")


class ChangedSnapshot(ChangedSource):
    """Reject a replaced scratch snapshot using the native snapshot API."""

    point = "fixture-failed"

    def __init__(self):
        super().__init__()
        self.labels = {}

    def lineage(self, rec, require_point):
        assert require_point

    def ticket(self, name, value=None):
        assert value is None, "changed snapshot must not write receipts"
        clone = Path(os.environ["RUNNER_TEMP"], "volume-before").read_text().strip()
        records = {
            "source-point": {"source": "fixture"},
            "source-tree": {"clone": clone},
            "backup-intent": {"clone": clone, "snapshot-uid": "replaced-uid"},
            "backup-object": {"uid": "fixture"},
            "clone-engine": {"clone": clone},
        }
        return records.get(name)


snapshot = get("Snapshot", "fixture-failed", "longhorn-system")
assert snapshot and snapshot["metadata"]["uid"] != "replaced-uid"
before = backups()
try:
    reconcile_empty(ChangedSnapshot())
    raise AssertionError("replaced snapshot was accepted")
except RuntimeError as exc:
    assert "scratch snapshot changed" in str(exc)
assert backups() == before
print("Actual reconciliation rejected a replaced snapshot UID without creating a backup")
