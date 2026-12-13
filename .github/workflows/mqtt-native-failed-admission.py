"""Check failed-backup admission against an isolated native Longhorn failure.

The receiver is this hosted runner's disposable NFS directory, not production
S3. The rest of the guarded reconciliation is not exercised by this check.
"""

import json
import os
import subprocess
import sys
import time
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
from mqtt_empty_guard import admit, failed_attempt, receiver_prefix  # noqa: E402


def kubectl(*args, data=None):
    p = subprocess.run(
        ["kubectl", "-n", "longhorn-system", *args],
        input=json.dumps(data) if data is not None else None,
        text=True,
        capture_output=True,
        check=True,
    )
    return json.loads(p.stdout) if p.stdout.strip() and data is None else None


volume = Path(os.environ["RUNNER_TEMP"], "volume-before").read_text().strip()
point, attempt = "fixture-failed", "a" * 32
labels = {"backup-target": "default", "backup-volume": volume}
if len(sys.argv) > 1 and sys.argv[1] == "after-retry":
    backup = kubectl("get", "backup", point, "-o", "json")
    uid = Path(os.environ["RUNNER_TEMP"], "failed-backup-uid").read_text().strip()
    intent = {"clone": volume, "point": point, "attempt": attempt}
    ticket = {"uid": uid, "attempt": attempt}
    assert failed_attempt(backup, intent, ticket, labels)["failed_uid"] == uid
    prefix = receiver_prefix(volume)
    receiver = Path("/srv/longhorn-fixture") / prefix.removeprefix("longhorn/")
    files = [p for p in receiver.rglob("*") if p.is_file()] if receiver.exists() else []
    if not files:
        root_dir = Path("/srv/longhorn-fixture")
        paths = [str(p.relative_to(root_dir)) for p in root_dir.rglob("*") if p.is_file()]
        raise AssertionError(f"completed retry missing from {receiver}; receiver files: {paths}")
    listing = {"Prefix": prefix, "IsTruncated": False, "KeyCount": len(files)}
    try:
        admit(backup, intent, ticket, labels, listing)
        raise AssertionError("populated receiver admitted a second initial submission")
    except RuntimeError as exc:
        assert "Receiver prefix" in str(exc)
    print("Original failed UID retained; populated receiver rejects initial admission")
    sys.exit(0)
kubectl(
    "create",
    "-f",
    "-",
    data={
        "apiVersion": "longhorn.io/v1beta2",
        "kind": "Snapshot",
        "metadata": {"name": point},
        "spec": {"volume": volume, "createSnapshot": True},
    },
)
deadline = time.monotonic() + 300
while not kubectl("get", "snapshot", point, "-o", "json").get("status", {}).get("readyToUse"):
    require(time.monotonic() < deadline, "synthetic snapshot did not become ready")
    time.sleep(5)
kubectl(
    "create",
    "-f",
    "-",
    data={
        "apiVersion": "longhorn.io/v1beta2",
        "kind": "Backup",
        "metadata": {"name": point, "labels": labels},
        "spec": {
            "snapshotName": point,
            "backupMode": "incremental",
            "labels": {
                "soyspray-attempt": attempt,
                "soyspray-clone": volume,
                "soyspray-csi-publisher": "",
            },
        },
    },
)
deadline = time.monotonic() + 300
while True:
    backup = kubectl("get", "backup", point, "-o", "json")
    state = backup.get("status", {}).get("state")
    if state in ("Error", "Completed"):
        break
    require(time.monotonic() < deadline, "synthetic backup did not terminate")
    time.sleep(5)

prefix = receiver_prefix(volume)
# The target is an NFS filesystem, so enumerate the complete exact prefix.
receiver = Path("/srv/longhorn-fixture") / prefix.removeprefix("longhorn/")
files = [p for p in receiver.rglob("*") if p.is_file()] if receiver.exists() else []
listing = {"Prefix": prefix, "IsTruncated": False, "KeyCount": len(files)}
intent = {"clone": volume, "point": point, "attempt": attempt}
ticket = {"uid": backup["metadata"]["uid"], "attempt": attempt}
Path(os.environ["RUNNER_TEMP"], "failed-backup-uid").write_text(ticket["uid"])
result = admit(backup, intent, ticket, labels, listing)
assert result["failed_uid"] == ticket["uid"]
try:
    admit(
        backup,
        intent,
        ticket,
        labels,
        {**listing, "KeyCount": 1, "Contents": [{"Key": prefix + "unexpected"}]},
    )
    raise AssertionError("nonempty receiver was admitted")
except RuntimeError as exc:
    assert "Receiver prefix" in str(exc)
print("Native invalid-label failure and empty receiver admitted; unexpected object rejected")
