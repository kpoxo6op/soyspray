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


def stamp(t):
    import datetime as dt

    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def gap(a, b):
    return {
        "status": "insufficient-evidence",
        "coverage_complete": False,
        "strict_under_one_hour": True,
        "from_utc": stamp(a),
        "through_utc": stamp(b),
        "elapsed_seconds": b - a,
        "observed_defect": {"kind": "scrape-gap", "from": a + 90, "at": a + 570},
        "uncovered_checks": 7,
    }


def registered(t, generation=1, slot=None):
    start_slot = t - (t - 420) % 1800 if slot is None else slot
    return {**healthy("registered"), "registration": f"{stamp(t)},stable,{generation},{start_slot}"}


def test_confirmed_gap_restarts_a_full_week_and_keeps_first_evidence(tmp_path):
    a, b = START, START + 600
    tick_with_space(tmp_path, a, True, lambda *_: healthy("registered"))
    original = gap(a, b)
    tick_with_space(tmp_path, b, True, lambda *_: original)
    assert not (tmp_path / "closed-window-1.json").exists()
    calls = []

    def confirm(mode, token, *bounds):
        calls.append((mode, token, bounds))
        return original

    failed = tick_with_space(tmp_path, b + 600, True, confirm)
    assert not failed["healthy"] and not failed["week_ready"]
    assert calls == [("recent", TOKEN, ()), ("confirm", TOKEN, (a, b))]
    terminal = tmp_path / "closed-window-1.json"
    archive = terminal.read_bytes()
    assert terminal.stat().st_mode & 0o777 == 0o400
    assert json.loads(archive)["result"]["confirmation"]["uncovered_checks"] == 7
    new = a + 4500

    def restart(mode, token):
        return registered(new) if mode == "register" else healthy("interim")

    pending = tick_with_space(tmp_path, new, True, restart)
    assert pending["healthy"] and not pending["week_ready"] and pending["observation_attempt"] == 2
    assert pending["baseline_at"] == new and pending["due_at"] == new + WEEK
    assert not tick_with_space(tmp_path, new + WEEK - 60, True, lambda *_: healthy("interim"))[
        "week_ready"
    ]

    def passed(mode, token):
        assert token == registered(new)["registration"]
        return healthy("passed-seven-days" if mode == "verify" else "interim")

    assert tick_with_space(tmp_path, new + WEEK, True, passed)["week_ready"]
    assert terminal.read_bytes() == archive and (tmp_path / "week-2.json").is_file()


def test_transient_or_backfilled_read_does_not_replace_a_registration(tmp_path):
    tick_with_space(tmp_path, START, True, lambda *_: healthy("registered"))
    tick_with_space(tmp_path, START + 600, True, lambda *_: gap(START, START + 600))

    def missing(*_):
        return {"status": "unverified", "reason": "API unavailable"}

    assert not tick_with_space(tmp_path, START + 1200, True, missing)["healthy"]

    def late(mode, token, *args):
        assert mode in ("recent", "confirm")
        return healthy("interim")

    tick_with_space(tmp_path, START + 4800, True, late)
    state = json.loads((tmp_path / "state.json").read_text())
    assert state["registration"] == TOKEN and "confirmation" not in state
    assert not (tmp_path / "closed-window-1.json").exists()


def test_changed_generation_requires_an_owned_job_after_detection(tmp_path):
    tick_with_space(tmp_path, START, True, lambda *_: healthy("registered"))

    def changed(mode, token):
        assert mode == "recent"
        return {"status": "unverified", "reason": "CronJob UID/generation changed"}

    detected = START + 600
    assert tick_with_space(tmp_path, detected, True, changed)["retry_pending"]

    def old_job(mode, token):
        return (
            registered(detected + 300, generation=2, slot=START)
            if mode == "register"
            else changed(mode, token)
        )

    assert not tick_with_space(tmp_path, detected + 300, True, old_job)["healthy"]
    ready = START + 3600

    def new_job(mode, token):
        return registered(ready, generation=2) if mode == "register" else changed(mode, token)

    report = tick_with_space(tmp_path, ready, True, new_job)
    assert report["observation_attempt"] == 2 and report["healthy"] and not report["week_ready"]


def test_backlog_after_offline_collector_scans_one_hour_and_retains_witness(tmp_path):
    tick_with_space(tmp_path, START, True, lambda *_: healthy("registered"))

    def probe(mode, token, *bounds):
        if mode == "recent":
            return {
                **healthy("interim"),
                "from_utc": stamp(START + 7200),
                "through_utc": stamp(START + 10800),
            }
        assert mode == "confirm" and bounds == (START, START + 3600)
        return gap(*bounds)

    tick_with_space(tmp_path, START + 10800, True, probe)
    pending = json.loads((tmp_path / "state.json").read_text())
    assert pending["reviewed_until"] == START + 3600 and pending["confirmation"]["bounds"] == [
        START,
        START + 3600,
    ]
