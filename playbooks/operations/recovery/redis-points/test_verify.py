import gzip
import importlib.util
import io
import tarfile
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "redis_archive_verifier", Path(__file__).with_name("verify.py")
)
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)
BASE = "appendonly.aof.1.base.rdb"
AOF = "appendonly.aof.1.incr.aof"


def fixture(parts=(BASE, AOF), extra=None):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        items = [
            (
                v.MANIFEST,
                ("file " + BASE + " seq 1 type b\nfile " + AOF + " seq 1 type i\n").encode(),
            )
        ]
        items.extend(("appendonlydir/" + name, b"data") for name in parts)
        if extra:
            items.append((extra, b"x"))
        for key, data in items:
            t = tarfile.TarInfo(key)
            t.size = len(data)
            tf.addfile(t, io.BytesIO(data))
    return buf.getvalue()


def test_manifest_members_and_compression():
    data = fixture()
    assert v.members(data) == 3
    assert v.unpack(gzip.compress(data)) == data


@pytest.mark.parametrize(
    "parts,extra",
    [
        ((BASE,), None),
        ((BASE, AOF), "/outside"),
        ((BASE, AOF), "appendonlydir/appendonly.aof.2.incr.aof"),
    ],
)
def test_incomplete_or_extra(parts, extra):
    with pytest.raises(v.Refused):
        v.members(fixture(parts, extra))
