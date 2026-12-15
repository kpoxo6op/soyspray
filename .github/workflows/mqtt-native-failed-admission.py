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


def receiver_files(prefix):
    # Longhorn creates root-owned directories; Path.rglob silently skips
    # unreadable directories on the runner and can falsely report emptiness.
    root_dir = Path("/srv/longhorn-fixture")
    result = subprocess.run(
        ["sudo", "find", str(root_dir), "-type", "f", "-print0"],
        check=True,
        capture_output=True,
    )
    paths = [Path(os.fsdecode(p)) for p in result.stdout.split(b"\0") if p]
    receiver = root_dir / prefix.removeprefix("longhorn/")
    return [p for p in paths if receiver in p.parents], paths


volume = Path(os.environ["RUNNER_TEMP"], "clone-before").read_text().strip()
point, attempt = "fixture-failed", "a" * 32
labels = {
    "backup-target": "default",
    "backup-volume": volume,
    "soyspray.vip/durable-source": "fixture",
}
if len(sys.argv) > 1 and sys.argv[1] == "after-retry":
    backup = kubectl("get", "backup", point, "-o", "json")
    uid = Path(os.environ["RUNNER_TEMP"], "failed-backup-uid").read_text().strip()
    intent = {"clone": volume, "point": point, "attempt": attempt}
    ticket = {"uid": uid, "attempt": attempt}
    assert failed_attempt(backup, intent, ticket, labels)["failed_uid"] == uid
    prefix = receiver_prefix(volume)
    files, paths = receiver_files(prefix)
    if not files:
        raise AssertionError(f"completed retry missing from {prefix}; receiver files: {paths}")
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
files, _ = receiver_files(prefix)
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
