"""Exercise locked admission against a real disposable clone and failed backup.

Only S3 listing, source receipt transport and the source lineage callback are
fixture adapters. No production endpoint or production data is accessed.
"""

import hashlib
import json
import os
import subprocess
import sys
import time
import types
from datetime import datetime, timezone
from pathlib import Path

root = Path(os.environ["GITHUB_WORKSPACE"])
base = root / "playbooks/operations/recovery/longhorn-home"
sys.path[:0] = [str(base / "durable"), str(base / "vaultwarden")]
pilot = types.ModuleType("pilot")


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def matches(expected, actual):
    return all(
        k in actual and (matches(v, actual[k]) if isinstance(v, dict) else v == actual[k])
        for k, v in expected.items()
    )


pilot.require, pilot.matches, pilot.LH, pilot.URL = require, matches, "longhorn-system", ""
sys.modules["pilot"] = pilot
boys = types.ModuleType("boys_operation")

boys.age = lambda value: (
    datetime.now(timezone.utc) - datetime.fromisoformat(value.replace("Z", "+00:00"))
).total_seconds()
sys.modules["boys_operation"] = boys
from retry import stable_identity  # noqa: E402

operation = types.ModuleType("operation")
operation.LH, operation.TARGET, operation.TAG = (
    "longhorn-system",
    "default",
    "soyspray.vip/durable-source",
)
operation.path = lambda kind: "/apis/storage.k8s.io/v1/storageclasses"
operation.stable_identity = stable_identity
sys.modules["operation"] = operation
import mqtt_empty_guard as guard  # noqa: E402


class Api:
    def get(self, kind, name, ns=None):
        args = ["kubectl", "get", kind, name, "-o", "json", "--ignore-not-found"]
        if ns:
            args += ["-n", ns]
        result = subprocess.run(args, text=True, capture_output=True, check=True)
        return json.loads(result.stdout) if result.stdout.strip() else None

    def request(self, method, path):
        assert method == "GET"
        result = subprocess.run(
            ["kubectl", "get", "--raw", path], text=True, capture_output=True, check=True
        )
        return json.loads(result.stdout)


api = Api()
clone = Path(os.environ["RUNNER_TEMP"], "clone-before").read_text().strip()
source = Path(os.environ["RUNNER_TEMP"], "volume-before").read_text().strip()
snapshot = api.get("Snapshot", "fixture-failed", operation.LH)
backup = api.get("Backup", "fixture-failed", operation.LH)
end = time.monotonic() + 240
while True:
    identity = stable_identity(api, clone)
    if identity:
        break
    require(time.monotonic() < end, "Fixture clone topology did not settle")
    time.sleep(5)
fingerprint = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
selected = {"source": source, "point": "fixture-source-point"}


class Op:
    ns, point, labels = (
        "longhorn-proof",
        "fixture-failed",
        {"soyspray.vip/durable-source": "fixture"},
    )
    api = api
    records = {
        "source-point": selected,
        "source-tree": {"clone": clone},
        "backup-intent": {
            "clone": clone,
            "point": point,
            "attempt": "a" * 32,
            "snapshot-uid": snapshot["metadata"]["uid"],
            "topology": fingerprint,
        },
        "backup-object": {"uid": backup["metadata"]["uid"], "attempt": "a" * 32},
        "clone-engine": {"clone": clone, "topology": fingerprint},
    }

    def ticket(self, name):
        return self.records.get(name)

    def pin(self, namespace):
        require(namespace["metadata"]["name"] == self.ns, "namespace mismatch")

    def lineage(self, rec, required):
        require(
            required
            and rec == selected
            and api.get("Snapshot", rec["point"], operation.LH)["status"]["readyToUse"],
            "source snapshot unavailable",
        )

    def volume(self, pvc, name, url):
        pv = api.get("PersistentVolume", pvc["spec"]["volumeName"])
        require(
            pv["spec"]["claimRef"]["uid"] == pvc["metadata"]["uid"]
            and pv["spec"]["storageClassName"] == name
            and not url,
            "binding mismatch",
        )
        return pv["metadata"]["name"]


def listing(handle):
    prefix = guard.receiver_prefix(handle)
    receiver = Path("/srv/longhorn-fixture") / prefix.removeprefix("longhorn/")
    result = subprocess.run(
        ["sudo", "find", "/srv/longhorn-fixture", "-type", "f", "-print0"],
        capture_output=True,
        check=True,
    )
    files = [Path(os.fsdecode(p)) for p in result.stdout.split(b"\0") if p]
    return {
        "Prefix": prefix,
        "IsTruncated": False,
        "KeyCount": sum(receiver in p.parents for p in files),
    }


guard.list_receiver = listing
result = guard.check_locked(Op(), selected)
assert result["failed_uid"] == backup["metadata"]["uid"] and result["clone"] == clone
print("Actual locked admission accepted the native failed clone and empty receiver")
