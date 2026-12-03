import subprocess
from pathlib import Path

import pytest
import yaml

APP = Path(__file__).resolve().parents[1]
PILOT = APP / "manifests/home-pilot"
REPO = "s3:https://192.168.20.10:9443/soyspray-home-pilot/immich"


def test_parallel_writer_isolated_from_aws_and_keeps_paired_dump():
    rendered = list(
        yaml.safe_load_all(
            subprocess.check_output(
                ["kubectl", "kustomize", str(APP / "manifests")], text=True
            )
        )
    )
    jobs = {
        item["metadata"]["name"]: item["spec"]
        for item in rendered
        if item["kind"] == "CronJob"
    }
    aws = jobs["immich-paired-backup"]
    home = jobs["immich-paired-backup-home"]
    assert (aws["suspend"], aws["schedule"]) == (False, "*/30 * * * *")
    # Suspension may be lifted by an explicit Git promotion.
    assert isinstance(home["suspend"], bool)
    assert (home["concurrencyPolicy"], home["schedule"]) == ("Forbid", "7,37 * * * *")
    source, pilot = [
        job["jobTemplate"]["spec"]["template"]["spec"] for job in [aws, home]
    ]
    assert pilot["automountServiceAccountToken"] is False
    assert pilot["affinity"] == source["affinity"]
    assert [c["name"] for c in pilot["initContainers"]] == ["script-bundle", "pg-dump"]
    assert [c["image"] for c in pilot["initContainers"]] == [
        c["image"] for c in source["initContainers"]
    ]
    dump = pilot["initContainers"][1]
    pg = [env["valueFrom"]["secretKeyRef"] for env in dump["env"] if "valueFrom" in env]
    assert {field["key"] for field in pg} == {
        "PGHOST",
        "PGPORT",
        "PGUSER",
        "PGPASSWORD",
        "PGDATABASE",
    }
    assert all(field["name"] == "immich-paired-backup" for field in pg)
    assert "exec /scripts/dump.sh" in dump["args"][0]
    restic = pilot["containers"][0]
    assert restic["image"] == source["containers"][0]["image"]
    assert restic["command"] == ["/scripts/backup.sh"]
    env = {entry["name"]: entry for entry in restic["env"]}
    assert env["RESTIC_REPOSITORY"]["value"] == REPO
    assert env["RESTIC_CACERT"]["value"] == "/run/secrets/home-restic/ca.crt"
    for entry in restic["env"]:
        if "valueFrom" in entry:
            assert entry["valueFrom"]["secretKeyRef"]["name"] == "immich-home-pilot"
    volumes = {volume["name"]: volume for volume in pilot["volumes"]}
    assert volumes["restic-password"]["secret"]["secretName"] == "immich-home-pilot"
    assert volumes["library"]["persistentVolumeClaim"] == {
        "claimName": "immich-library",
        "readOnly": True,
    }


@pytest.mark.parametrize(
    ("count", "probe", "can_init", "success"),
    [
        ("0", 10, True, True),
        ("1", 10, False, False),
        ("1", 0, False, True),
        ("0", 12, False, False),
        ("0", 1, False, False),
    ],
)
def test_prepare_only_initializes_a_confirmed_empty_repository(
    tmp_path, count, probe, can_init, success
):
    # Exercise the actual shell from the Kubernetes Job with a fake Restic CLI.
    import os

    template = yaml.safe_load((PILOT / "initialize.yaml").read_text())
    script = template["spec"]["template"]["spec"]["containers"][0]["args"][0]
    count_file = tmp_path / "key-count"
    count_file.write_text(count)
    cli = tmp_path / "restic"
    cli.write_text(
        "#!/bin/sh\n"
        'test "$RESTIC_REPOSITORY" = "$EXPECTED_REPO" || exit 99\n'
        'test "$RESTIC_CACERT" = /identity/ca.crt || exit 99\n'
        'case "$2" in\n'
        '  init) touch "$INIT_MARKER";;\n'
        '  cat) [ -f "$INIT_MARKER" ] || exit "$PROBE";;\n'
        "  *) exit 99;;\nesac\n"
    )
    cli.chmod(0o755)
    marker = tmp_path / "init-called"
    env = dict(
        os.environ,
        PATH=f"{tmp_path}:{os.environ['PATH']}",
        PROBE=str(probe),
        EXPECTED_REPO=REPO,
        INIT_MARKER=str(marker),
    )
    result = subprocess.run(
        ["sh", "-ec", script.replace("/state/key-count", str(count_file))], env=env
    )
    assert (result.returncode == 0) == success
    assert marker.exists() == can_init


def test_pilot_inputs_are_loaded_on_the_seagate_node():
    play = yaml.safe_load((PILOT / "run.yml").read_text())[0]
    assert play["hosts"] == "node-0"
    assert play["become"] is True


@pytest.mark.parametrize(
    "change", ["none", "replaced", "extra-container", "old-inputs"]
)
def test_resume_accepts_only_the_matching_job_until_completion(monkeypatch, change):
    import copy
    import json
    import runpy

    runner = runpy.run_path(str(PILOT / "job.py"))["run"]
    desired = {
        "activeDeadlineSeconds": 60,
        "template": {"spec": {"containers": [{"name": "backup"}]}},
    }
    name = "immich-home-first-unit"
    state = {}

    def admitted(resource, uid, actual_name):
        job = copy.deepcopy(resource)
        meta = job["metadata"]
        meta["uid"] = uid
        meta["name"] = actual_name
        generated = {
            "batch.kubernetes.io/controller-uid": uid,
            "batch.kubernetes.io/job-name": actual_name,
        }
        job["spec"]["template"]["metadata"] = {"labels": dict(generated)}
        job["spec"]["selector"] = {
            "matchLabels": {"batch.kubernetes.io/controller-uid": uid}
        }
        job["spec"]["template"]["spec"]["restartPolicy"] = "Never"
        return job

    def api(*args, resource=None):
        if args[:2] == ("get", "secret"):
            return "immutable-secret-uid"
        if "--dry-run=server" in args:
            state["resource"] = copy.deepcopy(resource)
            return json.dumps(admitted(resource, "dry-run", "immich-home-review-abc"))
        assert args[:3] == ("get", "job", name)
        terminal = "--ignore-not-found" not in args
        uid = "foreign" if terminal and change == "replaced" else "original"
        job = admitted(state["resource"], uid, name)
        if change == "old-inputs":
            job["metadata"]["annotations"].clear()
        if terminal:
            job["status"] = {"conditions": [{"type": "Complete", "status": "True"}]}
            if change == "extra-container":
                job["spec"]["template"]["spec"]["containers"].append(
                    {"name": "untrusted"}
                )
        return json.dumps(job)

    monkeypatch.setitem(runner.__globals__, "kubectl", api)
    monkeypatch.setattr(runner.__globals__["time"], "sleep", lambda _: None)
    inputs = {"name": name, "spec": desired, "cron_uid": "cron"}
    if change == "none":
        runner(inputs)
    else:
        with pytest.raises(
            ValueError, match="identity or admitted specification changed"
        ):
            runner(inputs)
