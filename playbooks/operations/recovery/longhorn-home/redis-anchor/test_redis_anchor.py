from types import SimpleNamespace

import pytest
import redis_issue
import redis_profile
from redis_receive import Budget


def test_separate_redis_grant_and_original_scope():
    grant = redis_issue.redis_grant()
    point = redis_profile.POINT
    assert list(grant.points) == [point.volume]
    assert (grant.max_gets, point.mapped, redis_profile.BYTES) == (200, 415236096, 430309376)
    assert point.volume not in redis_issue.common.Grant().points
    assert redis_profile.LEAF != redis_profile.transport.LEAF
    source = {"phase": "config", "volume": point.volume, "key": point.prefix + "volume.cfg"}
    assert grant.request(source) == source["key"]
    with pytest.raises(ValueError):
        grant.request(source)
    with pytest.raises(ValueError):
        redis_issue.common.Grant().request(source)


@pytest.mark.parametrize("gets,size", [(200, 0), (199, 430309376)])
def test_grant_refuses_an_extra_reservation(gets, size):
    budget = Budget(SimpleNamespace(gets=gets, bytes=size))
    with pytest.raises(redis_profile.transport.Refused):
        budget.reserve("never-sent", 1048576)


def test_current_redis_manifest_accepts_only_numeric_incremental_offset(tmp_path):
    from redis_verify import MANIFEST, members

    directory = tmp_path / MANIFEST.parent
    directory.mkdir()
    names = ("appendonly.aof.1.base.rdb", "appendonly.aof.1.incr.aof")
    for name in names:
        (directory / name).touch()
    manifest = tmp_path / MANIFEST
    first = f"file {names[0]} seq 1 type b\n"
    second = f"file {names[1]} seq 1 type i startoffset 123\n"
    manifest.write_text(first + second)
    assert members(tmp_path)[2] == MANIFEST.parent / names[1]
    manifest.write_text(first + second.replace("123", "not-a-number"))
    with pytest.raises(ValueError):
        members(tmp_path)
