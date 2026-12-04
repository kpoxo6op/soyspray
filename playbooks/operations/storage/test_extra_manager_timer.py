from datetime import datetime, timezone

import pytest
from retire_extra_manager_timer import SCHEDULES, clear_window, webhook_lock_safe


@pytest.mark.parametrize(
    ("time", "available"),
    [
        ("09:23", True),
        ("09:25", False),
        ("09:31", False),
        ("09:33", True),
        ("14:13", False),
        ("15:42", False),
        ("23:58", False),
    ],
)
def test_guard_allows_replacement_between_active_schedules(time, available):
    instant = datetime.fromisoformat("2026-12-04T" + time).replace(tzinfo=timezone.utc)
    assert clear_window(instant, SCHEDULES) is available


def test_guard_refuses_unknown_schedule():
    with pytest.raises(RuntimeError):
        clear_window(datetime.now(timezone.utc), SCHEDULES | {"*/2 * * * *"})


@pytest.mark.parametrize(
    ("holder", "action", "allowed"),
    [
        (None, "inspect", True),
        ("", "verify", True),
        ("node-0", "evict", True),
        ("node-2", "evict", False),
        ("node-2", "verify", True),
        ("unknown", "verify", False),
    ],
)
def test_webhook_initialization_lease(holder, action, allowed):
    assert webhook_lock_safe(holder, action) is allowed
