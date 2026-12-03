"""Copy one exact native point through an injected, bounded GET-only transport.

Caller owns the single-writer lock, persistent attempt budget and capacity guard.
There is intentionally no default network transport or production entry point.
"""

import ctypes as c
import hashlib
import json
import os
import re
import secrets
import stat
from contextlib import contextmanager
from dataclasses import dataclass

MIB = 1024**2
BLOCK = 2 * MIB
MAX_PACKED = BLOCK + 65536


def require(condition, message):
    if not condition:
        raise ValueError(message)


def checksum(data):
    return hashlib.sha512(data).hexdigest()[:64]


def verify_block(packed, expected):
    """Verify a single complete bounded LZ4 frame using the system liblz4."""
    require(0 < len(packed) <= MAX_PACKED, "compressed size")
    lib = c.CDLL("liblz4.so.1")
    ctx = c.c_void_p()
    size = c.c_size_t
    lib.LZ4F_decompress.restype = size
    lib.LZ4F_isError.argtypes = [size]
    require(lib.LZ4F_createDecompressionContext(c.byref(ctx), 100) == 0, "lz4 context")
    try:
        out = c.create_string_buffer(BLOCK + 1)
        source = c.create_string_buffer(packed)
        read = written = 0
        while True:
            consumed, produced = size(len(packed) - read), size(BLOCK + 1 - written)
            hint = lib.LZ4F_decompress(
                ctx,
                c.byref(out, written),
                c.byref(produced),
                c.byref(source, read),
                c.byref(consumed),
                None,
            )
            require(not lib.LZ4F_isError(hint), "invalid lz4 frame")
            read += consumed.value
            written += produced.value
            if hint == 0:
                break
            require((consumed.value or produced.value) and written <= BLOCK, "incomplete lz4 frame")
        require(read == len(packed) and written == BLOCK, "native block size")
        require(checksum(out.raw[:BLOCK]) == expected, "native block checksum")
    finally:
        lib.LZ4F_freeDecompressionContext(ctx)


@dataclass(frozen=True)
class Point:
    volume: str
    backup: str
    snapshot: str
    captured: str
    created: str
    size: int
    mapped: int

    def __post_init__(self):
        for value in (self.volume, self.backup, self.snapshot):
            require(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,127}", value), "unsafe native name")
        require(
            0 < self.mapped <= self.size <= 10 * 1024 * MIB
            and self.size % BLOCK == self.mapped % BLOCK == 0,
            "invalid volume sizes",
        )

    @property
    def prefix(self):
        h = checksum(self.volume.encode())
        return f"backupstore/volumes/{h[:2]}/{h[2:4]}/{self.volume}/"


def mapping(point, vdata, bdata):
    def unique(items):
        obj, folded = {}, set()
        for key, value in items:
            require(key.casefold() not in folded, "duplicate config field or case alias")
            obj[key] = value
            folded.add(key.casefold())
        return obj

    v, b = (json.loads(blob, object_pairs_hook=unique) for blob in (vdata, bdata))

    # Go decodes struct keys case-insensitively, including omitted optional keys.
    def reject_aliases(obj, names):
        canonical = {k.casefold(): k for k in names.split()}
        for key in obj:
            require(canonical.get(key.casefold(), key) == key, "noncanonical native key")

    reject_aliases(
        v, "Name Size BackingImageName BackingImageChecksum CompressionMethod DataEngine"
    )
    reject_aliases(
        b,
        "Name VolumeName SnapshotName CreatedTime SnapshotCreatedAt Size CompressionMethod "
        "SingleFile Blocks Parameters ProcessingBlocks",
    )
    require(b.get("ProcessingBlocks") in (None, {}), "unexpected in-progress block map")
    require((b.get("SingleFile") or {}) in ({}, {"FilePath": ""}), "single-file state")
    require(
        v["Name"] == point.volume
        and int(v["Size"]) == point.size
        and all(
            v.get(key) in (None, "", '""') for key in ("BackingImageName", "BackingImageChecksum")
        ),
        "volume identity/backing",
    )
    require(
        (b["VolumeName"], b["Name"], b["SnapshotName"], b["SnapshotCreatedAt"], b["CreatedTime"])
        == (point.volume, point.backup, point.snapshot, point.captured, point.created),
        "point identity",
    )
    require(
        b["CompressionMethod"] == "lz4"
        and int(b["Size"]) == point.mapped
        and not any((b.get("SingleFile") or {}).values()),
        "native backup format",
    )
    require(
        (b.get("Parameters") or {}).get("backup-block-size", "") in ("", "0", "2Mi", "2097152"),
        "native block size",
    )
    rows = b["Blocks"]
    require(isinstance(rows, list) and len(rows) == point.mapped // BLOCK, "mapping count")
    offsets = set()
    hashes = set()
    for row in rows:
        require(set(row) == {"Offset", "BlockChecksum"}, "unexpected mapping fields")
        offset, key = row["Offset"], row["BlockChecksum"]
        require(
            type(offset) is int
            and offset % BLOCK == 0
            and 0 <= offset <= point.size - BLOCK
            and offset not in offsets,
            "invalid native offset",
        )
        require(isinstance(key, str) and re.fullmatch("[0-9a-f]{64}", key), "invalid block key")
        offsets.add(offset)
        hashes.add(key)
    return sorted(hashes)


class PrivateTree:
    """All paths below the receiver-attested root are opened relative to a pinned directory FD."""

    dirflags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW

    def __init__(self, fd):
        self.fd = fd
        self.dev = os.fstat(fd).st_dev
        self.check(fd, True)

    def check(self, fd, directory=False):
        st = os.fstat(fd)
        require(
            st.st_dev == self.dev
            and st.st_uid == os.geteuid()
            and not st.st_mode & 0o077
            and (stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode)),
            "untrusted bridge inode",
        )
        return st

    @contextmanager
    def parent(self, key, create=False):
        parts = key.split("/")
        require(
            all(re.fullmatch(r"[A-Za-z0-9_.-]+", k) and k not in (".", "..") for k in parts),
            "invalid private path",
        )
        fd = os.dup(self.fd)
        try:
            for part in parts[:-1]:
                if create:
                    try:
                        os.mkdir(part, 0o700, dir_fd=fd)
                        os.fsync(fd)
                    except FileExistsError:
                        pass
                sub = os.open(part, self.dirflags, dir_fd=fd)
                os.close(fd)
                fd = sub
                self.check(fd, True)
            yield fd, parts[-1]
        finally:
            os.close(fd)

    def read(self, key, limit):
        try:
            with self.parent(key) as (dfd, name):
                fd = os.open(name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=dfd)
                with os.fdopen(fd, "rb") as stream:
                    st = self.check(fd)
                    require(0 < st.st_size <= limit, "private object exceeds bound")
                    data = stream.read(limit + 1)
                    after = self.check(fd)
                    require(
                        st.st_size == after.st_size == len(data)
                        and st.st_ctime_ns == after.st_ctime_ns,
                        "private object changed",
                    )
                    return data
        except FileNotFoundError:
            return None

    def publish(self, key, data):
        prior = self.read(key, len(data))
        if prior is not None:
            require(prior == data, "immutable object differs")
            return
        with self.parent(key, create=True) as (dfd, name):
            tmp = ".tmp-" + secrets.token_hex(12)
            fd = os.open(
                tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=dfd
            )
            try:
                with os.fdopen(fd, "wb") as output:
                    output.write(data)
                    output.flush()
                    os.fsync(fd)
                os.link(tmp, name, src_dir_fd=dfd, dst_dir_fd=dfd, follow_symlinks=False)
                os.fsync(dfd)
            finally:
                os.unlink(tmp, dir_fd=dfd)

    def link(self, existing, new):
        with self.parent(existing) as (src, old), self.parent(new, create=True) as (dst, name):
            st = os.stat(old, dir_fd=src, follow_symlinks=False)
            require(stat.S_ISREG(st.st_mode) and st.st_dev == self.dev, "cache member changed")
            try:
                os.link(old, name, src_dir_fd=src, dst_dir_fd=dst, follow_symlinks=False)
                os.fsync(dst)
            except FileExistsError:
                current = os.stat(name, dir_fd=dst, follow_symlinks=False)
                require(os.path.samestat(st, current), "view/cache mismatch")


def mirror(root, point, get, admit_blocks=None):
    """Each immutable point keeps its own captured volume.cfg and links verified blocks."""
    fd = os.dup(root) if isinstance(root, int) else os.open(root, PrivateTree.dirflags)
    try:
        return _mirror(PrivateTree(fd), point, get, admit_blocks)
    finally:
        os.close(fd)


def _mirror(tree, point, get, admit_blocks):
    cache = f"cache/{point.volume}/"
    view = f"points/{point.volume}/{point.backup}/"
    target = view + "store/" + point.prefix
    bkey = "backups/backup_" + point.backup + ".cfg"

    def config(suffix):
        data = tree.read(target + suffix, MIB)
        if data is None:
            data = get(point.prefix + suffix, MIB)
        require(0 < len(data) <= MIB, "configuration size")
        return data

    vd, bd = config("volume.cfg"), config(bkey)
    hashes = mapping(point, vd, bd)
    cfg_hash = hashlib.sha256(bd).hexdigest()
    if admit_blocks:
        admit_blocks(point, cfg_hash, hashes)
    tree.publish(target + "volume.cfg", vd)
    tree.publish(target + bkey, bd)
    fetched = packed_bytes = 0
    for key in hashes:
        rel = f"blocks/{key[:2]}/{key[2:4]}/{key}.blk"
        data = tree.read(cache + rel, MAX_PACKED)
        if data is None:
            data = get(point.prefix + rel, MAX_PACKED)
            verify_block(data, key)
            tree.publish(cache + rel, data)
            fetched += 1
        else:
            verify_block(data, key)
        packed_bytes += len(data)
        tree.link(cache + rel, target + rel)
    receipt = {
        "volume": point.volume,
        "point": point.backup,
        "snapshot": point.snapshot,
        "captured": point.captured,
        "volume_cfg_sha256": hashlib.sha256(vd).hexdigest(),
        "backup_cfg_sha256": cfg_hash,
        "unique_blocks": len(hashes),
        "config_bytes": len(vd) + len(bd),
        "packed_unique_bytes": packed_bytes,
    }
    tree.publish(view + "complete.json", json.dumps(receipt, sort_keys=True).encode())
    return fetched
