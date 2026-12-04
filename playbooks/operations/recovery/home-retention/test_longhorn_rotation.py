"""No remote calls. The native reconciler must retain the required points and reject foreign targets."""

import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import longhorn_rotation as worker
import policy


class Disposable:
    role = "mqtt"

    def __init__(self):
        self.ids = [
            policy.Point(str(i), 1800000000 + i * policy.DAY, 1800000008 + i * policy.DAY)
            for i in range(32)
        ]
        self.reads = []

    def records(self):
        return list(self.ids)

    def boundaries(self, points):
        assert all(p in self.ids for p in points)
        self.reads.append([p.key for p in points])

    def expire(self, point):
        self.ids.remove(point)


def test_offline_glassbox_and_real_handler_retention():
    fixture = Disposable()
    now = fixture.ids[-1].checked
    assert worker.run(fixture, "plan", now)["eligible"] == 2 and len(fixture.ids) == 32
    assert worker.run(fixture, "apply", now)["expired"] == 2 and len(fixture.ids) == 30
    assert fixture.reads == [["2", "31"]] * 2


def test_native_refuses_existing_aws_foreign_and_production_targets():
    tag = {
        "soyspray-source": "primary",
        "soyspray-sha256": "a" * 64,
        "soyspray-source-job": "local",
    }
    base = {
        "metadata": {
            "name": "test",
            "namespace": "longhorn-system",
            "resourceVersion": "57",
            "labels": {"backup-target": "seagate-home", "backup-volume": "clone"},
        },
        "status": {"volumeName": "clone", "backupTargetName": "seagate-home", "labels": tag},
        "spec": {"labels": dict(tag), "backupMode": "incremental", "snapshotName": "test"},
    }

    def validate(b):
        return worker.identity(
            b,
            "primary",
            "clone",
            {"backup-target": "seagate-home"},
            {"soyspray-source-job": "local"},
        )

    assert validate(base) == "test"
    for section, key, value in [
        ("status", "backupTargetName", "default"),
        ("status", "volumeName", "primary"),
        ("metadata", "deletionTimestamp", "today"),
        ("spec", "labels", {}),
    ]:
        b = copy.deepcopy(base)
        b[section][key] = value
        with pytest.raises(policy.Refused):
            validate(b)
