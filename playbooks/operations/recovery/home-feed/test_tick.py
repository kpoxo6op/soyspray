import json
import runpy
from pathlib import Path

import pytest

worker = runpy.run_path(str(Path(__file__).with_name("tick.py")))
WEEK = worker["WEEK"]
START = 1800000000
STAMP = "2027-01-15T08:00:00Z"
TOKEN = STAMP + ",stable,1,1799998620"


def plenty():
    return {k: {"used_bytes": 1000, "reserve_ok": True} for k in ("outer", "inner")}


def tick_with_space(*args):
    return worker["tick"](*args, plenty)


def healthy(status):
    return {
        "status": status,
        "coverage_complete": True,
        "strict_under_one_hour": True,
        "registration": TOKEN,
        "elapsed_seconds": WEEK,
    }


def test_unattended_lifecycle_publishes_only_aggregates(tmp_path):
    calls = []

    def probe(mode, token):
        calls.append(mode)
        if mode == "register":
            assert not token
            return healthy("registered")
        assert token == TOKEN
        return healthy("passed-seven-days" if mode == "verify" else "interim")

    tick = tick_with_space
    first = tick(tmp_path, START + 10, True, probe)
    assert first["registered"] and first["healthy"] and not first["week_ready"]
    assert tick(tmp_path, START + WEEK - 15, True, probe)["healthy"]
    assert tick(tmp_path, START + WEEK, True, probe)["week_ready"]
    assert tick(tmp_path, START + WEEK + 3600, True, probe)["week_ready"]
    assert calls.count("verify") == 1 and calls.count("register") == 1
    assert TOKEN not in (tmp_path / "published.json").read_text()
    assert (tmp_path / "published.json").stat().st_mode & 0o777 == 0o444
    assert (tmp_path / "state.json").stat().st_mode & 0o777 == 0o600
    assert (tmp_path / "week.json").stat().st_mode & 0o777 == 0o600
    stale = tick(tmp_path, START + WEEK + 7200, True, lambda *args: {"status": "unverified"})
    assert not stale["healthy"] and not stale["week_ready"] and stale["window_passed"]


def test_week_retries_bounded_without_replacing_registration(tmp_path):
    calls = []

    def probe(mode, token):
        calls.append(mode)
        if mode == "verify":
            return {
                "status": "insufficient-evidence",
                "coverage_complete": False,
                "elapsed_seconds": WEEK,
            }
        return healthy("registered" if mode == "register" else "interim")

    tick = tick_with_space
    tick(tmp_path, START, True, probe)
    for delay in (0, 300, 600, 3600):
        report = tick(tmp_path, START + WEEK + delay, True, probe)
        assert not report["healthy"] and not report["week_ready"]
    assert calls.count("verify") == 2 and calls.count("register") == 1
    assert not (tmp_path / "week.json").exists()


def test_suspension_registration_grace_and_bad_clock(tmp_path):
    tick = tick_with_space

    def absent(reason):
        return lambda *_: {"status": "unverified", "reason": reason}

    pre = tick(tmp_path, START, True, absent("home CronJob suspended"))
    assert not pre["registered"] and not pre["healthy"]
    pending = absent("no fresh completed scheduled home Job observed yet")
    assert tick(tmp_path, START + 10, True, pending)["healthy"]
    assert not tick(tmp_path, START + 3610, True, pending)["healthy"]
    assert not tick(tmp_path, START + 3620, False, lambda *_: pytest.fail("clock"))["healthy"]
    assert not tick(tmp_path, START - 10, True, lambda *_: pytest.fail("backwards"))["healthy"]
    assert "registration" not in json.loads((tmp_path / "state.json").read_text())


def test_expired_source_window_never_restarts_or_runs_long_range_query(tmp_path):
    tick = tick_with_space
    tick(tmp_path, START, True, lambda *args: healthy("registered"))

    def current(mode, token):
        assert mode == "recent" and token == TOKEN
        return healthy("interim")

    report = tick(tmp_path, START + 16 * 86400, True, current)
    assert not report["healthy"] and not report["week_ready"]
    assert (
        json.loads((tmp_path / "week.json").read_text())["result"]["status"]
        == "insufficient-evidence"
    )


def test_corrupt_raw_state_publishes_failed_aggregate(tmp_path):
    (tmp_path / "state.json").write_text("{")
    result = tick_with_space(tmp_path, START, True, lambda *_: pytest.fail("invalid state"))
    assert result["healthy"] is False


@pytest.mark.parametrize("inner,outer", [(False, True), (True, False), (False, False)])
def test_space_threshold_and_mount_failure_cannot_authorize_readiness(tmp_path, inner, outer):
    def low():
        return {
            "inner": {"used_bytes": 4, "reserve_ok": inner},
            "outer": {"used_bytes": 4, "reserve_ok": outer},
        }

    tick = worker["tick"]
    tick(tmp_path, START, True, lambda *_: healthy("registered"), plenty)
    result = tick(
        tmp_path,
        START + WEEK,
        True,
        lambda mode, _: healthy("passed-seven-days" if mode == "verify" else "interim"),
        low,
    )
    assert result["window_passed"] and not result["healthy"] and not result["week_ready"]
    assert result["capacity_verified"] and not result["space_ok"]

    def wrong_mount():
        raise ValueError("wrong device")

    result = tick(tmp_path, START + WEEK + 300, True, lambda *_: healthy("interim"), wrong_mount)
    assert not result["capacity_verified"] and not result["healthy"]


def test_capacity_uses_user_available_blocks_and_twenty_percent_threshold():
    sizes = runpy.run_path(str(Path(__file__).with_name("space.py")))["capacities"]
    assert sizes(1000, 225, 200, 4096)["reserve_ok"] is True
    assert sizes(1000, 225, 199, 4096)["reserve_ok"] is False
