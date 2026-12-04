"""Selection for the policy already applied to durable-small and critical Longhorn sources."""

from dataclasses import dataclass
from datetime import datetime, timezone

DAY = 86400


class Refused(ValueError):
    pass


def need(ok, msg):
    if not ok:
        raise Refused(msg)


@dataclass(frozen=True)
class Point:
    key: str
    captured: int
    checked: int

    @property
    def day(self):
        return datetime.fromtimestamp(self.captured, timezone.utc).date().isoformat()


def select(points, now, critical=False):
    ordered = sorted(points, key=lambda p: p.captured)
    need(
        len({p.key for p in ordered}) == len(ordered)
        and len({p.captured for p in ordered}) == len(ordered)
        and all(0 < p.captured <= p.checked <= now + 5 for p in ordered),
        "Ambiguous point or invalid receipt time",
    )
    latest = {}
    for p in ordered:
        latest[p.day] = p
    if len(latest) < 30 or not ordered or now - ordered[0].captured < 30 * DAY:
        return [], "history-building"
    seven = now - 7 * DAY
    recent = [p for p in ordered if p.captured > seven]
    earlier = [p for p in ordered if p.captured <= seven]
    if not earlier or not recent:
        return [], "missing-week"
    seq = [earlier[-1], *recent]
    maximum = 3600 if critical else 26 * 3600
    if now - ordered[-1].captured >= maximum or any(
        b.checked - a.captured >= maximum for a, b in zip(seq, seq[1:], strict=False)
    ):
        return [], "recovery-age-gap"
    keep = {p.key for p in list(latest.values())[-30:]}
    if critical:
        keep.add(next(iter(latest.values())).key)  # Preserve the first day's verified baseline.
        keep.update(p.key for p in ordered[-48:])
        # The seven-day continuity proof itself needs these receipts. Retain
        # their data and the preceding point so future native runs can recheck it.
        keep.update(p.key for p in seq)
    candidates = [p for p in ordered if p.key not in keep]
    return candidates[: 48 if critical else 2], "eligible" if candidates else "policy-covered"


def boundaries(ordered, drop):
    cut = {p.key for p in drop}
    kept = sorted((p for p in ordered if p.key not in cut), key=lambda p: p.captured)
    need(len({p.day for p in kept}) >= 30, "Incomplete retained daily baseline")
    return [kept[0], kept[-1]]
