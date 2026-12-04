import copy

import pytest
from points import Stop, build, recover, valid_slot


def test_exact_base_and_changed_added_removed_documents():
    source = {"a": {"_id": "a", "_rev": "1-old", "value": 3}, "b": {"_id": "b", "_rev": "1-old"}}
    current = {"a": {"_id": "a", "_rev": "2-new", "value": 4}, "c": {"_id": "c", "_rev": "1-new"}}
    stamp = "202612040430"
    delta = build(source, current, "daily-obsidian-20261204", "base-digest", valid_slot(stamp) + 10)
    assert delta["removed"] == ["b"]
    assert recover(source, delta, stamp) == current
    wrong = copy.deepcopy(delta)
    wrong["changed"]["a"]["value"] = 5
    with pytest.raises(Stop):
        recover(source, wrong, stamp)
    with pytest.raises(Stop):
        recover(source, delta, "202612040500")


def test_no_change_points_reconstruct_without_storing_documents():
    source = {"a": {"_id": "a", "_rev": "1-ok", "value": "unchanged"}}
    stamp = "202612040400"
    delta = build(source, source, "daily-obsidian-20261204", "base", valid_slot(stamp))
    assert not delta["changed"] and not delta["removed"]
    assert recover(source, delta, stamp) == source


def test_recovery_age_counts_a_late_upload_even_with_no_missing_slot(tmp_path):
    import json

    from points import coverage, slot

    begin = valid_slot("202612040400")
    for i in range(340):
        captured = begin + i * 1800
        entry = {"captured": captured, "verified_at": captured + 5}
        (tmp_path / ("point-" + slot(captured) + ".json")).write_text(json.dumps(entry))
    end = captured + 10
    assert coverage(tmp_path, end)["seven_days_below_one_hour"]
    path = tmp_path / ("point-" + slot(begin + 100 * 1800) + ".json")
    row = json.loads(path.read_text())
    row["verified_at"] += 1900
    path.write_text(json.dumps(row))
    assert not coverage(tmp_path, end)["seven_days_below_one_hour"]
