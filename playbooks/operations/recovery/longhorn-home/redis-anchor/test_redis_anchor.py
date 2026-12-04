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
