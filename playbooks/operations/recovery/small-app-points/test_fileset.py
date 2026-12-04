import importlib.util
import os
import socket
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "small_app_fileset", Path(__file__).with_name("fileset.py")
)
f = importlib.util.module_from_spec(spec)
spec.loader.exec_module(f)


def test_pax_roundtrip_and_runtime_socket(tmp_path):
    src = tmp_path / "source"
    src.mkdir()
    (src / "qBittorrent").mkdir()
    (src / "qBittorrent/qBittorrent.conf").write_text("[Preferences]\n")
    with socket.socket(socket.AF_UNIX) as sock:
        sock.bind(str(src / f.SOCKET))
        root = os.open(src, f.DIR)
        try:
            data = f.capture(root, "qbittorrent-config")
            with pytest.raises(f.Refused):
                f.capture(root, "other")
        finally:
            os.close(root)
    dst = tmp_path / "dest"
    dst.mkdir()
    receipt = f.extract(data, dst, "qbittorrent-config")
    assert receipt["runtime_socket_metadata"] and receipt["files"] == 1
    assert (dst / "qBittorrent/qBittorrent.conf").read_text() == "[Preferences]\n"


def test_symlink_and_empty(tmp_path):
    path = tmp_path / "source"
    path.mkdir()
    root = os.open(path, f.DIR)
    try:
        out = tmp_path / "empty"
        out.mkdir()
        assert f.extract(f.capture(root, "booklore-config"), out, "booklore-config")["files"] == 0
        (path / "external").symlink_to("/outside")
        with pytest.raises(f.Refused):
            f.capture(root, "booklore-config")
    finally:
        os.close(root)
