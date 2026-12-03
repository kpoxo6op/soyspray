"""Publish only aggregate verification times from the native restore service."""

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path("/var/lib/soyspray-home-executor")
STATUS = Path("/var/lib/soyspray-home-executor-public/restore-status.json")


def record(revision):
    accepted = (ROOT / "accepted").resolve(strict=True)
    if not re.fullmatch("[a-f0-9]{40}", revision) or accepted != ROOT / "releases" / revision:
        raise ValueError("Unexpected executor release")
    status = json.loads(STATUS.read_text())
    result = subprocess.run(
        [
            str(ROOT / "runtime/bin/python"),
            str(accepted / "playbooks/operations/recovery/home-executor/run.py"),
            revision,
            "latest",
        ],
        check=False,
    )
    finished = int(time.time())
    value = {
        "last_attempt": finished,
        "last_success": finished if result.returncode == 0 else int(status["last_success"]),
        "success": result.returncode == 0,
    }
    with tempfile.NamedTemporaryFile(dir=STATUS.parent, delete=False, mode="w") as stream:
        json.dump(value, stream)
        stream.flush()
        os.fsync(stream.fileno())
        os.fchmod(stream.fileno(), 0o644)
    os.replace(stream.name, STATUS)
    return result.returncode


if __name__ == "__main__":
    sys.exit(record(sys.argv[1]))
