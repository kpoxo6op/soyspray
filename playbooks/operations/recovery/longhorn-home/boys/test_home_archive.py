"""Exercise the shadow archive with a live WAL in synthetic data and the pinned app verifier."""

import io
import json
import runpy
import sqlite3
import subprocess
import tarfile
from pathlib import Path

import pytest
from archive import pack, unpack
from payload import evidence


def tracked(name):
    return subprocess.check_output(
        ["git", "show", "HEAD:apps/boys/" + name], cwd=Path(__file__).parent, text=True
    )


def test_wal_archive_roundtrip_with_application_gate(tmp_path, monkeypatch):
    runtime, source, shadow = [tmp_path / name for name in ("app", "input", "shadow")]
    for folder in (runtime, source, shadow):
        folder.mkdir()
    for name in ("server.py", "trips.py"):
        (runtime / name).write_text(tracked("app/" + name))
    monkeypatch.syspath_prepend(str(runtime))
    module = runpy.run_path(str(runtime / "server.py"))
    db = source / "boys.sqlite3"
    app = module["BoysApp"](db, "example", b"x" * 32)
    conn = sqlite3.connect(db)
    try:
        conn.execute("PRAGMA wal_autocheckpoint=0")
        member = module["CREW"][0]
        app.claim(member, "example", "7863", "test")
        conn.execute("INSERT INTO availability VALUES(?, ?)", (member.casefold(), "2022-12-03"))
        conn.commit()
        seed = tmp_path / "seed.json"
        seed.write_text(
            json.dumps(
                {
                    "id": "test-trip",
                    "document": {
                        "destination": {"name": "Synthetic"},
                        "dates": {"options": [], "selected": None},
                        "budget": {"min_cents": None, "max_cents": None},
                        "accommodation": {
                            "candidates": [],
                            "selected": None,
                            "paying_people": None,
                        },
                        "call": {"at": None, "timezone": None, "url": ""},
                    },
                }
            )
        )
        app.trips.seed(seed)
        assert (source / "boys.sqlite3-wal").stat().st_size > 0
        record = {"snapshot": "fixture", "captured": "2026-12-03T00:00:00Z"}
        with pytest.raises(ValueError, match="distinct filesystems"):
            pack(source, shadow, record)
        # The test inputs and archive both live on a single disposable filesystem.
        # The production entry point always checks distinct devices and a read-only clone.
        monkeypatch.setitem(pack.__globals__, "check_mounts", lambda src, dst: None)
        manifest = pack(source, shadow, record)
        raw = evidence(source, "", "")
        restored = evidence(
            shadow,
            tracked("check_restore.py"),
            Path(__file__).with_name("archive.py").read_text(),
            runtime,
        )
        assert raw["sha256"] == restored["sha256"] == manifest["sha256"]
        assert raw["bytes"] == restored["bytes"]
        assert restored["application_checked"] and restored["point"] == "fixture"
    finally:
        conn.close()


@pytest.mark.parametrize("names", [("../escape",), ("boys.sqlite3", "boys.sqlite3")])
def test_unpack_rejects_untrusted_names(tmp_path, names):
    arc = tmp_path / "source.tar"
    dest = tmp_path / "checked"
    dest.mkdir()
    with tarfile.open(arc, "w") as tar:
        for name in names:
            info = tarfile.TarInfo(name)
            info.size = 1
            tar.addfile(info, io.BytesIO(b"x"))
    with pytest.raises(ValueError, match="Unexpected archive member"):
        unpack(arc, dest)
    assert not (tmp_path / "escape").exists()
