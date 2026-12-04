import importlib.util
import sys
from pathlib import Path

name = "home_recovery_retention_policy"
spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name("policy.py"))
p = importlib.util.module_from_spec(spec)
sys.modules[name] = p
spec.loader.exec_module(p)
BASE = 1800000000 // p.DAY * p.DAY


def sample(n, step):
    return [p.Point(str(i), BASE + step * i, BASE + step * i + 8) for i in range(n)]


def test_daily_holds_exactly_thirty_verified_dates():
    rows = sample(32, p.DAY)
    out, status = p.select(rows, rows[-1].checked)
    assert status == "eligible" and out == rows[:2]
    assert p.boundaries(rows, out) == [rows[2], rows[-1]]
    assert not p.select(rows[:29], rows[28].checked)[0]


def test_critical_preserves_recent_and_every_daily_boundary():
    rows = sample(48 * 32, 1800)
    drop, _ = p.select(rows, rows[-1].checked, True)
    assert len(drop) == 48
    assert not set(drop).intersection(rows[-48:])
    assert len({v.day for v in rows if v not in drop}) >= 30
    incomplete = rows[:-12] + rows[-9:]
    assert p.select(incomplete, rows[-1].checked, True) == ([], "recovery-age-gap")


def test_critical_rotation_remains_eligible_across_many_real_windows():
    rows = sample(48 * 32, 1800)
    counter = len(rows)
    for _ in range(60):
        now = rows[-1].checked
        for _ in range(2):
            drop, reason = p.select(rows, now, True)
            assert reason in ("eligible", "policy-covered", "history-building")
            retiring = {pt.key for pt in drop}
            rows = [pt for pt in rows if pt.key not in retiring]
        rows.extend(
            p.Point(str(i), BASE + 1800 * i, BASE + 1800 * i + 8)
            for i in range(counter, counter + 48)
        )
        counter += 48
    assert len(rows) < 450
