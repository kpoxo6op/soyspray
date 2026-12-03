"""Runs only in an isolated nonroot reader. Report integrity evidence, never application content."""

import hashlib
import json
import re
import secrets
import shutil
import tempfile
from pathlib import Path


def check(root, verifier, runtime=Path("/app")):
    files = sorted(p for p in root.iterdir() if p.name != "lost+found")
    valid = re.compile(r"boys(?:\.before-trip-[0-9]+)?\.sqlite3(?:-wal|-shm|-journal)?")
    if not all(valid.fullmatch(p.name) and p.is_file() and not p.is_symlink() for p in files):
        raise ValueError("Unrecognized Boys source layout")
    total = sum(p.stat().st_size for p in files)
    if total > 16 * 1024**2 or not (root / "boys.sqlite3").is_file():
        raise ValueError("Boys source exceeds scratch scope or is missing")
    digest = hashlib.sha256()
    for p in files:
        digest.update(p.name.encode() + b"\0" + hashlib.sha256(p.read_bytes()).digest())
    if verifier:
        with tempfile.TemporaryDirectory() as directory:
            dst = Path(directory)
            for p in files:
                shutil.copyfile(p, dst / p.name)
            module = {"__name__": "boys_recovery_checks"}
            exec(verifier, module)
            result = module["check"](
                dst / "boys.sqlite3",
                runtime,
                {"boys_pin": secrets.token_hex(8), "boys_session_key": secrets.token_hex(32)},
            )
            if (
                result.get("data_checks") != "passed"
                or result.get("existing_pin_hashes_dates_events_and_trip_records") != "preserved"
            ):
                raise ValueError("Application checks incomplete")
    return {
        "sha256": digest.hexdigest(),
        "files": len(files),
        "bytes": total,
        "application_checked": bool(verifier),
    }


def evidence(root, verifier, archive, runtime=Path("/app")):
    if not archive:
        return check(root, verifier, runtime)
    module = {"__name__": "boys_archive"}
    exec(archive, module)
    with tempfile.TemporaryDirectory() as directory:
        dst = Path(directory)
        record = module["unpack"](root / "boys-home.tar", dst)
        (dst / "point.json").unlink()
        result = check(dst, verifier, runtime)
        if result["sha256"] != record["sha256"] or result["files"] != record["files"]:
            raise ValueError("Stored point manifest differs")
        return {**result, "point": record["snapshot"], "captured": record["captured"]}


if __name__ == "__main__":
    print(
        json.dumps(
            evidence(Path("/data"), globals().get("VERIFIER", ""), globals().get("ARCHIVE", ""))
        )
    )
