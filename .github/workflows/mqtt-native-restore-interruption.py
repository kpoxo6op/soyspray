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
