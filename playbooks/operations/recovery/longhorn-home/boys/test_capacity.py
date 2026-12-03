from pathlib import Path

import pytest


def test_preflight_reserves_physical_space_and_realistic_stage_duration(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from capacity import GIB, LIMIT, MIB, budget
    from pilot import PilotError

    assert budget(0, 14 * GIB, 15 * GIB, 500 * GIB, 1600 * GIB, 0) == 1536 * 2 * MIB
    assert budget(48, 14 * GIB, 15 * GIB, 500 * GIB, 1600 * GIB, 0) > GIB
    for args in (
        (LIMIT, 14 * GIB, 15 * GIB, 500 * GIB, 1600 * GIB, 0),
        (1, 4 * GIB, 15 * GIB, 500 * GIB, 1600 * GIB, 0),
        (1, 14 * GIB, 15 * GIB, 350 * GIB, 1600 * GIB, 0),
        (1, 14 * GIB, 15 * GIB, 500 * GIB, 1600 * GIB, 32 * MIB),
    ):
        with pytest.raises(PilotError):
            budget(*args)
