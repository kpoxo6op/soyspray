import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paired as m
from policy import Refused


def test_utc_dump_time_matches_zoned_snapshot():
    assert m.epoch("2026-12-04 05:37:11") == m.epoch("2026-12-04T05:37:11Z")


def test_only_complete_set_in_one_snapshot_can_be_compacted():
    base = 1800000000 // 86400 * 86400 + 420

    def row(i, t):
        return {
            "id": f"{i:064x}",
            "paths": sorted(m.PATHS),
            "hostname": "immich",
            "tags": ["restore-candidate"],
            "time": datetime.fromtimestamp(base + t, timezone.utc).isoformat(),
        }

    historical = [row(i, i * 86400) for i in range(30)]
    recent = [row(100 + i, 30 * 86400 + i * 1800) for i in range(48)]
    now = base + 30 * 86400 + 47 * 1800 + 60
    points = m.inventory(historical + recent, now)
    assert m.mature(points, now)
    assert not m.mature(m.inventory(recent, now), now)
    assert not m.mature(m.inventory(historical + recent[1:], now), now)
    foreign = row(999, 0)
    foreign["paths"] = ["/backup/database"]
    with pytest.raises(Refused):
        m.inventory([foreign], now)
