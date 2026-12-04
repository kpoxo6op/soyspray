import pytest
import source_schedule as schedule


def test_member_patch_preserves_aws_and_compares_live_spec(monkeypatch):
    vol = {
        "metadata": {
            "name": "pvc-source",
            "uid": "source",
            "labels": {"recurring-job-group.longhorn.io/critical": "enabled", "other": "retain"},
        },
        "spec": {"backupTargetName": "critical-s3"},
    }

    def api(*args, data):
        assert args[0] == "patch"
        assert data[:3] == [
            {"op": "test", "path": "/metadata/uid", "value": "source"},
            {"op": "test", "path": "/metadata/labels", "value": vol["metadata"]["labels"]},
            {"op": "test", "path": "/spec", "value": vol["spec"]},
        ]
        assert data[3] == {
            "op": "add",
            "path": "/metadata/labels/recurring-job-group.longhorn.io~1seagate-home-src",
            "value": "enabled",
        }
        return {
            **vol,
            "metadata": {
                **vol["metadata"],
                "labels": {
                    **vol["metadata"]["labels"],
                    schedule.group(schedule.HOME_JOB): "enabled",
                },
            },
        }

    monkeypatch.setattr(schedule, "kube", api)
    schedule.member(vol, schedule.HOME_JOB, True)


def test_source_snapshot_slots_include_removed_and_future_aws_work(monkeypatch):
    vol = {
        "metadata": {"name": "pvc-source"},
        "spec": {"snapshotMaxCount": 10},
        "status": {"state": "attached", "robustness": "healthy"},
    }
    st = {
        "currentState": "running",
        "replicaModeMap": {"r1": "RW", "r2": "RW", "r3": "RW"},
        "snapshotMaxCount": 10,
        "snapshots": {"volume-head": {}, **{str(i): {"removed": True} for i in range(6)}},
    }
    monkeypatch.setattr(schedule, "items", lambda *args: [{"status": st}])
    with pytest.raises(RuntimeError, match="Insufficient native snapshot slots"):
        schedule.room(schedule.SOURCES["boys"], vol)


def test_unregistered_job_cannot_join_local_source_group(monkeypatch):
    monkeypatch.setattr(
        schedule,
        "items",
        lambda kind, *args: (
            [{"metadata": {"name": "foreign"}, "spec": {"groups": [schedule.HOME_JOB]}}]
            if kind.startswith("recurring")
            else []
        ),
    )
    with pytest.raises(RuntimeError, match="Group reused"):
        schedule.verify_members(schedule.HOME_JOB, {"pvc-one"})


def test_jellyfin_daily_snapshot_does_not_change_existing_jobs():
    config = schedule.spec("seagate-jf-src")
    assert config["cron"] == "35 4 * * *"
    assert config["task"] == "snapshot-force-create" and config["retain"] == 2
    assert config["groups"] == ["seagate-jf-src"]
    assert schedule.spec("seagate-mqtt-src")["cron"] == "5 16 * * *"
    assert schedule.spec(schedule.HOME_JOB)["cron"] == schedule.SCHEDULE
