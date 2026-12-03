"""Check rendered isolation, cleanup guards, and failed runner cleanup."""

from pathlib import Path

import jinja2
import pytest
import yaml
from ansible.plugins.filter.core import FilterModule

from apps.immich.recovery import run
from scripts import restore_common

RECOVERY = Path(__file__).resolve().parents[1] / "recovery"


def render(name, **overrides):
    values = yaml.safe_load((RECOVERY / "restore.yml").read_text())[0]["vars"]
    values.update(
        recovery_namespace="immich-recovery-test",
        recovery_check_id="test",
        recovery_db_password="scratch-password-only",
        recovery_labels={},
        recovery_server_image_digest="ghcr.io/immich-app/immich-server:v2.3.1@sha256:" + "a" * 64,
        recovery_restic_credentials={
            "AWS_ACCESS_KEY_ID": "test",
            "AWS_SECRET_ACCESS_KEY": "test",
            "AWS_DEFAULT_REGION": "test",
            "RESTIC_REPOSITORY": "s3:test",
            "RESTIC_PASSWORD": "test",
        },
    )
    values["recovery_original_probe_script"] = (RECOVERY / "original-stream.sh").read_text()
    values.update(overrides)
    env = jinja2.Environment(undefined=jinja2.StrictUndefined)
    env.filters.update(FilterModule().filters())
    return list(yaml.safe_load_all(env.from_string((RECOVERY / name).read_text()).render(values)))


def test_all_templates_render_without_missing_inputs():
    for path in RECOVERY.glob("*.j2"):
        assert all(
            resource["kind"] and resource["metadata"]["name"] for resource in render(path.name)
        )


def test_only_restic_pods_can_reach_public_https():
    policies = [item for item in render("workspace.yaml.j2") if item["kind"] == "NetworkPolicy"]
    public = [
        (policy, peer)
        for policy in policies
        for rule in policy["spec"].get("egress", [])
        for peer in rule.get("to", [])
        if peer.get("ipBlock", {}).get("cidr") == "0.0.0.0/0"
    ]
    assert len(public) == 1
    policy, peer = public[0]
    assert policy["spec"]["podSelector"] == {
        "matchLabels": {"soyspray.vip/component": "restic-restore"}
    }
    assert policy["spec"]["egress"][0]["ports"] == [{"protocol": "TCP", "port": 443}]
    assert {"10.0.0.0/8", "192.168.0.0/16", "100.64.0.0/10"} <= set(peer["ipBlock"]["except"])
    assert any(
        policy["spec"] == {"podSelector": {}, "policyTypes": ["Ingress", "Egress"]}
        for policy in policies
    )


def test_restore_verifies_files_and_excludes_pending_candidates():
    job = render("restore-job.yaml.j2")[0]
    container = job["spec"]["template"]["spec"]["containers"][0]
    command = container["args"][0]
    assert "restic restore --verify" in command
    assert 'index("pending")' in command
    assert 'test "$snapshot_time" = "$dump_time"' in command
    assert not job["spec"]["template"]["spec"]["automountServiceAccountToken"]


def test_recovery_uses_off_cluster_inputs_and_no_production_affinity():
    play = yaml.safe_load((RECOVERY / "restore.yml").read_text())[0]
    serialized = yaml.safe_dump(play)
    assert "recovery_source_secret_result" not in serialized
    assert "recovery_production_before" not in serialized
    assert "recovery_pod_affinity" not in serialized
    assert "namespace: immich\n" not in serialized
    for template in RECOVERY.glob("*.j2"):
        assert "affinity:" not in template.read_text()


def test_runtime_images_are_digest_pinned():
    values = yaml.safe_load((RECOVERY / "restore.yml").read_text())[0]["vars"]
    for name in [
        "recovery_restic_image",
        "recovery_database_image",
        "recovery_redis_image",
        "recovery_probe_image",
    ]:
        assert "@sha256:" in values[name]


def test_immich_requires_explicit_target_paths_before_preflight(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.delenv("SOYSPRAY_RECOVERY_KUBECONFIG", raising=False)
    monkeypatch.delenv("SOYSPRAY_RECOVERY_INVENTORY", raising=False)
    operation = restore_common.RestoreOperation(
        "immich",
        tmp_path / "checkout",
        tmp_path / "backup.vault.yml",
        tmp_path / "vault-password",
        explicit_target=True,
    )

    with pytest.raises(ValueError, match="explicit recovery target"):
        operation.prepare()

    assert not operation.created_output
    assert "explicit_target=True" in (RECOVERY / "run.py").read_text()


def test_cleanup_is_idempotent_and_uses_uid_preconditions():
    tasks = yaml.safe_load((RECOVERY / "cleanup.yml").read_text())[0]["tasks"]
    delete = next(
        task for task in tasks if task.get("kubernetes.core.k8s", {}).get("state") == "absent"
    )
    assert delete["when"] == "recovery_namespace_result.resources | length == 1"
    assert "uid" in delete["kubernetes.core.k8s"]["delete_options"]["preconditions"]
    assert tasks[-1]["kubernetes.core.k8s_info"]["kind"] == "PersistentVolume"
    assert "recovery_namespace" in tasks[-1]["until"]


def test_private_report_follows_storage_cleanup():
    tasks = yaml.safe_load((RECOVERY / "restore.yml").read_text())[0]["tasks"]
    always = next(task["always"] for task in tasks if "always" in task)
    report = next(i for i, task in enumerate(always) if "ansible.builtin.copy" in task)
    storage = next(
        i
        for i, task in enumerate(always)
        if task.get("kubernetes.core.k8s_info", {}).get("kind") == "PersistentVolume"
    )
    assert storage < report
    assert always[report]["become"] is False
    assert always[report]["ansible.builtin.copy"]["mode"] == "0600"


def test_failed_restore_runs_guarded_cleanup_without_production_reads(tmp_path):
    calls = []

    class Operation:
        check_id = "test"
        report = {}
        output = tmp_path

        def kube(self, *args):
            raise AssertionError("production reads are disabled by default")

        def vault(self):
            return {
                "immich_restic_credentials": {
                    "AWS_ACCESS_KEY_ID": "test",
                    "AWS_SECRET_ACCESS_KEY": "test",
                    "AWS_DEFAULT_REGION": "test",
                    "RESTIC_REPOSITORY": "s3:test",
                    "RESTIC_PASSWORD": "test",
                }
            }

        def ansible(self, path, variables, log):
            calls.append(Path(path).name)
            if log == "restore.log":
                raise RuntimeError("injected failure")

    operation = Operation()
    with pytest.raises(RuntimeError, match="injected failure"):
        run.restore(operation)
    assert calls == ["restore.yml", "cleanup.yml"]
    assert operation.report["cleanup"] == "completed"
    assert operation.report["production_comparison"] == "not requested"


def test_ansible_preserves_restored_count_list(tmp_path):
    import subprocess
    import sys

    tasks = yaml.safe_load((RECOVERY / "restore.yml").read_text())[0]["tasks"]
    block = next(task["block"] for task in tasks if "always" in task)
    fact = next(
        task["ansible.builtin.set_fact"]
        for task in block
        if "recovery_counts" in task.get("ansible.builtin.set_fact", {})
    )
    play = [
        {
            "hosts": "localhost",
            "connection": "local",
            "gather_facts": False,
            "vars": {"recovery_database_log": {"log": "ALTER ROLE\ndatabase_counts=0,0,1\n"}},
            "tasks": [
                {"ansible.builtin.set_fact": fact},
                {"ansible.builtin.assert": {"that": ["recovery_counts == ['0', '0', '1']"]}},
            ],
        }
    ]
    home_report = next(
        task
        for group in tasks
        for task in group.get("always", [])
        if task["name"] == "Limit the home report to aggregate evidence"
    )
    play[0]["vars"].update(
        recovery_profile="home-pilot", recovery_status="passed", recovery_original_bytes="111"
    )
    play[0]["tasks"].extend(
        [
            home_report,
            {
                "ansible.builtin.assert": {
                    "that": [
                        "recovery_report.data.original_verified is true",
                        "recovery_report.data.original_bytes == 111",
                        "recovery_report.data.asset_count == 0",
                    ]
                }
            },
        ]
    )
    path = tmp_path / "counts.yml"
    path.write_text(yaml.safe_dump(play))
    subprocess.run(
        [
            str(Path(sys.executable).with_name("ansible-playbook")),
            "-i",
            "localhost,",
            str(path),
        ],
        check=True,
        capture_output=True,
    )


def test_home_profile_selects_only_the_pinned_endpoint_snapshot_and_ca():
    import subprocess

    values = {
        "recovery_profile": "home-pilot",
        "recovery_requested_snapshot": "b" * 64,
        "recovery_home_ca": "line1\nline2\n",
    }
    workspace = render("workspace.yaml.j2", **values)
    policy = next(r for r in workspace if r["metadata"]["name"] == "restic-object-storage")
    assert policy["spec"]["egress"] == [
        {
            "to": [{"ipBlock": {"cidr": "192.168.20.10/32"}}],
            "ports": [{"protocol": "TCP", "port": 9443}],
        }
    ]
    secret = next(r for r in workspace if r["metadata"]["name"] == "immich-restore-inputs")
    assert secret["stringData"]["home-ca.pem"].strip() == "line1\nline2"
    restic = render("restore-job.yaml.j2", **values)[0]["spec"]["template"]["spec"]
    command = restic["containers"][0]["args"][0]
    assert "--no-lock" in command
    assert "--cacert /run/secrets/restic-password/home-ca.pem" in command
    assert values["recovery_requested_snapshot"] in command
    for job in (
        "health-job.yaml.j2",
        "database-restore-job.yaml.j2",
        "restore-job.yaml.j2",
    ):
        cmd = render(job, **values)[0]["spec"]["template"]["spec"]["containers"][0]["args"][0]
        subprocess.run(["sh", "-n"], input=cmd, text=True, check=True)


def test_home_profile_refuses_wrong_repository_pin_and_missing_snapshot(monkeypatch):
    import hashlib
    import ssl

    der = b"fixture"
    pem = ssl.DER_cert_to_PEM_cert(der)
    vault = {"home_ca_pem": pem, "home_ca_sha256": hashlib.sha256(der).hexdigest()}
    monkeypatch.setenv("SOYSPRAY_IMMICH_SNAPSHOT", "a" * 64)
    with pytest.raises(ValueError, match="Wrong home repository"):
        run.home_inputs(vault, {"RESTIC_REPOSITORY": "s3:production"})
    repo = {"RESTIC_REPOSITORY": run.HOME_REPOSITORY}
    with pytest.raises(ValueError, match="fingerprint"):
        run.home_inputs({**vault, "home_ca_sha256": "bad"}, repo)
    assert run.home_inputs(vault, repo)["recovery_requested_snapshot"] == "a" * 64
    monkeypatch.delenv("SOYSPRAY_IMMICH_SNAPSHOT")
    with pytest.raises(ValueError, match="snapshot ID"):
        run.home_inputs(vault, repo)


def test_home_profile_refuses_laptop_before_startup(monkeypatch):
    monkeypatch.setenv("SOYSPRAY_IMMICH_RESTORE_PROFILE", "home-pilot")
    monkeypatch.setattr(run.socket, "gethostname", lambda: "platt")
    with pytest.raises(ValueError, match="independent executor"):
        run.main()


@pytest.mark.parametrize("scenario", ["success", "zero-records", "wrong-body", "non-200"])
def test_home_original_stream_outputs_only_verified_bytes(tmp_path, scenario):
    import hashlib
    import subprocess
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    body = b"private synthetic probe bytes" * 9000
    asset = "12345678-1234-1234-1234-123456789abc"
    token = "ab" * 32
    expected = hashlib.sha1(body).hexdigest()
    observed = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            observed.append(
                self.path == "/api/assets/" + asset + "/original"
                and self.headers["x-api-key"] == token
            )
            self.send_response(206 if scenario == "non-200" else 200)
            self.end_headers()
            self.wfile.write(body if scenario != "wrong-body" else b"changed")

    source = tmp_path / "input"
    source.write_text("" if scenario == "zero-records" else f"{asset} {expected} {token}\n")
    work = tmp_path / "stream"
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        worker.start()
        try:
            result = subprocess.run(
                [
                    "sh",
                    str(RECOVERY / "original-stream.sh"),
                    str(source),
                    str(work),
                    f"http://127.0.0.1:{server.server_port}",
                ],
                capture_output=True,
                timeout=8,
            )
        finally:
            server.shutdown()
            worker.join()
    assert observed == ([] if scenario == "zero-records" else [True])
    assert result.stderr == b""
    if scenario == "success":
        assert result.returncode == 0
        assert result.stdout == f"original_verified=true bytes={len(body)}\n".encode()
    else:
        assert result.returncode != 0 and result.stdout == b""
    assert all(path.stat().st_size < 128 for path in work.glob("*"))


@pytest.mark.parametrize(
    "scheduled,free,reserved,over,expected",
    [
        (5, 8, 2, 100, True),  # exactly 3 GiB available for scheduling
        (6, 8, 2, 100, False),  # reservation limits allocation
        (0, 4, 0, 100, False),  # physical floor cannot be consumed
        (14, 8, 0, 200, True),  # storage over-provisioning is configured
    ],
)
def test_home_capacity_requires_both_constraints(scheduled, free, reserved, over, expected):
    gib = 1024**3
    conditions = [{"type": t, "status": "True"} for t in ["Ready", "Schedulable"]]
    disk = {
        "storageMaximum": 10 * gib,
        "storageAvailable": free * gib,
        "storageScheduled": scheduled * gib,
        "conditions": conditions,
    }
    node = {
        "spec": {
            "allowScheduling": True,
            "disks": {"a": {"allowScheduling": True, "storageReserved": reserved * gib}},
        },
        "status": {"diskStatus": {"a": disk}, "conditions": conditions},
    }
    assert run.has_replica_space(node, over, 20) is expected
