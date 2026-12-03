#!/usr/bin/python3
"""Independent metadata-only receipt store for a forced-command SSH identity."""

import datetime as dt
import fcntl
import json
import os
import stat
import sys
import tempfile
from pathlib import Path

from enrollment import canonical, require, verify_sig
from verify import CONTEXT, receipt_bytes

ROOT = Path("/var/lib/soyspray-recovery-receipts")
PUB = Path("/etc/soyspray-recovery-receipts/source.pub")


def serve(action, day, raw, root, pub):
    require(
        action in {"get", "record"}
        and dt.date.fromisoformat(day).isoformat() == day
        and len(raw) <= 8192
    )
    info = root.lstat()
    require(
        stat.S_ISDIR(info.st_mode)
        and info.st_uid == os.geteuid()
        and stat.S_IMODE(info.st_mode) == 0o700
    )
    fd = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        p = root / (day + ".json")

        def checked(data):
            packet = json.loads(data)
            require(
                set(packet) == {"receipt", "signature"}
                and packet["receipt"]["day_utc"] == day
                and len(packet["signature"]) <= 2048
            )
            verify_sig(
                pub, CONTEXT, receipt_bytes(packet["receipt"]), packet["signature"].encode("ascii")
            )
            return packet

        if p.exists():
            info = p.lstat()
            require(
                stat.S_ISREG(info.st_mode)
                and info.st_nlink == 1
                and info.st_uid == os.geteuid()
                and stat.S_IMODE(info.st_mode) == 0o400
                and info.st_size <= 8192
            )
            current = checked(p.read_bytes())
            if action == "record":
                require(checked(raw) == current)
            return current
        free = os.statvfs(root)
        require(
            not p.is_symlink()
            and os.access(root, os.W_OK)
            and free.f_bavail * free.f_frsize >= 65536
        )
        if action == "get":
            return {"day_utc": day, "present": False}
        packet = checked(raw)
        with tempfile.NamedTemporaryFile(dir=root, prefix=".receipt-", delete=False) as out:
            pending = Path(out.name)
            try:
                out.write(canonical(packet))
                out.flush()
                os.fchmod(out.fileno(), 0o400)
                os.fsync(out.fileno())
                os.link(pending, p)
            finally:
                pending.unlink(missing_ok=True)
        os.fsync(fd)
        return packet
    finally:
        os.close(fd)


if __name__ == "__main__":
    try:
        # Forced-command configuration ignores arbitrary remote shell input.
        args = os.environ["SSH_ORIGINAL_COMMAND"].split()
        require(len(args) == 3 and args[0] == "/usr/local/bin/soyspray-recovery-inputs-receipt")
        key = PUB.lstat()
        require(
            stat.S_ISREG(key.st_mode)
            and key.st_uid == 0
            and not key.st_mode & 0o022
            and key.st_size <= 1024
        )
        print(
            json.dumps(serve(args[1], args[2], sys.stdin.buffer.read(8193), ROOT, PUB.read_bytes()))
        )
    except Exception:
        sys.exit("Independent receipt gate failed")
