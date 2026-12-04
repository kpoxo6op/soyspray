"""Fixed-size content-addressed chunks and reversible, bounded Vaultwarden logical tar archives."""

import hashlib
import io
import json
import os
import re
import tarfile
from pathlib import PurePosixPath

LIMIT = 16 * 1024**2
CHUNK = 256 * 1024
MARK = ".soyspray-vw-ready"


class Stop(ValueError):
    pass


def need(ok, reason):
    if not ok:
        raise Stop(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unpack(data, output=None):
    need(0 < len(data) <= LIMIT, "Unexpected tar length")
    seen = set()
    size = 0
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as tf:
        for item in tf:
            name = item.name.removeprefix("./")
            path = PurePosixPath(name)
            need(
                name
                and len(name.encode()) <= 1024
                and len(seen) < 2048
                and not path.is_absolute()
                and str(path) == name
                and ".." not in path.parts
                and bool(path.parts)
                and name not in seen
                and not any(ord(c) < 32 for c in name)
                and path.parts[0]
                not in {
                    "lost+found",
                    MARK,
                    "db.sqlite3-shm",
                    "db.sqlite3-wal",
                    "db.sqlite3-journal",
                }
                and (item.isfile() or item.isdir())
                and not item.sparse
                and item.size >= 0,
                "Unsupported archive member",
            )
            seen.add(name)
            size += item.size
            need(
                size <= LIMIT
                and (not item.mode & 0o7000 or (item.isdir() and item.mode & 0o7000 == 0o2000)),
                "Unexpected archive permissions or size",
            )
            if output is None:
                continue
            dest = output.joinpath(*path.parts)
            if item.isdir():
                dest.mkdir(mode=0o700, parents=True, exist_ok=True)
            else:
                dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with tf.extractfile(item) as src, dest.open("xb") as out:
                    out.write(src.read(item.size + 1))
                need(dest.stat().st_size == item.size, "Truncated member")
    need({"db.sqlite3", "rsa_key.pem"} <= seen, "Missing database or signing key")
    return {"entries": len(seen), "file_bytes": size}


def assemble(tree, slot, identities):
    body = tree.read("points/" + slot + ".json", 65536)
    need(body, "Known half-hour is absent")
    m = json.loads(body)
    check_identities(m, slot, identities)
    chunks = []
    for h in m["chunks"]:
        raw = tree.read("chunks/" + h[:2] + "/" + h + ".bin", CHUNK)
        need(raw is not None and digest(raw) == h, "Chunk digest mismatch")
        chunks.append(raw)
    data = b"".join(chunks)
    need(len(data) == m["tar_bytes"] and digest(data) == m["sha256"], "Archive digest mismatch")
    return data, m


def check_identities(m, slot, identities):
    need(
        re.fullmatch("[0-9]{12}", slot)
        and m["slot"] == slot
        and m["schema"] == "vaultwarden-logical-v1"
        and m["identities"] == identities
        and type(m["captured"]) is int
        and 0 < m["tar_bytes"] <= LIMIT
        and re.fullmatch("[0-9a-f]{64}", m["sha256"])
        and 0 < len(m["chunks"]) <= LIMIT // CHUNK
        and all(re.fullmatch("[0-9a-f]{64}", h) for h in m["chunks"]),
        "Source identity or manifest differs",
    )


def publish(tree, data, slot, captured, identities):
    unpack(data)
    hashes = []
    added = 0
    for entry in range(0, len(data), CHUNK):
        block = data[entry : entry + CHUNK]
        h = digest(block)
        key = "chunks/" + h[:2] + "/" + h + ".bin"
        prev = tree.read(key, CHUNK)
        if prev is None:
            tree.publish(key, block)
            added += len(block)
        else:
            need(prev == block, "Changed stored block")
        hashes.append(h)
    m = {
        "schema": "vaultwarden-logical-v1",
        "slot": slot,
        "captured": captured,
        "identities": identities,
        "tar_bytes": len(data),
        "sha256": digest(data),
        "chunks": hashes,
        "new_bytes": added,
    }
    check_identities(m, slot, identities)
    tree.publish("points/" + slot + ".json", json.dumps(m, sort_keys=True).encode())
    return m


def used(fd):
    count = size = 0
    for _, dirs, files, at in os.fwalk(".", dir_fd=fd, follow_symlinks=False):
        count += len(dirs) + len(files)
        need(count <= 20000, "Private point inventory exceeds its limit")
        for name in files:
            meta = os.stat(name, dir_fd=at, follow_symlinks=False)
            need(meta.st_dev == os.fstat(fd).st_dev, "Point storage changed filesystem")
            size += meta.st_blocks * 512
    return size
