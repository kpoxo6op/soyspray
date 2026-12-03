from pathlib import Path

import pytest


def test_preflight_reserves_physical_space_and_realistic_stage_duration(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from capacity import GIB, LIMIT, MIB, budget
    from pilot import PilotError

    assert budget(0, 14 * GIB, 15 * GIB, 500 * GIB, 1600 * GIB, 0) == 1536 * 2 * MIB
    assert budget(48, 14 * GIB, 15 * GIB, 500 * GIB, 1600 * GIB, 0) > GIB
    for args in (
        (LIMIT, 14 * GIB, 15 * GIB, 500 * GIB, 1600 * GIB, 0),
        (1, 4 * GIB, 15 * GIB, 500 * GIB, 1600 * GIB, 0),
        (1, 14 * GIB, 15 * GIB, 350 * GIB, 1600 * GIB, 0),
        (1, 14 * GIB, 15 * GIB, 500 * GIB, 1600 * GIB, 32 * MIB),
    ):
        with pytest.raises(PilotError):
            budget(*args)


def test_only_native_boys_shadow_increment_counts_and_import_reduces_free(monkeypatch):
    from unittest.mock import Mock

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    import capacity as cap
    from pilot import URL, PilotError

    api = Mock()
    name = "backup-boys-local-0000000000000002"
    uid, handle = "shadow-uid", "pvc-shadow-uid"
    pvc = {
        "metadata": {"uid": uid, "labels": {"soyspray.vip/stream": "boys-parallel"}},
        "spec": {"volumeName": handle, "storageClassName": cap.SHADOW},
        "status": {"phase": "Bound"},
    }
    pv = {
        "spec": {
            "claimRef": {"uid": uid, "namespace": cap.NAMESPACE, "name": cap.SHADOW},
            "csi": {"driver": "driver.longhorn.io", "volumeHandle": handle},
        }
    }
    backup = {
        "metadata": {"uid": "backup-2"},
        "status": {
            "state": "Completed",
            "progress": 100,
            "volumeName": handle,
            "backupTargetName": cap.TARGET,
            "labels": {"soyspray-source": cap.BOYS_SOURCE},
            "url": URL + "?backup=" + name + "&volume=" + handle,
            "newlyUploadDataSize": "97000",
            "reUploadedDataSize": "3000",
        },
    }
    objects = {
        ("PersistentVolumeClaim", cap.SHADOW, cap.NAMESPACE): pvc,
        ("PersistentVolume", handle): pv,
        ("Backup", name, cap.LH): backup,
    }
    api.get.side_effect = lambda *args: objects[args]
    history = [
        ("a", "base", "backup-1", handle),
        ("b", name, "backup-2", handle),
        ("c", "backup-from-another-shadow", "other", "foreign-volume"),
    ]
    assert cap.peak_bytes(api, history) == (100_000, 1)
    before = 14 * cap.GIB
    after = before - 100 * cap.MIB
    prior_forecast = cap.budget(2, before, 15 * cap.GIB, 500 * cap.GIB, 1600 * cap.GIB, 100_000)
    assert (
        cap.budget(2, after, 15 * cap.GIB, 500 * cap.GIB, 1600 * cap.GIB, 100_000) == prior_forecast
    )
    with pytest.raises(PilotError, match="receiver room"):
        cap.budget(2, 4 * cap.GIB, 15 * cap.GIB, 500 * cap.GIB, 1600 * cap.GIB, 100_000)
    backup["status"]["labels"]["soyspray-source"] = "foreign"
    with pytest.raises(PilotError, match="completed native Boys point"):
        cap.peak_bytes(api, history)
    backup["status"]["labels"]["soyspray-source"] = cap.BOYS_SOURCE
    backup["status"].pop("reUploadedDataSize")
    with pytest.raises(PilotError, match="transfer accounting"):
        cap.peak_bytes(api, history)
