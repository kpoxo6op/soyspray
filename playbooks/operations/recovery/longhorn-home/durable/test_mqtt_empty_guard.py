"""Admission rejects a changed attempt or any unaccounted receiver object."""

import copy
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
from mqtt_empty_guard import admit, receiver_prefix  # noqa: E402
from pilot import PilotError  # noqa: E402


def test_empty_receiver_and_attempt_are_both_required():
    clone = "pvc-449f399f-2e46-4882-aa15-7424d7a49bcd"
    point = "backup-lh-home-mqtt-409bc7ab6cf6"
    attempt = "0080011bcd4e40a8a58f29eb48941529"
    labels = {"backup-volume": clone, "backup-target": "seagate-home"}
    intent = {"clone": clone, "point": point, "attempt": attempt}
    ticket = {"uid": "original", "attempt": attempt}
    backup = {
        "metadata": {"name": point, "uid": "original", "labels": labels},
        "spec": {
            "snapshotName": point,
            "labels": {
                "soyspray-attempt": attempt,
                "soyspray-clone": clone,
                "soyspray-csi-publisher": "",
            },
        },
        "status": {
            "state": "Error",
            "progress": 0,
            "error": "invalid empty value for label with key soyspray-csi-publisher",
        },
    }
    listing = {"Prefix": receiver_prefix(clone), "IsTruncated": False, "KeyCount": 0}
    assert admit(backup, intent, ticket, labels, listing)["failed_uid"] == "original"
    for replacement in (
        {**listing, "IsTruncated": True},
        {**listing, "KeyCount": 1, "Contents": [{"Key": "block"}]},
        {**listing, "Prefix": "wrong"},
    ):
        with pytest.raises(PilotError):
            admit(backup, intent, ticket, labels, replacement)
    altered = copy.deepcopy(backup)
    altered["metadata"]["uid"] = "replacement"
    with pytest.raises(PilotError):
        admit(altered, intent, ticket, labels, listing)
