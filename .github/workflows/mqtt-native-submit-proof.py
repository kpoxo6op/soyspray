"""Exercise the real retry submission against a disposable Longhorn API."""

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


def matches(expected, actual):
    return all(
        k in actual and (matches(v, actual[k]) if isinstance(v, dict) else v == actual[k])
        for k, v in expected.items()
    )


pilot.require, pilot.matches = require, matches
sys.modules["pilot"] = pilot
operation = types.ModuleType("operation")
operation.LH = "longhorn-system"
sys.modules["operation"] = operation
from mqtt_empty_guard import submit_once  # noqa: E402

volume = Path(os.environ["RUNNER_TEMP"], "clone-before").read_text().strip()
reservation = {
    "point": "fixture-retry",
    "original-point": "fixture-failed",
    "attempt": "a" * 32,
    "clone": volume,
}
labels = {
    "backup-target": "default",
    "backup-volume": volume,
    "soyspray.vip/durable-source": "fixture",
}
store = {
    "soyspray-attempt": "a" * 32,
    "soyspray-clone": volume,
    "soyspray-csi-publisher": "unknown",
    "soyspray-csi-sha256": "b" * 64,
}


class Api:
    lost = False

    def get(self, kind, name, ns):
        p = subprocess.run(
            ["kubectl", "-n", ns, "get", kind, name, "-o", "json", "--ignore-not-found"],
            check=True,
            capture_output=True,
            text=True,
        )
        return json.loads(p.stdout) if p.stdout.strip() else None

    def ensure(self, kind, name, ns, labels, **fields):
        obj = {
            "apiVersion": "longhorn.io/v1beta2",
            "kind": kind,
            "metadata": {"name": name, "namespace": ns, "labels": labels},
            **fields,
        }
        subprocess.run(
            ["kubectl", "create", "-f", "-"],
            input=json.dumps(obj),
            text=True,
            check=True,
            capture_output=True,
        )
        self.lost = True
        raise ConnectionError("simulated lost create response")


class Op:
    api = Api()

    def __init__(self):
        self.records = {}

    def ticket(self, name, value=None):
        if value is not None:
            self.records.setdefault(name, value)
        return self.records.get(name)


op = Op()
# A durable submission marker with no native object is ambiguous.  Exercise
# the real API lookup and ensure the recovery code never creates a second one.
missing = {**reservation, "point": "fixture-missing-retry"}
ambiguous = Op()
ambiguous.ticket(
    "mqtt-retry-submission", {"point": missing["point"], "attempt": missing["attempt"]}
)
try:
    submit_once(ambiguous, missing, labels, store)
    raise AssertionError("missing submitted object must fail closed")
except RuntimeError as exc:
    assert "outcome unresolved" in str(exc)
assert ambiguous.api.get("Backup", missing["point"], operation.LH) is None

try:
    submit_once(op, reservation, labels, store)
    raise AssertionError("expected interrupted response")
except ConnectionError:
    pass
assert op.api.lost and "mqtt-retry-object" not in op.records
first = op.api.get("Backup", reservation["point"], operation.LH)
# An existing object must not be accepted if its pinned UID was replaced.
wrong_uid = Op()
wrong_uid.ticket(
    "mqtt-retry-submission", {"point": reservation["point"], "attempt": reservation["attempt"]}
)
wrong_uid.ticket("mqtt-retry-object", {"uid": "replaced", "attempt": reservation["attempt"]})
try:
    submit_once(wrong_uid, reservation, labels, store)
    raise AssertionError("replaced retry must fail closed")
except RuntimeError as exc:
    assert "UID changed" in str(exc)
resumed = submit_once(op, reservation, labels, store)
assert (
    resumed["metadata"]["uid"] == first["metadata"]["uid"] == op.records["mqtt-retry-object"]["uid"]
)
assert submit_once(op, reservation, labels, store)["metadata"]["uid"] == first["metadata"]["uid"]
print(
    "Native Backup create response lost; two resumes pinned the original UID without another create"
)
