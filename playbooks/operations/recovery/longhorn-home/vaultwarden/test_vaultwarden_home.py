import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def app(monkeypatch):
    # Mirror the operator's dedicated module directory without installing anything.
    for name, path in (
        ("pilot", HERE.parent / "pilot.py"),
        ("capacity", HERE.parent / "boys/capacity.py"),
        ("boys_operation", HERE.parent / "boys/operation.py"),
        ("retry", HERE / "retry.py"),
    ):
        monkeypatch.setitem(sys.modules, name, None)
        load(name, path)
    return load("vaultwarden_home", HERE / "operation.py")


def test_source_hash_detects_modified_metadata_and_rejects_links(tmp_path):
    payload = load("vw_payload", HERE / "payload.py")
    data = tmp_path / "vault"
    data.write_bytes(b"synthetic")
    original = payload.tree(tmp_path)
    data.write_bytes(b"modify123")
    assert payload.tree(tmp_path)["tree"] != original["tree"]
    data.write_bytes(b"synthetic")
    os.chmod(data, 0o400)
    assert payload.tree(tmp_path)["tree"] != original["tree"]
    (tmp_path / "unsafe").symlink_to(data)
    with pytest.raises(ValueError):
        payload.tree(tmp_path)


def test_real_maintained_checker_in_quarantine(app, tmp_path, monkeypatch):
    inputs = tmp_path / "code"
    inputs.mkdir()
    for name, source in (
        ("check_restore.py", "apps/vaultwarden/check_restore.py"),
        ("restore_common.py", "scripts/restore_common.py"),
    ):
        (inputs / name).write_bytes(
            subprocess.check_output(["git", "-C", str(HERE), "show", "HEAD:" + source])
        )
    monkeypatch.setattr(app, "HERE", inputs)
    root = tmp_path / "restored"
    root.mkdir()
    db = sqlite3.connect(root / "db.sqlite3")
    db.executescript("""
      create table users(uuid text primary key);
      create table ciphers(uuid text primary key);
      create table attachments(id text, cipher_uuid text references ciphers(uuid),file_size integer);
      insert into users values('synthetic');
      insert into ciphers values('fixture');
      insert into attachments values('sealed','fixture',3);
    """)
    db.close()
    (root / "rsa_key.pem").write_text("synthetic test only")
    directory = root / "attachments" / "fixture"
    directory.mkdir(parents=True)
    (directory / "sealed").write_bytes(b"abc")
    receipt = tmp_path / "result"
    code = (
        app.checker_program()
        .replace("Path('/data')", "Path(" + repr(str(root)) + ")")
        .replace("'/dev/termination-log'", repr(str(receipt)))
    )
    proc = subprocess.run([sys.executable, "-I", "-B", "-c", code], capture_output=True)
    assert proc.returncode == 0
    assert json.loads(receipt.read_text()) == {
        "users": 1,
        "encrypted_records": 1,
        "encrypted_attachments": 1,
    }
    (directory / "sealed").write_bytes(b"bad length")
    proc = subprocess.run([sys.executable, "-I", "-B", "-c", code], capture_output=True)
    assert proc.returncode != 0 and not proc.stdout and not proc.stderr


def test_only_authenticated_local_lineage_and_distinct_scratch_are_accepted(app):
    handle = "pvc-11332244-1122-3344-5566-123456789012"
    image = "ghcr.io/dani-garcia/vaultwarden@sha256:" + "a" * 64
    for claim, volume in (("vaultwarden-data", handle), ("lh-home-vw-test-restore", app.SOURCE)):
        with pytest.raises(app.PilotError):
            app.app_spec(image, claim, volume, "exit(0)")
    spec = app.app_spec(image, "lh-home-vw-test-restore", handle, "exit(0)")
    assert spec["automountServiceAccountToken"] is False
    assert not spec["containers"][1].get("volumeMounts")
    assert "127.0.0.1" in [e["value"] for e in spec["containers"][0]["env"]]
    assert spec["volumes"][0]["persistentVolumeClaim"]["claimName"] == "lh-home-vw-test-restore"


def test_reentry_keeps_exact_namespace_identity(app):
    class API:
        current = "original"

        def ensure(self, kind, name, ns, labels, **fields):
            return {
                "metadata": {
                    "uid": self.current if kind == "Namespace" else "policy",
                    "labels": dict(labels),
                },
                **fields,
            }

        def request(self, *args):
            return {"items": [{"metadata": {"uid": "policy"}}]}

    api = API()
    op = app.Vault(api, "synthetic")
    op.isolate()
    op.isolate()
    api.current = "replacement"
    with pytest.raises(app.PilotError):
        op.isolate()


def test_retry_classifies_proven_zero_placeholder_and_rejects_finalized_or_other_archive(app):
    clone = "pvc-11332244-1122-3344-5566-123456789012"
    name = "backup-lh-home-vw-first"
    row = {k: "0" for k in ("Size", "NewlyUploadedDataSize", "ReUploadedDataSize")}
    volume = {clone: {"Name": "", "Size": "0", "Backups": {name: row}}}
    app.retry.catalog_empty_entry(volume, clone, name)
    for k, val in (
        ("URL", "local"),
        ("Size", "1"),
        ("Messages", {"warning": "unknown"}),
        ("Labels", {"proof": "unexpected"}),
    ):
        with pytest.raises(app.PilotError):
            app.retry.catalog_empty_entry(
                {clone: {**volume[clone], "Backups": {name: {**row, k: val}}}}, clone, name
            )
    volume[clone]["Backups"]["other"] = row
    with pytest.raises(app.PilotError):
        app.retry.catalog_empty_entry(volume, clone, name)


def test_previous_unknown_replica_must_be_gone_and_only_bounded_second_attempt_selected(app):
    clone = "pvc-11332244-1122-3344-5566-123456789012"
    name = "backup-lh-home-vw-first"
    labels = {"owned": "yes"}
    b = {
        "spec": {"snapshotName": name},
        "metadata": {
            "creationTimestamp": "2024-01-01T00:00:00Z",
            "labels": {**labels, "backup-target": "seagate-home", "backup-volume": clone},
        },
        "status": {
            "progress": 0,
            "state": "Error",
            "error": "failed to get backup status on unknown replica tcp://10.1.2.3:1234",
        },
    }
    app.retry.failed_attempt(b, labels, name, clone, ("v", "e", "r", "10.1.2.3:1235"))
    for addr in ("10.1.2.3:1234",):
        with pytest.raises(app.PilotError):
            app.retry.failed_attempt(b, labels, name, clone, ("v", "e", "r", addr))
    b["status"]["state"] = "InProgress"
    with pytest.raises(app.PilotError):
        app.retry.failed_attempt(b, labels, name, clone, ("v", "e", "r", "10.1.2.3:1235"))


@pytest.mark.parametrize("has_snapshot", [False, True])
def test_resume_uses_only_retained_clone_and_a_new_archive_name(app, monkeypatch, has_snapshot):
    from unittest.mock import Mock

    api = Mock(spec=app.Api)
    op = app.Vault(api, "first")
    clone = "pvc-11332244-1122-3344-5566-123456789012"
    rec = {"point": "frozen-point"}
    digest = {"tree": "a" * 64, "files": "2", "bytes": "123"}
    records = {"source-point": rec, "captured-tree": {"clone": clone, **digest}}
    ns = {"metadata": {"uid": "namespace", "labels": dict(op.labels)}}
    expected_labels = {**op.labels, app.UID_TAG: "namespace"}
    obj = {
        "Namespace": ns,
        "Backup": {"metadata": {"uid": "original"}},
        "PersistentVolumeClaim": {"metadata": {"labels": expected_labels}},
        "Volume": {
            "spec": {
                "dataSource": "snap://" + app.SOURCE + "/frozen-point",
                "cloneMode": "full-copy",
            },
            "status": {
                "cloneStatus": {
                    "snapshot": "frozen-point",
                    "sourceVolume": app.SOURCE,
                    "state": "completed",
                }
            },
        },
        "Snapshot": {
            "metadata": {"labels": expected_labels},
            "spec": {"volume": clone},
            "status": {"readyToUse": True},
        }
        if has_snapshot
        else None,
    }
    api.get.side_effect = lambda kind, *_: obj[kind]
    api.request.return_value = {
        "items": [
            {
                "metadata": {"name": op.ns + "-clone-check", "labels": expected_labels},
                "spec": {
                    "volumes": [
                        {"persistentVolumeClaim": {"claimName": op.ns + "-clone", "readOnly": True}}
                    ]
                },
            }
        ]
    }

    def record(k, v=None):
        if v is not None:
            records[k] = v
        return records.get(k)

    for name in ("target", "budget", "valid_record"):
        monkeypatch.setattr(app, name, Mock())
    for name in ("settle", "stable_identity"):
        monkeypatch.setattr(app.retry, name, Mock(return_value=("v", "e", "r", "new")))
    for name in ("failed_attempt", "verify_partial"):
        monkeypatch.setattr(app.retry, name, Mock())
    for name in ("select_archive", "isolate"):
        monkeypatch.setattr(op, name, Mock())
    monkeypatch.setattr(op, "volume", Mock(return_value=clone))
    monkeypatch.setattr(op, "tree", Mock(return_value=digest))
    monkeypatch.setattr(op, "record", record)
    submit = Mock(return_value=True)
    monkeypatch.setattr(op, "submit", submit)
    assert op.resume()
    submit.assert_called_once_with(clone, rec, digest)
    assert op.point == op.first + "-r2"
    assert op.snapshot == (op.first if has_snapshot else op.point)
    assert records["second-attempt"]["first-uid"] == "original"
    assert records["second-attempt"]["clone"] == clone
    api.remove.assert_not_called()
