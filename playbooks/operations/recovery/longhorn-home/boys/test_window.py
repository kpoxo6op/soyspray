from window import WEEK, summarize

START = 1900000200


def test_old_gap_does_not_poison_later_clean_week():
    now = START + WEEK + 4 * 3600 + 600
    good = [(t + 120, t) for t in range(START + 3 * 3600, now, 1800)]
    result = summarize([(START + 120, START), *good], now)
    assert result["worst_independent_recovery_age_seconds"] > 3600
    assert result["rolling_week_worst_recovery_age_seconds"] == 1920
    assert result["independent_seven_day_rpo_baseline"]


def test_week_needs_boundary_coverage_and_current_source():
    now = START + WEEK + 600
    captures = [(t + 120, t) for t in range(START, now, 1800)]
    assert not summarize(captures[1:], now)["independent_seven_day_rpo_baseline"]
    assert not summarize(captures[:-2], now)["independent_seven_day_rpo_baseline"]
    assert not summarize(captures[:70] + captures[71:], now)["independent_seven_day_rpo_baseline"]
    # A late receipt at the window boundary must not backdate availability.
    late = [(START + 5000, START)] + captures[3:]
    assert not summarize(late, now)["independent_seven_day_rpo_baseline"]
