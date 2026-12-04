from types import SimpleNamespace
from unittest.mock import Mock, patch

import fresh as f
import pytest

AFTER = "2026-12-04T08:00:00Z"
BID = "20261204T080500"
TLI = 29
X = f.Fresh("b" * 32)
IDENTITY = {
    "source_uid": X.uid,
    "system": X.system,
    "timeline": TLI,
    "after": AFTER,
    "home_uid": "standby",
    "schedule_uid": "schedule",
    "store_uid": "store",
}


def daily():
    return {
        "metadata": {
            "name": "daily-owned",
            "uid": "daily-uid",
            "labels": {"cnpg.io/scheduled-backup": X.server + "-daily"},
            "ownerReferences": [
                {"kind": "ScheduledBackup", "name": X.server + "-daily", "uid": "schedule"}
            ],
        },
        "spec": {
            "cluster": {"name": X.server},
            "method": "plugin",
            "pluginConfiguration": {"name": f.p.PLUGIN},
        },
        "status": {
            "phase": "completed",
            "startedAt": "2026-12-04T08:05:00Z",
            "stoppedAt": "2026-12-04T08:05:12Z",
            "backupId": BID,
            "pluginMetadata": {"clusterUID": "standby", "timeline": "29", "name": f.p.PLUGIN},
            "beginWal": "0000001D0000000000000002",
            "endWal": "0000001D0000000000000003",
            "endLSN": "0/3100000",
        },
    }


def test_scheduled_selection_excludes_old_base_and_wrong_source():
    assert f.daily_eligible(daily(), X, IDENTITY)
    for key, value in [
        ("home_uid", "different"),
        ("schedule_uid", "other"),
        ("timeline", 28),
        ("after", "2026-12-04T08:08:00Z"),
    ]:
        assert not f.daily_eligible(daily(), X, IDENTITY | {key: value})


def test_existing_daily_is_pinned_without_creating_a_backup(monkeypatch):
    import json

    receipt = {}
    monkeypatch.setattr(f, "record", receipt.get)
    monkeypatch.setattr(f, "save", lambda k, v: receipt.__setitem__(k, v))
    monkeypatch.setattr(f.p, "get", lambda *args: daily())

    def kube(*args, **kw):
        assert args[0] == "get"
        return json.dumps({"items": [daily()]})

    monkeypatch.setattr(f.p, "kube", kube)
    intent = f.request_base(X, IDENTITY)
    assert intent["daily_uid"] == "daily-uid"
    assert f.request_base(X, IDENTITY) == intent
    assert f.completed(X, intent)["id"] == BID


def test_pending_or_missing_daily_never_creates_a_point(monkeypatch):
    monkeypatch.setattr(f, "record", lambda key: None)

    def missing(*args, **kw):
        assert args[0] == "get"
        return '{"items":[]}'

    monkeypatch.setattr(f.p, "kube", missing)
    with pytest.raises(RuntimeError, match="No completed scheduled"):
        f.request_base(X, IDENTITY)


def test_marker_requires_new_committed_transaction_after_completed_base():
    base = {"id": BID, "end_lsn": "0/40", "stopped": "2026-12-04T08:05:12Z"}
    gate = {"time": "2026-12-04T08:05:15.000000Z", "xmax": 2**32 + 44}
    h = "a" * 64
    nonce = "c" * 32
    with patch.object(f, "sql", return_value="2026-12-04T08:05:19.000000Z|" + h + "|0/50") as query:
        x = SimpleNamespace(ns="authentik", primary="pod", db="authentik")
        m = f.capture_marker(x, base, gate, nonce)
        assert m["base"] == BID and m["lsn"] == "0/50"
        statement = query.call_args.args[-1]
        assert "xmin::text::bigint >= 44" in statement and "pg_snapshot_xmax" in statement
        assert "event_uuid" not in statement and "pg_current_wal_insert_lsn()" in statement
        query.return_value = "f"
        assert not f.has_marker(x, "isolated", "new-pod", m)
        assert query.call_args.args[1:3] == ("isolated", "new-pod")
    with (
        patch.object(f, "sql", return_value="2026-12-04T08:05:02.000000Z|" + h + "|0/50"),
        pytest.raises(RuntimeError),
    ):
        f.capture_marker(x, base, gate, nonce)


def test_stop_requires_sealed_wal_strictly_after_commit_and_through_target_coverage():
    x = Mock(ns="authentik", primary="source-primary", system=X.system)
    b = {
        "id": BID,
        "begin": "0000001D0000000000000002",
        "end": "0000001D0000000000000003",
        "end_lsn": "0/3100000",
    }
    vals = {
        "begin_wal": b["begin"],
        "end_wal": b["end"],
        "end_xlog": b["end_lsn"],
        "cluster_size": "12",
    }
    x.archive_catalog.return_value = (vals, "prefix/", TLI, 2**24)
    x.archive_signing.return_value = (("a", "b", "c"), "local-ca")
    with patch.object(f.p, "signed_request", return_value=("", "404")):
        assert f.choose_target(x, b, {"lsn": "0/3400000"}, TLI) is None
        x.base_coverage.assert_not_called()
    with (
        patch.object(f.p, "signed_request", return_value=("", "200")),
        patch.object(f.p, "sealed_target", return_value="0/3500000") as select,
        patch.object(f.p, "pgdata_bytes", return_value=1024),
    ):
        assert f.choose_target(x, b, {"lsn": "0/3400000"}, TLI) == "0/3500000"
        assert select.call_args.args[2] == "0/3400000"
        x.base_coverage.assert_called_once_with(BID, through_lsn="0/3500000")
        select.return_value = "0/3400000"
        with pytest.raises(RuntimeError):
            f.choose_target(x, b, {"lsn": "0/3400000"}, TLI)


def test_marker_mismatch_makes_restored_sql_proof_fail():
    x = f.Fresh("e" * 32)
    x.marker = {}
    with (
        patch.object(f.p.Pilot, "recovered_sql", return_value={"application_row_exists": True}),
        patch.object(f, "has_marker", return_value=False),
        pytest.raises(RuntimeError),
    ):
        x.recovered_sql("scratch", "0/70", TLI)


def test_source_marker_queries_are_read_only_and_have_database_time_limits():
    with patch.object(f.p, "sql", return_value="t") as query:
        assert f.sql(X, X.ns, "pod", "SELECT TRUE") == "t"
        statement = query.call_args.args[-1]
        assert statement.startswith("BEGIN READ ONLY;") and statement.endswith(
            "SELECT TRUE; COMMIT"
        )
        assert "statement_timeout='5s'" in statement and "lock_timeout='1s'" in statement
