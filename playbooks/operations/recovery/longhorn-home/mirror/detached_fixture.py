"""Build a disposable, sparse 10 GiB ext4 native point entirely on node-0 tmpfs."""

import errno
import json
import os
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

from bridge import BLOCK, MIB, Point, checksum, mirror, require
from fixture import pack

NAME = "detached-ext4-fixture"
SIZE = 10 * 1024 * MIB
STAMP = "2026-01-01T00:00:00Z"


def fixture_point(mapped):
    require(BLOCK <= mapped <= 96 * MIB, "unexpected fixture extent bound")
    return Point(NAME, "backup-detached-ext4", "snapshot-detached-ext4", STAMP, STAMP, SIZE, mapped)


@contextmanager
def build():
    # Explicitly bound physical memory independently of the sparse logical image.
    with tempfile.TemporaryDirectory(dir="/dev/shm", prefix="lh-detached-synthetic-") as tmp:
        tmp = Path(tmp)
        image = tmp / "fixture.raw"
        contents = tmp / "contents"
        contents.mkdir()
        (contents / "detached-canary").write_bytes(b"soyspray detached synthetic proof v1\n")
        with image.open("xb") as f:
            f.truncate(SIZE)
        subprocess.run(
            [
                "mkfs.ext4",
                "-q",
                "-F",
                "-b",
                "4096",
                "-N",
                "1024",
                "-m",
                "0",
                "-O",
                "^has_journal",
                "-E",
                "nodiscard,lazy_itable_init=1",
                "-d",
                str(contents),
                str(image),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30,
            check=True,
        )
        require(image.stat().st_blocks * 512 <= 32 * MIB, "fixture ext4 allocated excessive memory")
        rows = []
        packed = {}
        with image.open("rb") as f:
            position = 0
            while position < SIZE:
                try:
                    start = os.lseek(f.fileno(), position, os.SEEK_DATA)
                except OSError as err:
                    if err.errno != errno.ENXIO:
                        raise
                    break
                position = start // BLOCK * BLOCK
                data = os.pread(f.fileno(), BLOCK, position)
                require(len(data) == BLOCK, "short fixture block")
                if any(data):
                    key = checksum(data)
                    rows.append({"Offset": position, "BlockChecksum": key})
                    packed[key] = pack(data)
                    require(len(rows) <= 48, "fixture ext4 extent count exceeded")
                position += BLOCK
        point = fixture_point(BLOCK * len(rows))
        configs = {
            "volume.cfg": dict(
                Name=point.volume, Size=str(SIZE), CompressionMethod='"lz4"', DataEngine='"v1"'
            ),
            "backups/backup_" + point.backup + ".cfg": dict(
                Name=point.backup,
                VolumeName=point.volume,
                Size=str(point.mapped),
                SnapshotName=point.snapshot,
                CreatedTime=STAMP,
                SnapshotCreatedAt=STAMP,
                CompressionMethod="lz4",
                Blocks=rows,
                SingleFile={"FilePath": ""},
            ),
        }

        def get(key, limit):
            name = key.removeprefix(point.prefix)
            if name in configs:
                return json.dumps(configs[name]).encode()
            checksum_key = name.rsplit("/", 1)[1].removesuffix(".blk")
            data = packed[checksum_key]
            require(0 < len(data) <= limit, "fixture size")
            return data

        root = tmp / "mirror"
        root.mkdir(mode=0o700)
        mirror(root, point, get)
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            yield fd, point
        finally:
            os.close(fd)
