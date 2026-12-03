"""Executed on an isolated, nonroot scratch reader. No application content goes to the operator."""

import hashlib
import json
import re
import secrets
import shutil
import tempfile
from pathlib import Path

root = Path("/data")
files = sorted(p for p in root.iterdir() if p.name != "lost+found")
valid = re.compile(r"boys(?:\.sqlite3(?:-wal|-shm|-journal)?|\.before-trip-[0-9]+\.sqlite3)")
if not all(valid.fullmatch(p.name) and p.is_file() and not p.is_symlink() for p in files):
    raise SystemExit("Unrecognized Boys source layout")
total = sum(p.stat().st_size for p in files)
if total > 16 * 1024**2 or not (root / "boys.sqlite3").is_file():
    raise SystemExit("Boys source exceeds scratch scope or is missing")
digest = hashlib.sha256()
for p in files:
    digest.update(p.name.encode() + b"\0" + hashlib.sha256(p.read_bytes()).digest())
VERIFIER = globals().get("VERIFIER", "")
if VERIFIER:
    with tempfile.TemporaryDirectory() as directory:
        dst = Path(directory)
        for p in files:
            shutil.copyfile(p, dst / p.name)
        module = {"__name__": "boys_recovery_checks"}
        exec(VERIFIER, module)
        result = module["check"](
            dst / "boys.sqlite3",
            Path("/app"),
            {"boys_pin": secrets.token_hex(8), "boys_session_key": secrets.token_hex(32)},
        )
        if result.get("existing_pin_hashes_dates_events_and_trip_records") != "preserved":
            raise SystemExit("Application checks incomplete")
print(
    json.dumps(
        {
            "sha256": digest.hexdigest(),
            "files": len(files),
            "bytes": total,
            "application_checked": bool(VERIFIER),
        }
    )
)
