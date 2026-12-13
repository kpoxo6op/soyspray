"""Exercise fail-closed restore creation against disposable native objects.

Admission remains a fixture substitute; real Pilot.storage creates the native
StorageClass. This does not prove production lineage or full reconciliation.
"""

import json
import os
import subprocess
import sys
import types
from pathlib import Path

root = Path(os.environ["GITHUB_WORKSPACE"])
sys.path.insert(0, str(root / "playbooks/operations/recovery/longhorn-home"))
sys.path.insert(0, str(root / "playbooks/operations/recovery/longhorn-home/durable"))
# The fixture uses kubectl rather than the production Python client transport.
kubernetes = types.ModuleType("kubernetes")
kubernetes.client = types.ModuleType("kubernetes.client")
kubernetes.config = types.ModuleType("kubernetes.config")
exceptions = types.ModuleType("kubernetes.client.exceptions")
exceptions.ApiException = type("ApiException", (Exception,), {})
sys.modules.update(
    {
        "kubernetes": kubernetes,
        "kubernetes.client": kubernetes.client,
        "kubernetes.client.exceptions": exceptions,
    }
)
import pilot  # noqa: E402
from pilot import Pilot, PilotError  # noqa: E402

operation = types.ModuleType("operation")
operation.HANDLES = set()
operation.LH = "longhorn-system"
operation.MIB = 1048576
operation.TARGET = "default"
operation.space = lambda *args, **kwargs: None
sys.modules["operation"] = operation
import mqtt_empty_guard as guard  # noqa: E402

guard.check_locked = lambda *args, **kwargs: None
url = Path(os.environ["RUNNER_TEMP"], "backup-url").read_text().strip()


class Api:
    def get(self, kind, name, ns=None):
        args = ["kubectl", "get", kind, name, "-o", "json", "--ignore-not-found"]
        if ns:
            args += ["-n", ns]
        result = subprocess.run(args, check=True, capture_output=True, text=True)
        return json.loads(result.stdout) if result.stdout.strip() else None


class Op:
    ns = "longhorn-proof"
    c = {"mib": 1024}
    api = Api()

    def __init__(self):
        self.records = {"mqtt-retry-archive": {"uid": "fixture-backup", "url": url}}
        self.calls = 0

    def ticket(self, name, value=None):
        if value is not None:
            self.records.setdefault(name, value)
        return self.records.get(name)

    storage = Pilot.storage

    def object(self, kind, name, ns, **fields):
        self.calls += 1
        assert kind == "StorageClass" and not ns
        obj = {
            "apiVersion": "storage.k8s.io/v1",
            "kind": kind,
            "metadata": {"name": name},
            **fields,
        }
        subprocess.run(
            ["kubectl", "create", "-f", "-"],
            input=json.dumps(obj),
            text=True,
            check=True,
            capture_output=True,
        )
        raise ConnectionError("simulated interruption after class creation")


op = Op()
try:
    guard.create_retry_restore(op, {})
    raise AssertionError("expected interruption")
except ConnectionError:
    pass
name = op.ns + "-retry-restore"
sc = op.api.get("StorageClass", name)
uid = sc["metadata"]["uid"]
assert sc["parameters"]["fromBackup"] == url
assert sc["parameters"]["numberOfReplicas"] == "1"
for _ in range(2):
    try:
        guard.create_retry_restore(op, {})
        raise AssertionError("interrupted restore must fail closed")
    except PilotError as exc:
        assert "Interrupted restore creation" in str(exc)
assert op.calls == 1 and op.api.get("StorageClass", name)["metadata"]["uid"] == uid
assert op.api.get("PersistentVolumeClaim", name, op.ns) is None
print(
    "Interrupted native StorageClass creation remained intact; two resumes refused another create"
)

# Separately exercise the successful production creation/binding code against
# the native API. Admission is still substituted, so this is not a complete
# guarded reconciliation proof.
pilot.TARGET = "default"
subprocess.run(["kubectl", "create", "namespace", "longhorn-proof-success"], check=True)


class SuccessOp(Op):
    ns = "longhorn-proof-success"
    labels = {"soyspray.vip/fixture": "mqtt-restore"}
    volume = Pilot.volume

    def __init__(self):
        super().__init__()
        self.records["source-tree"] = {
            "clone": Path(os.environ["RUNNER_TEMP"], "volume-before").read_text().strip()
        }

    def object(self, kind, name, ns, **fields):
        self.calls += 1
        obj = {
            "apiVersion": "storage.k8s.io/v1" if kind == "StorageClass" else "v1",
            "kind": kind,
            "metadata": {"name": name, "labels": self.labels},
            **fields,
        }
        if ns:
            obj["metadata"]["namespace"] = ns
        subprocess.run(
            ["kubectl", "create", "-f", "-"],
            input=json.dumps(obj),
            text=True,
            check=True,
            capture_output=True,
        )


success = SuccessOp()
handle = guard.create_retry_restore(success, {})
binding = success.ticket("mqtt-retry-restore-binding")
assert binding["handle"] == handle and binding["backup-uid"] == "fixture-backup"
assert success.calls == 2
assert guard.create_retry_restore(success, {}) == handle and success.calls == 2
print("Native archive-bound restore created, pinned and resumed without new objects")

# Validate the real admission helper against the native class and claim, then
# corrupt only the disposable in-memory receipts. A replaced class or claim,
# or a different archive, must never be accepted as the pinned restore.
sc = success.api.get("StorageClass", success.ns + "-retry-restore")
archive = success.ticket("mqtt-retry-archive")
assert guard.retained_restore_class(success, [sc], archive) == handle
for field in ("class-uid", "claim-uid", "backup-uid"):
    original = binding[field]
    binding[field] = "replaced-identity"
    try:
        guard.retained_restore_class(success, [sc], archive)
        raise AssertionError(f"changed {field} was accepted")
    except PilotError:
        pass
    finally:
        binding[field] = original
try:
    guard.retained_restore_class(success, [sc], {**archive, "url": archive["url"] + "-other"})
    raise AssertionError("changed archive URL was accepted")
except PilotError:
    pass
assert guard.retained_restore_class(success, [sc], archive) == handle
print("Native restore binding rejected replaced identities and archive URL")
