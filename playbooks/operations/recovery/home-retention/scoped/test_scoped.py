import hashlib
import io
import sys
from datetime import datetime, timedelta, timezone
from fnmatch import fnmatchcase
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import authority
import barman
import couch_objects


def test_local_roles_cannot_remove_foreign_objects_or_publish_to_cloud():
    for lane in authority.LANES:
        bucket, prefix, _ = authority.layout(lane)
        rules = authority.make_policy(lane)["Statement"]
        allowed = [
            scope
            for rule in rules
            if "s3:DeleteObject" in rule["Action"]
            for scope in rule["Resource"]
        ]
        assert all(
            k.startswith("arn:aws:s3:::" + bucket + "/" + prefix) for k in allowed
        )
        assert not any(
            fnmatchcase("arn:aws:s3:::" + bucket + "/" + prefix + suffix, k)
            for suffix in ("identity", "config", "keys/key", "../out")
            for k in allowed
        )
        assert not any(
            "s3:PutObject" in rule["Action"] for rule in rules if lane != "node"
        )


def test_barman_keeps_two_edge_anchors_and_requires_a_recent_full_historical_drill():
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    ids = [(start + timedelta(days=d)).strftime("%Y%m%dT%H%M%S") for d in range(100)]
    epoch = int((start + timedelta(days=100)).timestamp())
    state = {
        "proof": {"system_id": "system", "base": "pilot"},
        "rpo_observed_since": epoch - 70 * 86400,
        "capacity_usage": {"complete_recent_days": 7},
    }
    hist = {
        "system_id": "system",
        "base": ids[38],
        "sample_time": epoch,
        "tested_days": 60,
    }
    assert barman.eligible(ids, epoch, 60, state, hist) == ids[0]
    assert barman.eligible(ids[29:], epoch, 60, state, hist) is None
    for broken in (
        {"system_id": "other"},
        {"tested_days": 59},
        {"sample_time": epoch - 8 * 86400},
    ):
        assert barman.eligible(ids, epoch, 60, state, hist | broken) is None
    assert (
        barman.eligible(
            ids, epoch, 60, state | {"rpo_observed_since": epoch - 59 * 86400}, hist
        )
        is None
    )


class Archive:
    def __init__(self, slots):
        self.payload = {s: s.encode() for s in slots}
        self.deleted = []

    def get_paginator(self, _):
        return self

    @staticmethod
    def tag(key):
        return key.split("/")[1]

    def paginate(self, Bucket, Prefix, **_):
        assert Bucket == couch_objects.BUCKET
        return [
            {
                "Contents": [
                    {
                        "Key": "pilot/" + k + "/obsidian-main.json",
                        "Size": len(v),
                        "ETag": k,
                    }
                    for k, v in self.payload.items()
                    if ("pilot/" + k).startswith(Prefix)
                ]
            }
        ]

    def head_object(self, Bucket, Key):
        t = self.tag(Key)
        return {
            "ETag": t,
            "Metadata": {
                "run": t,
                "schema": (
                    "soyspray-obsidian-delta-v1"
                    if t.startswith("half-")
                    else "obsidian-home-v1"
                ),
                "sha256": hashlib.sha256(self.payload[t]).hexdigest(),
            },
        }

    def get_object(self, Bucket, Key, IfMatch):
        assert self.tag(Key) == IfMatch
        return self.head_object(Bucket, Key) | {
            "Body": io.BytesIO(self.payload[IfMatch])
        }

    def delete_object(self, Bucket, Key, IfMatch):
        assert self.tag(Key) == IfMatch
        self.deleted.append(IfMatch)
        del self.payload[IfMatch]


def test_object_retirement_retains_dependencies_and_reconciles_partial_execution():
    old, base = "daily-obsidian-20251001", "daily-obsidian-20251002"
    first, later = "half-202510012330", "half-202510020030"
    archive = Archive([old, base, first, later])
    rows = {
        old: {},
        base: {},
        first: {"base": old, "delta_sha": hashlib.sha256(first.encode()).hexdigest()},
        later: {"base": base, "delta_sha": hashlib.sha256(later.encode()).hexdigest()},
    }
    request = {"rows": rows, "drop": [old], "partial": [], "apply": True}
    with pytest.raises(ValueError):
        couch_objects.run(archive, request)
    assert not archive.deleted
    request["drop"].append(first)
    couch_objects.run(archive, request)
    assert archive.deleted == [first, old]
    archive.payload["half-202510030000"] = b"concurrent independent capture"
    audit = couch_objects.run(
        archive, request | {"partial": request["drop"], "apply": False}
    )
    assert set(audit["missing"]) == {old, first} and audit["known_parents"] == 1
    assert later in archive.payload and base in archive.payload
