import runpy
from pathlib import Path

import pytest

gate = runpy.run_path(str(Path(__file__).with_name("check.py")))
cron = gate["CRON"]
week = gate["WEEK"]
start = 420 + 1800 * 100 + 300


def frame(slot, delay=0, completed=True):
    metrics = {"kube_job_owner": True, "kube_job_status_start_time": slot + delay}
    if completed:
        metrics.update(
            kube_job_status_completion_time=slot + delay + 10,
            kube_job_status_succeeded=1,
            kube_job_complete=1,
        )
    return {
        "": {"kube_cronjob_info": True, "kube_cronjob_spec_suspend": 0},
        f"{cron}-{slot // 60}": metrics,
    }


def series(end):
    frames = {}
    for t in range(start - 60, end + 1, 60):
        slot = (t - 430) // 1800 * 1800 + 420
        frames[t, "exporter", "pod"] = frame(slot)
    return frames


def test_seven_days_all_minute_boundaries():
    end = start + week
    evidence = gate["summarize"](series(end), start, end)
    assert evidence["elapsed_seconds"] == 604800
    assert evidence["minute_checks"] == 10081
    assert evidence["coverage_complete"] and evidence["strict_under_one_hour"]
    assert evidence["scheduled_slots"] == 336
    assert evidence["scheduled_slots_without_observed_success"] == 0
    assert evidence["max_recovery_age_upper_bound_seconds"] == 1860


def test_missing_raw_scrape_is_unknown_even_while_point_is_recent():
    end = start + 600
    frames = series(end)
    del frames[start + 180, "exporter", "pod"]
    evidence = gate["summarize"](frames, start, end)
    assert evidence["strict_under_one_hour"]
    assert not evidence["coverage_complete"]
    assert evidence["excess_scrape_gaps"] == 1


def test_running_job_and_labels_from_another_scrape_never_advance_the_point():
    t = start
    slot = start - 300
    a = frame(slot, completed=False)
    b = frame(slot)
    del b[f"{cron}-{slot // 60}"]["kube_job_owner"]
    evidence = gate["summarize"]({(t, "ksm1", "a"): a, (t, "ksm2", "b"): b}, start, t)
    assert not evidence["coverage_complete"]
    assert evidence["max_recovery_age_upper_bound_seconds"] is None


def test_missed_schedule_reported_separately_from_actual_age():
    first = start - 300
    end = first + 3660
    frames = {(t, "ksm", "pod"): frame(first, delay=180) for t in range(start - 60, end, 60)}
    frames[end, "ksm", "pod"] = frame(first + 3600)
    evidence = gate["summarize"](frames, start, end)
    assert evidence["coverage_complete"] and evidence["strict_under_one_hour"]
    assert evidence["scheduled_slots_without_observed_success"] == 1


def test_age_at_exact_hour_before_new_completion_is_a_failure():
    first = start - 300
    end = first + 3660
    frames = {(t, "ksm", "pod"): frame(first, delay=60) for t in range(start - 60, end, 60)}
    frames[end, "ksm", "pod"] = frame(first + 3600)
    evidence = gate["summarize"](frames, start, end)
    assert evidence["max_recovery_age_upper_bound_seconds"] == 3600
    assert not evidence["strict_under_one_hour"]


@pytest.mark.parametrize(
    "kind", ["absent", "suspended", "replaced-owner", "before-registration-slot"]
)
def test_missing_or_wrong_feed_fails_closed(kind):
    slot = start - 300
    data = frame(slot)
    if kind == "suspended":
        data[""]["kube_cronjob_spec_suspend"] = 1
    if kind == "replaced-owner":
        data[f"{cron}-{slot // 60}"]["kube_job_owner"] = False
    result = gate["summarize"](
        {(start, "x", "y"): data} if kind != "absent" else {},
        start,
        start,
        slot + 1800 if kind == "before-registration-slot" else slot,
    )
    assert not result["coverage_complete"] and not result["strict_under_one_hour"]


@pytest.mark.parametrize(
    ("mode", "elapsed", "generation", "code", "status"),
    [
        ("verify", week - 60, 1, 1, "interim"),
        ("inspect", 1800, 1, 0, "interim"),
        ("verify", week, 2, 1, "unverified"),
        ("verify", week + 3600, 1, 0, "passed-seven-days"),
    ],
)
def test_cli_requires_original_generation_and_full_window(
    monkeypatch, capsys, mode, elapsed, generation, code, status
):
    import json
    import sys

    main = gate["main"]
    env = main.__globals__
    monkeypatch.setattr(env["time"], "time", lambda: start + elapsed)
    monkeypatch.setitem(env, "kube", lambda *args: {"test": True})
    monkeypatch.setitem(env, "prom_url", lambda: "fixture")
    monkeypatch.setitem(env, "identity", lambda _: ("uid", generation))
    monkeypatch.setitem(
        env, "read_frames", lambda url, window_start, window_end: series(window_end)
    )
    registration = f"{gate['iso'](start)},uid,1,{start - 300}"
    monkeypatch.setattr(sys, "argv", ["check.py", mode, "--registration", registration])
    assert main() == code
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == status
    if status == "passed-seven-days":
        assert report["elapsed_seconds"] == week


def test_gap_witness_requires_two_actual_samples_inside_confirmed_bounds():
    frames = series(start + 600)
    del frames[start + 180, "exporter", "pod"]
    evidence = gate["summarize"](frames, start, start + 600)
    assert evidence["observed_defect"] == {
        "kind": "scrape-gap",
        "from": start + 120,
        "at": start + 240,
    }
    clipped = gate["summarize"](frames, start + 180, start + 600)
    assert not clipped["coverage_complete"] and clipped["observed_defect"] is None
