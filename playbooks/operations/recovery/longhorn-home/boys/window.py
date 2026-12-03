"""Availability from immutable, UID-correlated home-archive receipts, in UTC seconds."""

WEEK = 7 * 86400


def summarize(receipts, now):
    newest = prior = None
    worst = recent = 0
    start = now - WEEK
    slots = set()
    for observed, captured in sorted(receipts):
        if not 0 < captured <= observed <= now:
            raise ValueError("Invalid home capture/receipt clock")
        if newest is not None:
            worst = max(worst, observed - newest)
            if observed > start:
                recent = max(recent, observed - newest)
        newest = max(newest or captured, captured)
        if observed <= start:
            prior = newest
        slots.add(captured // 1800)
    if newest is not None:
        worst = max(worst, now - newest)
        recent = max(recent, now - newest)
    covered = prior is not None
    continuous = bool(slots and set(range(max(slots) - 335, max(slots) + 1)) <= slots)
    return {
        "worst_independent_recovery_age_seconds": worst if receipts else None,
        "rolling_week_worst_recovery_age_seconds": recent if covered else None,
        "independent_week_has_preexisting_point": covered,
        "independent_336_half_hours": continuous,
        "independent_seven_day_rpo_baseline": covered and continuous and recent < 3600,
    }
