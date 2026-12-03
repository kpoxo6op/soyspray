"""Two native-shaped artificial points and an independent expected raw digest."""

import ctypes as c
import hashlib
import json
import sys
from pathlib import Path

from bridge import BLOCK, Point, checksum, mirror, require, verify_block

VOLUME = "synthetic-bridge-volume"
NOW = "2026-01-01T00:00:00Z"


def pack(data):
    lib = c.CDLL("liblz4.so.1")
    lib.LZ4F_compressFrameBound.restype = lib.LZ4F_compressFrame.restype = c.c_size_t
    bound = lib.LZ4F_compressFrameBound(len(data), None)
    out = c.create_string_buffer(bound)
    n = lib.LZ4F_compressFrame(out, bound, data, len(data), None)
    require(0 < n <= bound, "fixture compression")
    return out.raw[:n]


def content(symbol):
    return (b"soyspray synthetic restore fixture " + symbol).ljust(BLOCK, symbol)


def prepare(root):
    a, b, new = (content(x) for x in (b"A", b"B", b"C"))
    seen = []
    for n, entries in enumerate(
        ([(0, a), (BLOCK * 2, b)], [(0, a), (BLOCK * 2, new), (BLOCK * 3, a)]), 1
    ):
        p = Point(
            VOLUME,
            f"backup-synthetic-{n}",
            f"synthetic-snapshot-{n}",
            NOW,
            NOW,
            BLOCK * 4,
            len(entries) * BLOCK,
        )
        v = dict(
            Name=p.volume,
            Size=str(p.size),
            LastBackupName="different-latest",
            CompressionMethod='"lz4"',
            DataEngine='"v1"',
        )
        rows = [dict(Offset=off, BlockChecksum=checksum(block)) for off, block in entries]
        bcfg = dict(
            Name=p.backup,
            VolumeName=p.volume,
            Size=str(p.mapped),
            SnapshotName=p.snapshot,
            CreatedTime=NOW,
            SnapshotCreatedAt=NOW,
            CompressionMethod="lz4",
            IsIncremental=n == 2,
            Blocks=rows,
            SingleFile={"FilePath": ""},
        )
        store = {
            "volume.cfg": json.dumps(v).encode(),
            f"backups/backup_{p.backup}.cfg": json.dumps(bcfg).encode(),
        }
        for row, (_, data) in zip(rows, entries, strict=True):
            key = row["BlockChecksum"]
            store[f"blocks/{key[:2]}/{key[2:4]}/{key}.blk"] = pack(data)

        def get(key, bound, prefix=p.prefix, objects=store):
            require(key.startswith(prefix), "unexpected volume")
            data = objects[key[len(prefix) :]]
            require(0 < len(data) <= bound, "fixture GET budget")
            seen.append(key)
            return data

        before = len(seen)
        require(mirror(root, p, get) == 3 - n and len(seen) - before == 5 - n, "dedup proof")
        require(mirror(root, p, get) == 0 and len(seen) - before == 5 - n, "resume refetched")
    packed = pack(new)
    for data, digest in (
        (packed[:-1], checksum(new)),
        (packed + b"x", checksum(new)),
        (packed, checksum(a)),
    ):
        try:
            verify_block(data, digest)
        except ValueError:
            continue
        raise AssertionError("invalid block accepted")
    print("Two 8 MiB points mirrored; 4 then 3 exact GETs; zero GET on resume", flush=True)


def check(root):
    a, b, new = (content(x) for x in (b"A", b"B", b"C"))
    zero = bytes(BLOCK)
    for i, chunks in enumerate(((a, zero, b, zero), (a, zero, new, a)), 1):
        expected = hashlib.sha256(b"".join(chunks)).hexdigest()
        image = root / f"restored-{i}.raw"
        require(image.stat().st_size == 4 * BLOCK, "restored size")
        require(hashlib.sha256(image.read_bytes()).hexdigest() == expected, "restored image digest")
        print(f"Native restore {i}, 8388608 B SHA-256 {expected}")


if __name__ == "__main__":
    {"prepare": prepare, "check": check}[sys.argv[1]](Path(sys.argv[2]))
