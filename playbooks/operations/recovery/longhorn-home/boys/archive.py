"""Copy a frozen, read-only Boys filesystem to a single atomically replaced shadow archive."""

import hashlib
import io
import json
import os
import re
import stat
import tarfile

MAX = 16 * 1024**2
NAME = re.compile(r"boys(?:\.before-trip-[0-9]+)?\.sqlite3(?:-wal|-shm|-journal)?")


def check_mounts(source, target):
    if source.stat().st_dev == target.stat().st_dev:
        raise ValueError("Source and shadow must be distinct filesystems")
    if not os.statvfs(source).f_flag & os.ST_RDONLY:
        raise ValueError("Clone must be mounted read-only")


def pack(source, target, record):
    check_mounts(source, target)
    entries = sorted(p for p in source.iterdir() if p.name != "lost+found")
    if (
        not 1 <= len(entries) <= 127
        or not any(p.name == "boys.sqlite3" for p in entries)
        or not all(NAME.fullmatch(p.name) and stat.S_ISREG(p.lstat().st_mode) for p in entries)
        or sum(p.lstat().st_size for p in entries) > MAX
    ):
        raise ValueError("Unknown or excessive Boys content")
    if {p.name for p in target.iterdir()} - {"lost+found", "boys-home.tar", "boys-home.pending"}:
        raise ValueError("Unexpected shadow files")
    digest = hashlib.sha256()
    tmp = target / "boys-home.pending"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as file:
        with tarfile.open(fileobj=file, mode="w", format=tarfile.USTAR_FORMAT) as tar:
            for path in entries:
                content = path.read_bytes()
                info = tarfile.TarInfo(path.name)
                info.size = len(content)
                info.mode = 0o600
                tar.addfile(info, io.BytesIO(content))
                digest.update(path.name.encode() + b"\0" + hashlib.sha256(content).digest())
            result = {**record, "sha256": digest.hexdigest(), "files": len(entries)}
            manifest = json.dumps(result, sort_keys=True).encode()
            info = tarfile.TarInfo("point.json")
            info.size = len(manifest)
            tar.addfile(info, io.BytesIO(manifest))
        file.flush()
        os.fsync(file.fileno())
    os.replace(tmp, target / "boys-home.tar")
    fd = os.open(target, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return result


def unpack(archive, destination):
    if archive.is_symlink() or not archive.is_file() or archive.stat().st_size > MAX + 1024**2:
        raise ValueError("Unexpected archive")
    with tarfile.open(archive, "r:") as tar:
        seen = set()
        total = 0
        for member in tar:
            if (
                not member.isfile()
                or member.name in seen
                or not (member.name == "point.json" or NAME.fullmatch(member.name))
                or member.size < 0
                or member.size > MAX
                or (member.name == "point.json" and member.size > 4096)
            ):
                raise ValueError("Unexpected archive member")
            seen.add(member.name)
            total += member.size
            if total > MAX + 4096 or len(seen) > 128:
                raise ValueError("Archive exceeds proof limit")
            with (destination / member.name).open("xb") as out, tar.extractfile(member) as src:
                out.write(src.read())
    return json.loads((destination / "point.json").read_text())
