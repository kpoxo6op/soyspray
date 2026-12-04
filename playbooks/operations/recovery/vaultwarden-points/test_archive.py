import importlib.util
import io
import tarfile
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "vw_archive_tests", Path(__file__).with_name("archive.py")
)
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)


def tar(extra="nested/info"):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for name in ("db.sqlite3", "rsa_key.pem", extra):
            info = tarfile.TarInfo(name)
            info.size = 10
            tf.addfile(info, io.BytesIO(b"x" * 10))
    return buf.getvalue()


class Tree(dict):
    def read(self, key, limit):
        return self.get(key)

    def publish(self, k, v):
        assert k not in self
        self[k] = v


def test_roundtrip(tmp_path):
    t = Tree()
    ids = {"volume_uid": "fixture"}
    m = a.publish(t, tar(), "202612040500", 1, ids)
    data, saved = a.assemble(t, "202612040500", ids)
    assert m == saved and a.unpack(data, tmp_path)["entries"] == 3
    assert (tmp_path / "nested/info").read_bytes() == b"x" * 10
    assert a.publish(t, tar(), "202612040530", 2, ids)["new_bytes"] == 0
    key = next(k for k in t if k.startswith("chunks/"))
    t[key] = t[key][:-1]
    with pytest.raises(a.Stop):
        a.assemble(t, "202612040500", ids)


@pytest.mark.parametrize(
    "member",
    ["../escape", "/absolute", ".", ".soyspray-vw-ready", "db.sqlite3-wal", "nested/../outside"],
)
def test_unsafe_path(member):
    with pytest.raises(a.Stop):
        a.unpack(tar(member))
