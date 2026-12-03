#!/usr/bin/python3 -I
"""Accept only a completed operator-encrypted stream on the approved Seagate."""

import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import socket
import stat
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

MEDIA = Path("/srv/media")
DIRECTORY = ".soyspray-recovery-inputs-v1"
FS_UUID = "07f14649-20b2-4564-846b-eb9940a404f1"
CAP = 512 * 1024**2
LIMIT = 16 * 1024**2
BLOCK = 64 * 1024
MAGIC = b"SOY-HOME-CMS-1\n"
# BER streamed ContentInfo followed by the authenticated-enveloped-data OID.
CMS = bytes.fromhex("3080060b2a864886f70d0109100117")
OBJECT = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2})\.([0-9a-f]{64})\.cms")


def require(valid):
    if not valid:
        raise ValueError("Recovery archive check failed")


def exact(stream, size):
    data = bytearray()
    while len(data) < size:
        part = stream.read(size - len(data))
        if not part:
            raise ValueError("Incomplete submitted stream")
        data.extend(part)
    return bytes(data)


def command(*argv):
    return subprocess.check_output(argv, text=True, stderr=subprocess.DEVNULL, timeout=8).strip()


def pin_mount(create):
    # No fallback mount, symlink traversal or unrelated disk enumeration.
    require(os.geteuid() == 0 and socket.gethostname().split(".")[0] == "node-0")
    (mount,) = json.loads(
        command("findmnt", "-JM", str(MEDIA), "-o", "TARGET,SOURCE,FSTYPE,UUID,FSROOT")
    )["filesystems"]
    require(
        mount["target"] == str(MEDIA)
        and mount["uuid"] == FS_UUID
        and mount["fstype"] == "ext4"
        and mount["fsroot"] == "/"
    )
    source = mount["source"]
    parent = command("lsblk", "-ndo", "PKNAME", source)
    require(re.fullmatch("[a-zA-Z0-9_-]+", parent))
    require(
        command("lsblk", "-ndo", "TRAN", "/dev/" + parent) == "usb"
        and command("lsblk", "-ndo", "MODEL", "/dev/" + parent) == "One Touch w/PW"
    )
    mount_fd = os.open(MEDIA, os.O_DIRECTORY | os.O_NOFOLLOW)
    os.fchdir(mount_fd)
    require(os.fstat(mount_fd).st_dev == os.stat(source).st_rdev)
    if create:
        try:
            os.mkdir(DIRECTORY, 0o700)
        except FileExistsError:
            pass
    elif not os.path.lexists(DIRECTORY):
        os.close(mount_fd)
        return None
    fd = os.open(DIRECTORY, os.O_DIRECTORY | os.O_NOFOLLOW)
    meta = os.fstat(fd)
    require(
        meta.st_dev == os.fstat(mount_fd).st_dev
        and meta.st_uid == 0
        and stat.S_IMODE(meta.st_mode) == 0o700
    )
    os.close(mount_fd)
    return fd


def read_catalog(directory):
    objects = {}
    signed = {}
    used = 0
    for entry in directory.iterdir():
        info = entry.lstat()
        sidecar = entry.name.endswith(".signed.json")
        match = OBJECT.fullmatch(entry.name.removesuffix(".signed.json"))
        # An orphaned upload after power loss is intentionally not removed.
        require(
            match
            and stat.S_ISREG(info.st_mode)
            and info.st_nlink == 1
            and info.st_uid == os.geteuid()
            and stat.S_IMODE(info.st_mode) == 0o400
        )
        day, digest = match.groups()
        table = signed if sidecar else objects
        require(day not in table and 0 < info.st_size <= (8192 if sidecar else LIMIT))
        table[day] = (entry, digest)
        used += max(info.st_size, info.st_blocks * 512)
    require(all(day in objects and objects[day][1] == v[1] for day, v in signed.items()))
    return objects, used


def receipt(path, day, expected):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for part in iter(lambda: stream.read(BLOCK), b""):
            digest.update(part)
    require(digest.hexdigest() == expected)
    return {"day_utc": day, "ciphertext_sha256": expected, "bytes": path.stat().st_size}


def check_room(directory, used, cap=CAP, limit=LIMIT):
    fs = os.statvfs(directory)
    reserve = (fs.f_blocks * fs.f_frsize + 4) // 5
    # Budget the whole in-flight object and conservative filesystem allocation padding.
    require(
        used + limit + fs.f_frsize <= cap
        and fs.f_bavail * fs.f_frsize >= reserve + limit + fs.f_frsize
    )


def accept(directory, input_stream, day, used, cap=CAP, limit=LIMIT):
    check_room(directory, used, cap, limit + 8192)
    require(exact(input_stream, len(MAGIC)) == MAGIC)
    digest = hashlib.sha256()
    count = 0
    with tempfile.NamedTemporaryFile(dir=directory, prefix=".incoming-", delete=False) as out:
        name = Path(out.name)
        try:
            while True:
                size = struct.unpack("!I", exact(input_stream, 4))[0]
                if size == 0:
                    break
                require(size <= BLOCK and count + size <= limit)
                block = exact(input_stream, size)
                if count == 0:
                    require(block.startswith(CMS))
                count += size
                digest.update(block)
                out.write(block)
            require(
                count > 0
                and exact(input_stream, 32) == digest.digest()
                and not input_stream.read(1)
            )
            out.flush()
            os.fchmod(out.fileno(), 0o400)
            os.fsync(out.fileno())
            actual = os.fstat(out.fileno())
            require(used + max(actual.st_size, actual.st_blocks * 512) <= cap)
            subprocess.run(
                ["openssl", "cms", "-cmsout", "-noout", "-inform", "DER", "-in", str(name)],
                check=True,
                timeout=20,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            archive = directory / f"{day}.{digest.hexdigest()}.cms"
            os.link(name, archive)
        finally:
            name.unlink(missing_ok=True)
    return receipt(archive, day, digest.hexdigest())


def stream_object(path, day, expected, output):
    # Check the pinned ciphertext receipt before any bytes reach the reader.
    receipt(path, day, expected)
    with path.open("rb") as source:
        for block in iter(lambda: source.read(BLOCK), b""):
            output.write(block)


def source_signature(packet):
    # The same existing source signing identity is pinned here and on the offline verifier.
    allowed = "/etc/soyspray-recovery-inputs-home/source-allowed-signers"
    info = os.lstat(allowed)
    require(
        stat.S_ISREG(info.st_mode)
        and info.st_uid == 0
        and not info.st_mode & 0o022
        and info.st_size <= 8192
    )
    verify_receipt_signature(packet, allowed)


def verify_receipt_signature(packet, allowed):
    msg = (json.dumps(packet["receipt"], sort_keys=True, separators=(",", ":")) + "\n").encode()
    with os.fdopen(os.memfd_create("public-ssh-signature"), "wb+") as s:
        s.write(packet["signature"].encode("ascii"))
        s.seek(0)
        subprocess.run(
            [
                "ssh-keygen",
                "-Y",
                "verify",
                "-I",
                "soyspray-recovery-inputs",
                "-n",
                "soyspray-recovery-inputs-home-v1",
                "-f",
                allowed,
                "-s",
                f"/proc/self/fd/{s.fileno()}",
            ],
            input=msg,
            check=True,
            timeout=10,
            pass_fds=(s.fileno(),),
            capture_output=True,
        )


def signed_receipt(action, object_path, record, raw, used):
    path = object_path.with_name(object_path.name + ".signed.json")

    def validate(blob):
        require(0 < len(blob) <= 8192)
        packet = json.loads(blob)
        require(
            set(packet) == {"receipt", "signature"}
            and packet["receipt"] == record
            and isinstance(packet["signature"], str)
            and len(packet["signature"]) <= 4096
        )
        source_signature(packet)
        return packet

    if path.exists():
        current = validate(path.read_bytes())
        if action == "attest":
            require(validate(raw) == current)
        return current
    if action == "attested":
        return {"day_utc": record["day_utc"], "present": False}
    packet = validate(raw)
    check_room(object_path.parent, used, limit=8192)
    with tempfile.NamedTemporaryFile(
        dir=object_path.parent, prefix=".receipt-pending-", delete=False
    ) as out:
        pending = Path(out.name)
        try:
            out.write((json.dumps(packet, sort_keys=True, separators=(",", ":")) + "\n").encode())
            out.flush()
            os.fchmod(out.fileno(), 0o400)
            os.fsync(out.fileno())
            os.link(pending, path)
        finally:
            pending.unlink(missing_ok=True)
    return packet


def serve(action, day, expected=None):
    require(dt.date.fromisoformat(day).isoformat() == day)
    if action == "get":
        require(isinstance(expected, str) and re.fullmatch("[0-9a-f]{64}", expected))
    if action in ("put", "preflight"):
        require(day == dt.datetime.now(dt.timezone.utc).date().isoformat())
    fd = pin_mount(action == "put")
    if fd is None:
        if action == "preflight":
            check_room(Path("."), 0, limit=LIMIT + 8192)
            print(json.dumps({"day_utc": day, "can_accept": True}))
            return
        require(action in ("receipt", "attested"))
        print(json.dumps({"day_utc": day, "present": False}))
        return
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        os.fchdir(fd)
        root = Path(".")
        entries, used = read_catalog(root)
        if action == "get":
            require(day in entries and expected == entries[day][1])
            stream_object(entries[day][0], day, expected, sys.stdout.buffer)
            return
        if day in entries:
            if action == "put":
                raise ValueError("Day already sealed; request its receipt")
            record = receipt(entries[day][0], day, entries[day][1])
            if action in ("attested", "attest"):
                raw = sys.stdin.buffer.read(8193) if action == "attest" else b""
                record = signed_receipt(action, entries[day][0], record, raw, used)
                if action == "attest":
                    os.fsync(fd)
        elif action == "preflight":
            check_room(root, used, limit=LIMIT + 8192)
            record = {"day_utc": day, "can_accept": True}
        elif action in ("receipt", "attested"):
            record = {"day_utc": day, "present": False}
        else:
            require(action == "put")
            record = accept(root, sys.stdin.buffer, day, used)
            os.fsync(fd)
        print(json.dumps(record))
    finally:
        os.close(fd)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        require(
            (
                len(sys.argv) == 3
                and sys.argv[1] in {"put", "receipt", "preflight", "attest", "attested"}
            )
            or (len(sys.argv) == 4 and sys.argv[1] == "get")
        )
        serve(*sys.argv[1:])
    except (OSError, ValueError, subprocess.SubprocessError):
        sys.exit(
            "Seagate recovery-input operation did not complete; check the UTC-day receipt before retrying."
        )
