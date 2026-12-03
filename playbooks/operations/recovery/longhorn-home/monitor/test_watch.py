from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest
from watch import first_due, lease, native_timer, runway


def test_boundary_and_enrollment():
    now = datetime(2026, 12, 3, 4, 24, tzinfo=timezone.utc)
    assert first_due(now) == now.replace(hour=17, minute=20)
    assert first_due(now.replace(hour=20)) == now.replace(hour=17, minute=20) + timedelta(days=1)
    assert runway(now, 0, "boys", now)
    assert not runway(now, 1200, "boys", now)
    assert not runway(now, 25, "mqtt", now)
    assert not runway(now, 1, "mqtt", now + timedelta(days=25))


def test_foreign_lease_is_preserved():
    api = Mock()
    api.request.return_value = {"metadata": {"labels": {}}, "spec": {}}
    with pytest.raises(ValueError, match="Foreign"):
        lease(api, "boys", "scheduler", datetime.now(timezone.utc))
    assert api.request.call_count == 1


def test_scheduler_stopped_or_missed(monkeypatch):
    now = datetime(2026, 12, 3, 4, 24, tzinfo=timezone.utc)
    vals = iter(["Thu 2026-12-03 04:00:00 UTC", "enabled", "active", "success"])
    monkeypatch.setattr("watch.subprocess.run", lambda *a, **kw: Mock(stdout=next(vals)))
    assert not native_timer("test-shadow", 600, now)
