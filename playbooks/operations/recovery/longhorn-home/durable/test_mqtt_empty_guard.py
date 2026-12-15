"""Admission rejects a changed attempt or any unaccounted receiver object."""

import copy
import hashlib
import json
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
from mqtt_empty_guard import (  # noqa: E402
    admit,
    receiver_prefix,
    retained_scratch_class,
)
from pilot import PilotError  # noqa: E402


def test_reconcile_submission_checks_before_create_and_on_resume(monkeypatch):
    from types import SimpleNamespace

    import mqtt_empty_guard as guard

    monkeypatch.setitem(sys.modules, "operation", SimpleNamespace(TARGET="home"))
    reservation = {"attempt": "a" * 32}
    tree = {"clone": "clone", "sha256": "b" * 64, "csi-sha256": "c" * 64, "csi-publisher": ""}
    tickets = {"source-tree": tree, "source-point": {"source": "source"}}
    op = SimpleNamespace(labels={"owner": "proof"}, ticket=lambda name: tickets.get(name))
    check = Mock()
    prepare = Mock(return_value=reservation)
    submit = Mock(return_value={"metadata": {"uid": "retry"}})
    monkeypatch.setattr(guard, "check_locked", check)
    monkeypatch.setattr(guard, "prepare_retry", prepare)
    monkeypatch.setattr(guard, "submit_once", submit)

    guard.reconcile_submission(op, tickets["source-point"])
    assert check.call_args_list == [
        ((op, tickets["source-point"]), {}),
        ((op, tickets["source-point"]), {"submitted": True}),
    ]
    assert submit.call_count == 1

    submit.reset_mock()
    check.reset_mock(side_effect=True)
    check.side_effect = PilotError("changed live evidence")
    with pytest.raises(PilotError):
        guard.reconcile_submission(op, tickets["source-point"])
    submit.assert_not_called()

    check.side_effect = None
    check.reset_mock()
    prepare.reset_mock()
    tickets.update({"mqtt-retry-submission": {"point": "retry"}, "mqtt-retry-intent": reservation})
    guard.reconcile_submission(op, tickets["source-point"])
    prepare.assert_not_called()
    assert all(call.kwargs == {"submitted": True} for call in check.call_args_list)


def test_retained_class_rejects_other_proofs_and_replaced_bindings():
    labels = {"owner": "original"}
    sc = {
        "metadata": {"name": "clone", "uid": "sc-uid", "labels": labels},
        "provisioner": "driver.longhorn.io",
    }
    pvc = {
        "metadata": {"uid": "claim-uid", "labels": labels},
        "spec": {"storageClassName": "clone", "volumeName": "pv"},
    }
    pv = {
        "metadata": {"name": "pv"},
        "spec": {"storageClassName": "clone", "claimRef": {"uid": "claim-uid"}},
    }
    assert retained_scratch_class([sc], pvc, pv, labels, "sc-uid") == "clone"
    with pytest.raises(PilotError):
        retained_scratch_class([sc, sc], pvc, pv, labels, "sc-uid")
    with pytest.raises(PilotError):
        retained_scratch_class([sc], pvc, pv, labels, "replaced")
    changed = copy.deepcopy(pv)
    changed["spec"]["claimRef"]["uid"] = "replacement"
    with pytest.raises(PilotError):
        retained_scratch_class([sc], pvc, changed, labels, "sc-uid")


def test_restore_binding_requires_pinned_archive_and_live_claim():
    from types import SimpleNamespace

    from mqtt_empty_guard import retained_restore_class

    archive = {"uid": "backup", "url": "s3://exact-archive"}
    receipt = {"backup-uid": "backup", "class-uid": "sc", "claim-uid": "pvc", "handle": "vol"}
    labels = {"owner": "proof"}
    sc = {
        "metadata": {"name": "ns-retry-restore", "uid": "sc", "labels": labels},
        "provisioner": "driver.longhorn.io",
        "parameters": {"fromBackup": archive["url"]},
    }
    pvc = {"metadata": {"uid": "pvc", "labels": labels}}
    op = SimpleNamespace(
        ns="ns",
        labels=labels,
        ticket=lambda _: receipt,
        api=SimpleNamespace(get=lambda *args: pvc),
        volume=lambda *args: "vol",
    )
    assert retained_restore_class(op, [sc], archive) == "vol"
    changed = copy.deepcopy(sc)
    changed["parameters"]["fromBackup"] = "s3://other"
    with pytest.raises(PilotError):
        retained_restore_class(op, [changed], archive)
    with pytest.raises(PilotError):
        retained_restore_class(op, [sc, sc], archive)
    pvc["metadata"]["uid"] = "replaced"
    with pytest.raises(PilotError):
        retained_restore_class(op, [sc], archive)


def test_retry_labels_preserve_both_original_digests():
    from mqtt_empty_guard import retry_store_labels

    tree = {"sha256": "a" * 64, "csi-sha256": "b" * 64, "csi-publisher": ""}
    labels = retry_store_labels({"source": "source"}, tree, "attempt")
    assert labels["soyspray-sha256"] == tree["sha256"]
    assert labels["soyspray-csi-sha256"] == tree["csi-sha256"]
    assert labels["soyspray-csi-publisher"] == "unknown"
    with pytest.raises(PilotError):
        retry_store_labels({}, {**tree, "sha256": ""}, "attempt")
    with pytest.raises(PilotError):
        retry_store_labels({}, {**tree, "csi-publisher": "other"}, "attempt")


def test_locked_check_rejects_replaced_clone_or_changed_topology(monkeypatch):
    from types import SimpleNamespace

    import mqtt_empty_guard as guard

    operation = SimpleNamespace(
        LH="longhorn",
        TARGET="home",
        TAG="tag",
        path=lambda _: "/classes",
        stable_identity=lambda *_: ("engine", "replica"),
    )
    monkeypatch.setitem(sys.modules, "operation", operation)

    clone = "pvc-449f399f-2e46-4882-aa15-7424d7a49bcd"
    rec = {"source": "pvc-source", "point": "snap-source"}
    fingerprint = hashlib.sha256(json.dumps(("engine", "replica")).encode()).hexdigest()
    tickets = {
        "source-point": rec,
        "source-tree": {
            "clone": clone,
            "csi-publisher": "",
            "csi-sha256": "a" * 64,
            "sha256": "b" * 64,
        },
        "backup-intent": {
            "clone": clone,
            "topology": fingerprint,
            "snapshot-uid": "snap-uid",
        },
        "backup-object": {"uid": "failed"},
        "clone-engine": {"clone": clone, "topology": fingerprint},
    }
    volume = {
        "spec": {
            "dataSource": "snap://pvc-source/snap-source",
            "cloneMode": "full-copy",
        },
        "status": {
            "cloneStatus": {
                "state": "completed",
                "sourceVolume": "pvc-source",
                "snapshot": "snap-source",
            }
        },
    }
    op = Mock(ns="proof", point="backup-proof", labels={"owner": "proof"})
    op.ticket.side_effect = tickets.get
    op.volume.return_value = clone
    snapshot = {
        "metadata": {"uid": "snap-uid"},
        "spec": {"volume": clone},
        "status": {"readyToUse": True},
    }
    sc = {
        "metadata": {"name": "proof-clone", "uid": "sc-uid", "labels": op.labels},
        "provisioner": "driver.longhorn.io",
    }
    pvc = {
        "metadata": {"uid": "claim-uid", "labels": op.labels},
        "spec": {"storageClassName": "proof-clone", "volumeName": clone},
    }
    pv = {
        "metadata": {"name": clone},
        "spec": {"storageClassName": "proof-clone", "claimRef": {"uid": "claim-uid"}},
    }
    op.api.request.return_value = {"items": [sc]}
    op.api.get.side_effect = lambda kind, *args: {
        "Volume": volume,
        "Snapshot": snapshot,
        "PersistentVolumeClaim": pvc,
        "PersistentVolume": pv,
    }.get(kind, {"present": True})
    monkeypatch.setattr(operation, "stable_identity", lambda *_: ("engine", "replica"))
    monkeypatch.setattr(guard, "list_receiver", lambda _: {})
    monkeypatch.setattr(guard, "admit", lambda *args: {"failed_uid": "failed"})
    assert guard.check_locked(op, rec)["failed_uid"] == "failed"
    snapshot["metadata"]["uid"] = "replaced"
    with pytest.raises(PilotError, match="snapshot"):
        guard.check_locked(op, rec)
    snapshot["metadata"]["uid"] = "snap-uid"
    op.volume.return_value = "pvc-replaced"
    with pytest.raises(PilotError, match="binding"):
        guard.check_locked(op, rec)
    op.volume.return_value = clone
    monkeypatch.setattr(operation, "stable_identity", lambda *_: ("other", "replica"))
    with pytest.raises(PilotError, match="topology"):
        guard.check_locked(op, rec)
    monkeypatch.setattr(operation, "stable_identity", lambda *_: ("engine", "replica"))
    result = {"failed_uid": "failed", "clone": clone, "point": "original", "prefix": "prefix"}
    tickets.update(
        {
            "mqtt-retry-intent": {
                **result,
                "point": "retry",
                "original-point": "original",
                "attempt": "a",
                "scratch-class-uid": "sc-uid",
            },
            "mqtt-retry-submission": {"point": "retry", "attempt": "a"},
            "mqtt-retry-object": {"uid": "retry-uid", "attempt": "a"},
        }
    )
    monkeypatch.setattr(guard, "failed_attempt", lambda *args: result)
    monkeypatch.setattr(guard, "submitted_retry", lambda *args: True)
    monkeypatch.setattr(guard, "list_receiver", Mock(side_effect=AssertionError("must not list")))
    assert guard.check_locked(op, rec, submitted=True)["failed_uid"] == "failed"
    del tickets["mqtt-retry-object"]
    assert guard.check_locked(op, rec, submitted=True)["failed_uid"] == "failed"
    previous_get = op.api.get.side_effect
    op.api.get.side_effect = lambda kind, *args: (
        None if kind == "Backup" and args[0] == "retry" else previous_get(kind, *args)
    )
    with pytest.raises(PilotError, match="outcome unresolved"):
        guard.check_locked(op, rec, submitted=True)
    op.api.get.side_effect = previous_get
    tickets["mqtt-retry-intent"]["scratch-class-uid"] = "replaced"
    with pytest.raises(PilotError, match="reservation"):
        guard.check_locked(op, rec, submitted=True)
    tickets["mqtt-retry-intent"]["scratch-class-uid"] = "sc-uid"
    restore = {"metadata": {"name": "proof-retry-restore"}}
    op.api.request.return_value = {"items": [sc, restore]}
    verify_restore = Mock()
    monkeypatch.setattr(guard, "retained_restore_class", verify_restore)
    with pytest.raises(PilotError, match="before retry"):
        guard.check_locked(op, rec)
    guard.check_locked(op, rec, submitted=True)
    assert verify_restore.call_count == 2
    verify_restore.side_effect = PilotError("binding changed")
    with pytest.raises(PilotError, match="binding changed"):
        guard.check_locked(op, rec, submitted=True)


def test_empty_receiver_and_attempt_are_both_required():
    clone = "pvc-449f399f-2e46-4882-aa15-7424d7a49bcd"
    point = "backup-lh-home-mqtt-409bc7ab6cf6"
    attempt = "0080011bcd4e40a8a58f29eb48941529"
    labels = {"backup-volume": clone, "backup-target": "seagate-home"}
    intent = {"clone": clone, "point": point, "attempt": attempt}
    ticket = {"uid": "original", "attempt": attempt}
    backup = {
        "metadata": {"name": point, "uid": "original", "labels": labels},
        "spec": {
            "snapshotName": point,
            "labels": {
                "soyspray-attempt": attempt,
                "soyspray-clone": clone,
                "soyspray-csi-publisher": "",
            },
        },
        "status": {
            "state": "Error",
            "progress": 0,
            "error": "invalid empty value for label with key soyspray-csi-publisher",
        },
    }
    listing = {"Prefix": receiver_prefix(clone), "IsTruncated": False, "KeyCount": 0}
    assert admit(backup, intent, ticket, labels, listing)["failed_uid"] == "original"
    for replacement in (
        {**listing, "IsTruncated": True},
        {**listing, "KeyCount": 1, "Contents": [{"Key": "block"}]},
        {**listing, "Prefix": "wrong"},
    ):
        with pytest.raises(PilotError):
            admit(backup, intent, ticket, labels, replacement)
    altered = copy.deepcopy(backup)
    altered["metadata"]["uid"] = "replacement"
    with pytest.raises(PilotError):
        admit(altered, intent, ticket, labels, listing)


def test_retry_reservation_is_restartable_and_rejects_changed_scratch(monkeypatch):
    import mqtt_empty_guard as guard

    result = {
        "failed_uid": "failed",
        "clone": "clone",
        "point": "backup-original",
        "scratch-class-uid": "class",
    }
    monkeypatch.setattr(guard, "check_locked", lambda *_: result)
    tickets = {}

    def ticket(name, values=None):
        if values is not None:
            tickets.setdefault(name, values)
        return tickets.get(name)

    op = Mock(point="backup-original")
    op.ticket.side_effect = ticket
    first = guard.reserve_retry(op, {})
    assert first == guard.reserve_retry(op, {})
    assert first["original-point"] == "backup-original"
    assert first["point"] == "backup-original-retry"
    result["scratch-class-uid"] = "replacement"
    with pytest.raises(PilotError, match="reservation"):
        guard.reserve_retry(op, {})


def test_submitted_retry_requires_pinned_identity_even_when_receiver_is_nonempty():
    from mqtt_empty_guard import submitted_retry

    reservation = {
        "point": "retry",
        "original-point": "original",
        "attempt": "a",
        "clone": "clone",
    }
    ticket = {"uid": "retry-uid", "attempt": "a"}
    labels = {"backup-volume": "clone"}
    stored = {
        "soyspray-attempt": "a",
        "soyspray-clone": "clone",
        "soyspray-csi-publisher": "unknown",
        "soyspray-csi-sha256": "a" * 64,
    }
    backup = {
        "metadata": {"name": "retry", "uid": "retry-uid", "labels": labels},
        "spec": {
            "snapshotName": "original",
            "backupMode": "incremental",
            "labels": stored,
        },
    }
    assert submitted_retry(backup, reservation, ticket, labels, stored) == backup
    replaced = copy.deepcopy(backup)
    replaced["metadata"]["uid"] = "other"
    with pytest.raises(PilotError):
        submitted_retry(replaced, reservation, ticket, labels, stored)
    with pytest.raises(PilotError):
        submitted_retry(None, reservation, ticket, labels, stored)
    bad = {**stored, "soyspray-csi-sha256": ""}
    backup["spec"]["labels"] = bad
    with pytest.raises(PilotError):
        submitted_retry(backup, reservation, ticket, labels, bad)


def test_interrupted_create_never_automatically_submits_twice(monkeypatch):
    from types import SimpleNamespace

    from mqtt_empty_guard import submit_once

    monkeypatch.setitem(sys.modules, "operation", SimpleNamespace(LH="longhorn"))
    reservation = {"point": "retry", "original-point": "original", "attempt": "a", "clone": "clone"}
    labels = {"backup-volume": "clone"}
    stored = {
        "soyspray-attempt": "a",
        "soyspray-clone": "clone",
        "soyspray-csi-publisher": "unknown",
        "soyspray-csi-sha256": "a" * 64,
    }
    tickets = {}

    def ticket(name, value=None):
        if value is not None:
            tickets.setdefault(name, value)
        return tickets.get(name)

    api = Mock()
    api.get.return_value = None
    api.ensure.side_effect = TimeoutError("unknown create outcome")
    op = SimpleNamespace(api=api, ticket=ticket)
    with pytest.raises(TimeoutError):
        submit_once(op, reservation, labels, stored)
    with pytest.raises(PilotError, match="outcome unresolved"):
        submit_once(op, reservation, labels, stored)
    assert api.ensure.call_count == 1

    api.get.return_value = {
        "metadata": {"name": "retry", "uid": "uid", "labels": labels},
        "spec": {"snapshotName": "original", "backupMode": "incremental", "labels": stored},
    }
    assert submit_once(op, reservation, labels, stored)["metadata"]["uid"] == "uid"
    assert tickets["mqtt-retry-object"]["uid"] == "uid"
    api.get.return_value["metadata"]["uid"] = "replacement"
    with pytest.raises(PilotError, match="UID changed"):
        submit_once(op, reservation, labels, stored)
    assert api.ensure.call_count == 1


def test_prepare_retry_rejects_changed_strict_digest_before_reservation(monkeypatch):
    from types import SimpleNamespace

    import mqtt_empty_guard as guard

    tree = {"clone": "clone", "sha256": "a" * 64, "bytes": "1", "files": "1", "entries": "1"}
    observed = dict(tree)
    api = SimpleNamespace(get=Mock(return_value=None))
    op = SimpleNamespace(
        api=api,
        ns="proof",
        c={"mib": 1},
        labels={"owner": "proof"},
        ticket=lambda _: tree,
        digest=lambda *_: observed,
    )
    monkeypatch.setattr(guard, "check_locked", lambda *_, **kwargs: None)
    reserve = Mock(return_value={"attempt": "reserved"})
    monkeypatch.setattr(guard, "reserve_retry", reserve)
    monkeypatch.setitem(
        sys.modules,
        "operation",
        SimpleNamespace(
            space_for_receiver=lambda *_: None,
            MIB=1048576,
            reader_spec=lambda *_: {"safe": True},
            legacy_reader=lambda *_: False,
        ),
    )
    assert guard.prepare_retry(op, {}) == {"attempt": "reserved"}
    reserve.reset_mock()
    observed["sha256"] = "b" * 64
    with pytest.raises(PilotError):
        guard.prepare_retry(op, {})
    reserve.assert_not_called()
    observed["sha256"] = tree["sha256"]
    api.get.return_value = {
        "metadata": {"uid": "old-reader", "labels": {"owner": "foreign"}},
        "spec": {"safe": True},
    }
    with pytest.raises(PilotError, match="Foreign clone hash reader"):
        guard.prepare_retry(op, {})
    reserve.assert_not_called()


def test_refresh_removes_only_pinned_reader_then_rechecks(monkeypatch):
    from types import SimpleNamespace

    import mqtt_empty_guard as guard

    tree = {"clone": "clone", "sha256": "a" * 64, "bytes": "1", "files": "1", "entries": "1"}
    old = {
        "metadata": {"uid": "old", "resourceVersion": "7", "labels": {"owner": "proof"}},
        "spec": {"safe": True},
    }
    api = SimpleNamespace(get=Mock(side_effect=[old, None]), remove=Mock())
    op = SimpleNamespace(
        api=api,
        ns="proof",
        c={"mib": 1},
        labels={"owner": "proof"},
        ticket=lambda _: tree,
        digest=Mock(return_value=tree),
    )
    check = Mock()
    monkeypatch.setattr(guard, "check_locked", check)
    monkeypatch.setattr(guard, "reserve_retry", lambda *_: {"attempt": "reserved"})
    monkeypatch.setitem(
        sys.modules,
        "operation",
        SimpleNamespace(
            space_for_receiver=lambda *_: None,
            MIB=1048576,
            reader_spec=lambda *_: {"safe": True},
            legacy_reader=lambda *_: False,
        ),
    )
    assert guard.prepare_retry(op, {}) == {"attempt": "reserved"}
    api.remove.assert_called_once_with("Pod", "proof-clone-hash", "proof", op.labels, checked=old)
    assert check.call_count == 2
    op.digest.assert_called_once_with("clone", "clone")

    api.get.side_effect = [old, None]
    check.reset_mock()
    guard.release_clone_reader(op, {}, submitted=True)
    assert check.call_count == 2
    assert all(call.kwargs == {"submitted": True} for call in check.call_args_list)


def test_archive_rejects_changed_completed_digest_and_pins_exact_retry(monkeypatch):
    from types import SimpleNamespace

    import mqtt_empty_guard as guard
    import pilot

    monkeypatch.setitem(sys.modules, "operation", SimpleNamespace(LH="lh", TARGET="home"))
    tree = {"clone": "clone", "sha256": "a" * 64, "csi-sha256": "b" * 64, "csi-publisher": ""}
    reservation = {"point": "retry", "attempt": "c" * 32}
    tickets = {
        "source-tree": tree,
        "mqtt-retry-intent": reservation,
        "mqtt-retry-object": {"uid": "uid", "attempt": reservation["attempt"]},
    }

    def ticket(name, value=None):
        if value is not None:
            return tickets.setdefault(name, value)
        return tickets.get(name)

    op = SimpleNamespace(api=object(), labels={}, ticket=ticket)
    monkeypatch.setattr(guard, "check_locked", lambda *args, **kwargs: None)
    monkeypatch.setattr(guard, "submitted_retry", lambda *args: None)
    monkeypatch.setattr(pilot, "complete", lambda *args: True)
    labels = guard.retry_store_labels({}, tree, reservation["attempt"])
    obj = {"status": {"labels": labels, "url": "s3://archive"}}

    def fake_wait(api, kind, name, namespace, ready, seconds):
        assert ready(obj)
        return obj

    monkeypatch.setattr(pilot, "wait", fake_wait)
    assert guard.await_retry_archive(op, {})["uid"] == "uid"
    obj["status"]["labels"] = {**labels, "soyspray-sha256": "d" * 64}
    with pytest.raises(PilotError, match="strict digest"):
        guard.await_retry_archive(op, {})


def test_retry_restore_requires_exact_tree_and_distinct_pinned_archive(monkeypatch):
    from types import SimpleNamespace

    import mqtt_empty_guard as guard

    monkeypatch.setitem(sys.modules, "operation", SimpleNamespace(HANDLES=set()))
    clone = "pvc-11111111-1111-1111-1111-111111111111"
    restored = "pvc-22222222-2222-2222-2222-222222222222"
    tree = {
        "clone": clone,
        "sha256": "a" * 64,
        "csi-sha256": "b" * 64,
        "entries": "3",
        "files": "2",
        "bytes": "12",
    }
    archive = {"uid": "backup-uid", "url": "s3://archive", "attempt": "attempt"}
    records = {"source-tree": tree, "mqtt-retry-archive": archive}

    def ticket(name, value=None):
        return records.setdefault(name, value) if value is not None else records.get(name)

    op = SimpleNamespace(ticket=ticket)
    observed = {k: v for k, v in tree.items() if k != "clone"}
    assert guard.record_retry_restore(op, restored, observed, archive)["backup-uid"] == "backup-uid"
    with pytest.raises(PilotError, match="strict filesystem"):
        guard.record_retry_restore(op, restored, {**observed, "csi-sha256": "c" * 64}, archive)
    with pytest.raises(PilotError, match="distinct scratch"):
        guard.record_retry_restore(op, clone, observed, archive)
    with pytest.raises(PilotError, match="archive changed"):
        guard.record_retry_restore(op, restored, observed, {**archive, "uid": "other"})


def test_restore_creation_refuses_interrupted_attempt_before_any_storage(monkeypatch):
    from types import SimpleNamespace

    import mqtt_empty_guard as guard

    monkeypatch.setitem(
        sys.modules,
        "operation",
        SimpleNamespace(HANDLES=set(), LH="longhorn", MIB=1048576, TARGET="home", space=Mock()),
    )
    op = Mock()
    op.ns = "proof"
    op.ticket.side_effect = lambda name, *args: {
        "mqtt-retry-archive": {"uid": "backup", "url": "s3://archive"},
        "mqtt-retry-restore-creation": {"backup-uid": "backup", "url": "s3://archive"},
    }.get(name)
    monkeypatch.setattr(guard, "check_locked", Mock())
    with pytest.raises(PilotError, match="Interrupted restore creation"):
        guard.create_retry_restore(op, {})
    op.storage.assert_not_called()


def test_retry_filesystem_requires_restored_volume_before_digest(monkeypatch):
    from types import SimpleNamespace

    import mqtt_empty_guard as guard
    import pilot

    monkeypatch.setitem(sys.modules, "operation", SimpleNamespace(LH="longhorn"))
    op = Mock()
    op.ticket.side_effect = lambda name: {
        "mqtt-retry-archive": {"uid": "backup"},
        "mqtt-retry-restore-binding": {"handle": "scratch"},
    }.get(name)
    monkeypatch.setattr(guard, "check_locked", Mock())
    release = Mock()
    monkeypatch.setattr(guard, "release_clone_reader", release)
    record = Mock(return_value="receipt")
    monkeypatch.setattr(guard, "record_retry_restore", record)

    def incomplete(api, kind, name, namespace, ready):
        assert not ready({"status": {"restoreInitiated": True, "restoreRequired": True}})
        raise PilotError("restore incomplete")

    monkeypatch.setattr(pilot, "wait", incomplete)
    with pytest.raises(PilotError, match="restore incomplete"):
        guard.verify_retry_filesystem(op, {})
    op.digest.assert_not_called()
    release.assert_not_called()

    def complete(api, kind, name, namespace, ready):
        assert ready({"status": {"restoreInitiated": True, "restoreRequired": False}})

    monkeypatch.setattr(pilot, "wait", complete)
    assert guard.verify_retry_filesystem(op, {}) == "receipt"
    op.digest.assert_called_once_with("retry-restore", "scratch")
    record.assert_called_once()


def test_broker_requires_pinned_filesystem_and_rechecks_lineage(monkeypatch):
    from types import SimpleNamespace

    import mqtt_empty_guard as guard

    records = {
        "mqtt-retry-archive": {"uid": "backup"},
        "mqtt-retry-restore-binding": {"handle": "scratch", "backup-uid": "backup"},
        "mqtt-retry-restored": {"handle": "scratch", "backup-uid": "other"},
        "source-tree": {"sha256": "tree"},
        "broker-verified": {
            "backup-uid": "backup",
            "restore": "scratch",
            "tree": "tree",
            "source-uid": "source",
            "captured": "time",
        },
    }
    op = SimpleNamespace(ticket=records.get)
    check = Mock()
    broker = Mock()
    monkeypatch.setattr(guard, "check_locked", check)
    monkeypatch.setattr(guard, "record_retry_restore", Mock())
    monkeypatch.setitem(sys.modules, "mosquitto", SimpleNamespace(broker_check=broker))
    selected = {"source-uid": "source", "captured": "time"}
    with pytest.raises(PilotError, match="pinned filesystem"):
        guard.verify_retry_broker(op, selected)
    broker.assert_not_called()
    records["mqtt-retry-restored"]["backup-uid"] = "backup"
    assert guard.verify_retry_broker(op, selected) == records["broker-verified"]
    assert check.call_count == 3
    broker.assert_called_once_with(
        op,
        "scratch",
        records["mqtt-retry-archive"],
        selected,
        records["source-tree"],
        role="retry-restore",
    )
    records["broker-verified"]["backup-uid"] = "replaced"
    with pytest.raises(PilotError, match="broker proof"):
        guard.verify_retry_broker(op, selected)
