import datetime as dt
import importlib.util
import os
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

HERE = Path(__file__).resolve().parent


@pytest.fixture(scope="module")
def modules():
    # Use the same installed module names as durable.yml without copying any source.
    loaded = {}
    old = dict(sys.modules)
    for name, p in (
        ("pilot", HERE.parent / "pilot.py"),
        ("capacity", HERE.parent / "boys/capacity.py"),
        ("boys_operation", HERE.parent / "boys/operation.py"),
        ("scratch_identity", HERE.parent / "vaultwarden/retry.py"),
        ("durable", HERE / "operation.py"),
        ("tree_payload", HERE / "payload.py"),
    ):
        spec = importlib.util.spec_from_file_location(name, p)
        m = importlib.util.module_from_spec(spec)
        sys.modules[name] = m
        spec.loader.exec_module(m)
        loaded[name] = m
    yield loaded["durable"], loaded["tree_payload"]
    for name in loaded:
        if name in old:
            sys.modules[name] = old[name]
        else:
            del sys.modules[name]


def test_full_tree_hashes_metadata_and_links(tmp_path, modules):
    _, p = modules
    (tmp_path / "lost+found").mkdir()
    f = tmp_path / "lost+found" / "sample"
    f.write_bytes(b"1234")
    link = tmp_path / "alias"
    os.link(f, link)
    (tmp_path / "target").symlink_to("alias")
    os.setxattr(f, "user.stage", b"1")
    first = p.tree(tmp_path, 4)
    assert first["files"] == "2" and first["bytes"] == "4" and first["entries"] == "5"
    os.setxattr(f, "user.stage", b"2")
    assert p.tree(tmp_path, 4)["sha256"] != first["sha256"]
    changed = p.tree(tmp_path, 4)
    f.write_bytes(b"4321")
    assert p.tree(tmp_path, 4) != changed
    with pytest.raises(ValueError):
        p.tree(tmp_path, 3)
    os.mkfifo(tmp_path / "pipe")
    with pytest.raises(ValueError, match="Special entry"):
        p.tree(tmp_path, 4)


def test_headroom_before_pvc_or_storageclass_and_source_release_guard(modules, monkeypatch):
    m, _ = modules
    api = Mock()
    op = m.Durable(api, "redis-data-redis-master-0")
    op.serial = Mock()
    api.get.return_value = None
    monkeypatch.setattr(m, "headroom", lambda _: 6059001856)
    with pytest.raises(m.PilotError, match="No eligible"):
        op.storage_one("clone", origin="snap://example")
    api.ensure.assert_not_called()
    with pytest.raises(m.PilotError, match="Unsafe"):
        op.release("restore", m.CLAIMS["booklore-data"]["source"])
    api.remove.assert_not_called()


def test_serial_proof_releases_clone_then_restores_and_rechecks_backup(modules, monkeypatch):
    m, _ = modules
    claim = "mosquitto-data"
    c = m.CLAIMS[claim]
    stamp = dt.datetime.now(dt.timezone.utc).isoformat()
    rec = {
        "source": c["source"],
        "source-uid": c["volume_uid"],
        "claim": claim,
        "point": "daily-fixture",
        "point-uid": "snap-uid",
        "captured": stamp,
    }
    clone = "pvc-11111111-1111-4111-8111-111111111111"
    handle = "pvc-22222222-2222-4222-8222-222222222222"
    stats = {"sha256": "1" * 64, "files": "2", "bytes": "12", "entries": "4"}
    api = Mock()
    op = m.Durable(api, claim)
    tickets = {}

    def ticket(k, v=None):
        if v is not None:
            assert tickets.setdefault(k, v) == v
        return tickets.get(k)

    op.ticket = ticket
    natives = {}
    api.get.side_effect = lambda kind, name, ns="": natives.get((kind, name))
    op.serial = op.isolate = Mock()
    for k in ("target", "credentials", "space", "space_for_receiver"):
        monkeypatch.setattr(m, k, lambda *args, **kwargs: None)
    monkeypatch.setattr(m, "settled_clone", lambda *a: ("vol", "engine", "replica", "addr"))
    monkeypatch.setattr(m, "stable_identity", m.settled_clone)
    monkeypatch.setattr(m, "inspect", lambda a, b: rec)
    op.lineage = Mock()
    active = []
    sequence = []

    def storage(role, **kwargs):
        assert not active
        active.append(role)
        sequence.append(role)
        obj = clone if role == "clone" else handle
        natives["Volume", obj] = {
            "status": {
                "cloneStatus": {
                    "state": "completed",
                    "sourceVolume": c["source"],
                    "snapshot": rec["point"],
                },
                "restoreInitiated": True,
                "restoreRequired": False,
            }
        }
        return obj

    def release(role, obj, **kwargs):
        if active:
            assert active == [role]
            active.clear()
            sequence.append("released-" + role)

    def obj(kind, name, ns, **kw):
        n = {"metadata": {"uid": "scratch-snapshot"}, "status": {"readyToUse": True}, **kw}
        natives[kind, name] = n
        return n

    def ensure(kind, name, ns, labels, **kw):
        assert (
            kind == "Backup"
            and labels["backup-target"] == m.TARGET
            and labels["backup-volume"] == clone
        )
        natives[kind, name] = {
            "metadata": {"uid": "backup-uid", "labels": labels},
            **kw,
            "status": {
                "state": "Completed",
                "progress": 100,
                "backupTargetName": m.TARGET,
                "url": m.URL + "?backup=" + name + "&volume=" + clone,
                "volumeName": clone,
                "labels": kw["spec"]["labels"],
            },
        }

        return natives[kind, name]

    op.storage_one = storage
    op.release = release
    op.object = obj
    op.digest = lambda role, obj: stats
    api.ensure.side_effect = ensure
    assert op.run_proof()["application_verified"] is False
    assert sequence == ["clone", "released-clone", "restore", "released-restore"]
    assert tickets["restored"]["backup-uid"] == "backup-uid"
    op.run_proof()
    assert len(sequence) == 4
    original = natives.pop(("Backup", op.point))
    with pytest.raises(m.PilotError, match="unresolved"):
        op.run_proof()
    assert len(sequence) == 4 and api.ensure.call_count == 1
    natives["Backup", op.point] = original
    natives["Backup", op.point]["metadata"]["uid"] = "replacement"
    with pytest.raises(AssertionError):
        op.run_proof()


def test_reader_only_scratch_no_token_no_network_policy_grants(modules):
    m, _ = modules
    spec = m.reader_spec("synthetic-restore", 100 * m.MIB)
    assert spec["automountServiceAccountToken"] is False and not spec["enableServiceLinks"]
    assert spec["volumes"] == [
        {
            "name": "scratch",
            "persistentVolumeClaim": {"claimName": "synthetic-restore", "readOnly": True},
        }
    ]
    assert spec["initContainers"][0]["name"] == "digest" and spec["containers"][0]["name"] == "hold"
    assert all(
        c["securityContext"]["readOnlyRootFilesystem"] and c["volumeMounts"][0]["readOnly"]
        for c in spec["containers"] + spec["initContainers"]
    )


def test_proof_requires_matching_fixed_external_boys_helper(modules, monkeypatch, tmp_path):
    import hashlib

    m, _ = modules
    src = tmp_path / "capacity.py"
    src.write_bytes(b"synthetic corrected helper")
    pin = hashlib.sha256(src.read_bytes()).hexdigest()
    monkeypatch.setattr(m.capacity, "__file__", str(src))
    monkeypatch.setattr(m.capacity, "POINT_GROWTH_SCOPE", "whole-lane", raising=False)
    with pytest.raises(m.PilotError, match="Boys-only"):
        m.check_installed_boys_policy(pin)
    monkeypatch.setattr(m.capacity, "POINT_GROWTH_SCOPE", "boys-native-v1")
    with pytest.raises(m.PilotError, match="node-1"):
        m.check_installed_boys_policy("0" * 64)
    m.check_installed_boys_policy(pin)


def test_stability_restarts_after_replica_turnover_or_gap(modules, monkeypatch):
    m, _ = modules
    now = [0]
    vals = []
    monkeypatch.setattr(m.time, "monotonic", lambda: now[0])

    def sleep(seconds):
        # A stalled observation loses proof of the intervening time.
        now[0] += 10 if now[0] == 18 else seconds

    monkeypatch.setattr(m.time, "sleep", sleep)

    def observe(api, clone):
        vals.append(now[0])
        return ("old" if now[0] < 12 else "new",)

    monkeypatch.setattr(m, "stable_identity", observe)
    assert m.settled_clone(None, "pvc-11111111-1111-4111-8111-111111111111") == ("new",)
    assert vals[-1] >= 48 and 28 in vals
    monkeypatch.setattr(m, "stable_identity", lambda *a: None)
    with pytest.raises(m.PilotError, match="continuously stable"):
        m.settled_clone(None, "pvc-11111111-1111-4111-8111-111111111111")


def test_independent_daily_source_and_receiver_capacity(modules, monkeypatch):
    m, _ = modules
    c = m.CLAIMS["mosquitto-data"]
    point = {
        "metadata": {"name": "s"},
        "spec": {"volume": c["source"]},
        "status": {
            "readyToUse": True,
            "labels": {
                "RecurringJob": "seagate-mqtt-src",
                "soyspray-home-source": "seagate-mqtt-src",
            },
        },
    }
    assert m.ready_point(point, c["source"], "seagate-mqtt-src")
    assert not m.ready_point(point, c["source"])
    del point["status"]["labels"]["soyspray-home-source"]
    assert not m.ready_point(point, c["source"], "seagate-mqtt-src")
    with pytest.raises(m.PilotError, match="Unregistered"):
        m.inspect(Mock(), "booklore-data", "seagate-mqtt-src")
    api = Mock()
    api.get.return_value = {
        "immutable": True,
        "metadata": {"creationTimestamp": dt.datetime.now(dt.timezone.utc).isoformat()},
        "data": {"source": c["source"], "source-uid": c["volume_uid"], "maximum-points": "32"},
    }
    monkeypatch.setattr(m, "list_resources", lambda *args: [{}, {}])
    assert m.mqtt_reservation(api) == 30 * 174 * m.MIB
    api.get.return_value["data"]["source-uid"] = "foreign"
    with pytest.raises(m.PilotError, match="reservation"):
        m.mqtt_reservation(api)


def test_csi_root_mtime_only(tmp_path, modules, monkeypatch):
    m, p = modules
    app = tmp_path / "app"
    app.mkdir()
    f = app / "file"
    f.write_bytes(b"real")
    a = {**p.tree(tmp_path, 1024), "csi-publisher": m.CSI_PUBLISHER}

    def now():
        return {**p.tree(tmp_path, 1024), "csi-publisher": m.CSI_PUBLISHER}

    def touch(path):
        st = path.stat()
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 10**9))

    touch(tmp_path)
    b = now()
    assert a["sha256"] != b["sha256"] and a["csi-sha256"] == b["csi-sha256"]
    assert m.comparison(a, b)["strict-match"] == "false"
    for foreign in ({"csi-publisher": "other"}, {"csi-sha256": "0" * 64}):
        with pytest.raises(m.PilotError):
            m.comparison(a, {**b, **foreign})
    for change in (
        lambda: touch(app),
        lambda: touch(f),
        lambda: f.write_bytes(b"diff"),
        lambda: f.chmod(0o600),
        lambda: os.setxattr(f, "user.stage", b"changed"),
        lambda: tmp_path.chmod(0o701),
        lambda: os.link(f, app / "alias"),
    ):
        before = now()
        change()
        with pytest.raises(m.PilotError):
            m.comparison(before, now())
    before = now()
    real_lstat = Path.lstat

    def owner(self):
        result = real_lstat(self)
        if self != tmp_path:
            return result
        from types import SimpleNamespace

        return SimpleNamespace(
            **{
                name: getattr(result, name)
                for name in ("st_dev", "st_mode", "st_gid", "st_mtime_ns")
            },
            st_uid=result.st_uid + 1,
        )

    monkeypatch.setattr(Path, "lstat", owner)
    with pytest.raises(m.PilotError):
        m.comparison(before, now())


def test_recognize_exact_legacy_reader_spec(modules, monkeypatch):
    import hashlib

    m, _ = modules
    monkeypatch.setattr(m, "LEGACY_PAYLOAD", hashlib.sha256(b"prior-script").hexdigest())
    name, size = "fixture", 100 * m.MIB
    pod = {"spec": m.reader_spec(name, size)}
    assert not m.legacy_reader(pod, name, size)
    pod["spec"]["initContainers"][0]["command"][4] = "prior-script"
    assert m.legacy_reader(pod, name, size)
    pod["spec"]["automountServiceAccountToken"] = True
    assert not m.legacy_reader(pod, name, size)


def test_hash_only_known_qbittorrent_socket(tmp_path, modules):
    import socket

    _, payload = modules
    d = tmp_path / "qBittorrent"
    d.mkdir()
    path = d / "ipc-socket"
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(str(path))
        with pytest.raises(ValueError, match="Special entry"):
            payload.tree(tmp_path, 100)
        first = payload.tree(tmp_path, 100, True)
        assert first["files"] == first["bytes"] == "0" and first["entries"] == "3"
        path.chmod(0o600)
        assert first["csi-sha256"] != payload.tree(tmp_path, 100, True)["csi-sha256"]
        os.link(path, d / "other")
        with pytest.raises(ValueError, match="Special entry"):
            payload.tree(tmp_path, 100, True)
        (d / "other").unlink()
        path.rename(d / "another-socket")
        with pytest.raises(ValueError, match="Special entry"):
            payload.tree(tmp_path, 100, True)


def test_independent_jellyfin_source_is_claim_specific(modules):
    d, _ = modules
    assert d.INDEPENDENT["jellyfin-config-v2"] == "seagate-jf-src"
    for name in ("mosquitto-data", "booklore-mariadb", "home-assistant-config"):
        with pytest.raises(d.PilotError, match="Unregistered recurring source"):
            d.inspect(Mock(), name, "seagate-jf-src")
    api = Mock()
    api.get.return_value = None
    with pytest.raises(d.PilotError, match="Expected all original objects"):
        d.inspect(api, "jellyfin-config-v2", "seagate-jf-src")


def test_unknown_publisher_is_storable_but_does_not_relax_digest(modules, monkeypatch):
    m, _ = modules
    monkeypatch.setattr(m, "list_resources", lambda *args: [])
    publisher = m.publisher(Mock(), "node-1")
    assert publisher == "unknown"
    source = {
        "bytes": "1",
        "files": "1",
        "entries": "1",
        "sha256": "a" * 64,
        "csi-sha256": "c" * 64,
        "csi-publisher": publisher,
    }
    assert m.comparison(source, source)["strict-match"] == "true"
    with pytest.raises(m.PilotError, match="digest differs"):
        m.comparison(source, {**source, "sha256": "b" * 64})
