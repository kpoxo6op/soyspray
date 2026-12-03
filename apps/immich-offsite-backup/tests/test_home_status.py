import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml

MANIFESTS = Path(__file__).resolve().parents[1] / "manifests"


@pytest.fixture(scope="module")
def jobs():
    result = subprocess.check_output(["kubectl", "kustomize", str(MANIFESTS)], text=True)
    return {
        o["metadata"]["name"]: o["spec"]
        for o in yaml.safe_load_all(result)
        if o["kind"] == "CronJob"
    }


def test_status_probes_only_see_their_node_aggregate(jobs):
    home = jobs["immich-paired-backup-home"]
    assert jobs["immich-paired-backup"]["suspend"] is False
    for name, node, path in [
        ("feed", "node-0", "/var/lib/soyspray-home-feed/published.json"),
        ("restore", "node-1", "/var/lib/soyspray-home-executor-public/restore-status.json"),
    ]:
        spec = jobs[f"immich-home-{name}-status"]
        assert spec["suspend"] == home["suspend"]
        pod = spec["jobTemplate"]["spec"]["template"]["spec"]
        assert pod["automountServiceAccountToken"] is False
        assert pod["nodeSelector"]["kubernetes.io/hostname"] == node
        assert pod["volumes"] == [{"name": "aggregate", "hostPath": {"type": "File", "path": path}}]
        assert pod["containers"][0]["volumeMounts"] == [
            {"name": "aggregate", "mountPath": "/status.json", "readOnly": True}
        ]


@pytest.mark.parametrize(
    "age,success,good_age,mtime,ok",
    [
        (None, False, None, 600, True),
        (None, False, None, 9 * 86400, False),
        (3600, True, 3600, 0, True),
        (8 * 86400 + 2, True, 8 * 86400 + 2, 0, False),
        (300, False, 7 * 86400, 0, True),
        (6100, False, 7 * 86400, 0, False),
        (300, False, 9 * 86400, 0, False),
        (-120, True, -120, 0, False),
    ],
)
def test_independent_restore_freshness(jobs, tmp_path, age, success, good_age, mtime, ok):
    spec = jobs["immich-home-restore-status"]["jobTemplate"]["spec"]["template"]["spec"]
    script = spec["containers"][0]["args"][0]
    now = int(time.time())
    path = tmp_path / "status.json"
    path.write_text(
        json.dumps(
            {
                "last_attempt": now - age if age is not None else 0,
                "last_success": now - good_age if good_age is not None else 0,
                "success": success,
            }
        )
    )
    os.utime(path, (now - mtime, now - mtime))
    result = subprocess.run(
        [sys.executable, "-IB", "-c", script.replace("/status.json", str(path))],
        capture_output=True,
    )
    assert (result.returncode == 0) == ok
