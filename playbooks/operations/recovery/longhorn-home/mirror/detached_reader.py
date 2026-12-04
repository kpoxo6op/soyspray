"""Runs without credentials in the restricted node-1 proof pod. Stdout is aggregate evidence."""

import errno
import hashlib
import json
import os
import stat
import struct
import sys
from pathlib import Path

from bridge import BLOCK, MAX_PACKED, MIB, checksum, mapping, require


def frame(stream, limit):
    header = stream.read(4)
    require(len(header) == 4, "incomplete frame")
    (count,) = struct.unpack(">I", header)
    require(0 < count <= limit, "frame exceeds admitted size")
    data = stream.read(count)
    require(len(data) == count, "incomplete frame")
    return data


def object_path(key):
    return f"blocks/{key[:2]}/{key[2:4]}/{key}.blk"


def receive_configs(directory, point, stream):
    # One use, initially empty tmpfs. Incoming bytes cannot supply path components.
    store = directory / "store"
    store.mkdir(mode=0o700)
    target = store / point.prefix
    target.mkdir(parents=True)
    vd, bd = frame(stream, MIB), frame(stream, MIB)
    keys = mapping(point, vd, bd)
    config = f"backups/backup_{point.backup}.cfg"
    for key, data in [("volume.cfg", vd), (config, bd)]:
        dest = target / key
        dest.parent.mkdir(exist_ok=True)
        with dest.open("xb") as f:
            f.write(data)
    trial = directory / "sparse-probe"
    with trial.open("xb") as f:
        f.truncate(point.size)
        require(os.fstat(f.fileno()).st_blocks == 0, "scratch cannot represent sparse volume")
    trial.unlink()
    return keys


def receive_blocks(target, keys, stream):
    for key in keys:
        dest = target / object_path(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as f:
            f.write(frame(stream, MAX_PACKED))
    require(stream.read(4) == bytes(4), "missing end of bounded batch")


def verify_raw(raw, point, vd, bd):
    hashes = mapping(point, vd, bd)
    blocks = {row["Offset"]: row["BlockChecksum"] for row in json.loads(bd)["Blocks"]}
    aggregate = hashlib.sha256()
    fd = (
        os.dup(raw)
        if type(raw) is int
        else os.open(raw, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    )
    try:
        st = os.fstat(fd)
        require(
            stat.S_ISREG(st.st_mode)
            and st.st_nlink == 1
            and st.st_size == point.size
            and st.st_blocks * 512 <= point.mapped + 16 * MIB,
            "unexpected native raw allocation",
        )
        for offset, expected in sorted(blocks.items()):
            data = os.pread(fd, BLOCK, offset)
            require(len(data) == BLOCK and checksum(data) == expected, "restored extent differs")
            aggregate.update(struct.pack(">Q", offset))
            aggregate.update(hashlib.sha256(data).digest())
        # Verify physically allocated bytes in every logical gap. Kernel holes read as zero.
        offset = 0
        while offset < point.size:
            try:
                start = os.lseek(fd, offset, os.SEEK_DATA)
            except OSError as err:
                if err.errno != errno.ENXIO:
                    raise
                break
            end = os.lseek(fd, start, os.SEEK_HOLE)
            require(offset <= start < end <= point.size, "invalid sparse extent")
            while start < end:
                base = start // BLOCK * BLOCK
                count = min(end - start, base + BLOCK - start)
                if base not in blocks:
                    data = os.pread(fd, count, start)
                    require(len(data) == count and not any(data), "unmapped extent contains data")
                start += count
            offset = end
        end = os.fstat(fd)
        require(
            (st.st_size, st.st_ctime_ns) == (end.st_size, end.st_ctime_ns),
            "restored image changed during verification",
        )
        return {
            "logical_bytes": point.size,
            "allocated_bytes": end.st_blocks * 512,
            "raw_inode": end.st_ino,
            "raw_mtime_ns": end.st_mtime_ns,
            "mapped_bytes": point.mapped,
            "verified_offsets": len(blocks),
            "unique_blocks": len(hashes),
            "map_content_sha256": aggregate.hexdigest(),
            "backup_cfg_sha256": hashlib.sha256(bd).hexdigest(),
            "volume_cfg_sha256": hashlib.sha256(vd).hexdigest(),
        }
    finally:
        os.close(fd)


def bounded_cfg(path):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(fd)
        require(stat.S_ISREG(st.st_mode) and 0 < st.st_size <= MIB, "invalid restored manifest")
        data = f.read(MIB + 1)
        require(len(data) == st.st_size, "restored manifest changed")
        return data


def main(action, point):
    directory = Path.cwd()
    if action == "configs":
        receive_configs(directory, point, sys.stdin.buffer)
        require(sys.stdin.buffer.read(4) == bytes(4), "incomplete configuration batch")
        return
    target = directory / "store" / point.prefix
    vd = bounded_cfg(target / "volume.cfg")
    bd = bounded_cfg(target / "backups" / f"backup_{point.backup}.cfg")
    if action.startswith("blocks/"):
        _, start, count = action.split("/")
        start, count = int(start), int(count)
        keys = mapping(point, vd, bd)
        require(
            0 <= start < len(keys) and 1 <= count <= 8 and start + count <= len(keys),
            "unexpected block batch",
        )
        receive_blocks(target, keys[start : start + count], sys.stdin.buffer)
    else:
        require(action == "verify", "unknown action")
        print(json.dumps(verify_raw(directory / "result.raw", point, vd, bd)))
