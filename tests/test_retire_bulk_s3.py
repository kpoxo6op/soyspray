"""Exercise irreversible S3 request boundaries that a live preview cannot check."""

from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

from playbooks.operations.recovery import retire_bulk_s3 as bulk

NOW = datetime(2027, 1, 1, tzinfo=timezone.utc)
OLD = NOW - timedelta(days=1)


def store():
    s3 = Mock()
    s3.get_bucket_location.return_value = {"LocationConstraint": bulk.REGION}
    s3.get_bucket_versioning.side_effect = lambda **kw: (
        {"Status": "Enabled"} if kw["Bucket"] == bulk.STORES["archive"] else {}
    )
    s3.list_multipart_uploads.return_value = {}
    return s3


def test_delete_exact_versions_and_conditional_payloads_only(monkeypatch):
    monkeypatch.setattr(bulk, "stopped", lambda: None)
    s3 = store()
    key = "immich/db/immich-db/base/one"
    metadata = [{"Key": "immich/" + k, "ETag": '"keep"'} for k in ("config", "keys/key")]
    data = {"Key": "immich/data/ab/abc", "LastModified": OLD, "ETag": '"abc"'}
    version = {
        "Key": key,
        "IsLatest": False,
        "ETag": '"def"',
        "LastModified": OLD,
        "VersionId": "old",
    }
    marker = {"Key": key, "IsLatest": True, "LastModified": OLD, "VersionId": "hidden"}

    def listing(Prefix, **kw):
        if Prefix == "immich/db/" and not s3.delete_objects.called:
            return [{"DeleteMarkers": [marker]}, {"Versions": [version]}]
        if Prefix == "immich/":
            return [{"Contents": metadata + ([] if s3.delete_objects.called else [data])}]
        return [{}]

    s3.get_paginator.return_value.paginate.side_effect = listing
    s3.delete_objects.side_effect = lambda **kw: {"Deleted": kw["Delete"]["Objects"]}
    plan = bulk.inventory(s3, NOW)
    bulk.retire(s3, plan, bulk.fingerprint(plan))
    calls = [c.kwargs for c in s3.delete_objects.call_args_list]
    assert all(c["ExpectedBucketOwner"] == bulk.ACCOUNT for c in calls)
    assert [(c["Bucket"], c["Delete"]["Objects"]) for c in calls] == [
        (bulk.STORES["archive"], [{"Key": key, "VersionId": "old"}]),
        (bulk.STORES["archive"], [{"Key": key, "VersionId": "hidden"}]),
        (bulk.STORES["recovery"], [{"Key": data["Key"], "ETag": "abc"}]),
    ]


@pytest.mark.parametrize(
    "obj,reason",
    [
        ({"Key": "immich/other/config"}, "Unknown archive child"),
        ({"Key": "immich/index/new", "LastModified": NOW}, "Recent S3 activity"),
        ({"Key": "longhorn/volumes/vault"}, "Out-of-scope object"),
    ],
)
def test_unexpected_payload_stops_preview(obj, reason):
    s3 = store()
    s3.get_paginator.return_value.paginate.return_value = [{"Contents": [obj]}]
    with pytest.raises(bulk.Stop, match=reason):
        bulk.inventory(s3, NOW)
    s3.delete_objects.assert_not_called()


def test_probe_exemption_cannot_remove_a_new_file():
    s3 = store()
    s3.get_paginator.return_value.paginate.side_effect = lambda Prefix, **kw: (
        [{"Versions": [{"Key": "immich/media/test-media.txt"}]}]
        if Prefix == "immich/media/"
        else [{}]
    )
    with pytest.raises(bulk.Stop, match="Unknown archive child"):
        bulk.inventory(s3, NOW)
    s3.delete_objects.assert_not_called()


def test_reject_stale_review_and_stop_on_partial_acknowledgement(monkeypatch):
    monkeypatch.setattr(bulk, "stopped", lambda: None)
    s3 = store()
    plan = (
        [
            ("recovery", i, k, "", "abc", 2)
            for i, k in enumerate(("immich/snapshots/one", "immich/index/one"))
        ],
        [],
    )
    with pytest.raises(bulk.Stop, match="Inventory changed"):
        bulk.retire(s3, plan, bulk.fingerprint((plan[0][1:], [])))
    s3.delete_objects.assert_not_called()
    s3.delete_objects.return_value = {"Deleted": []}
    with pytest.raises(bulk.Stop, match="Incomplete"):
        bulk.retire(s3, plan, bulk.fingerprint(plan))
    s3.delete_objects.assert_called_once()
