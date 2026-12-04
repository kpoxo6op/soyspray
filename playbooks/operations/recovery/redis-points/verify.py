"""Validate bounded Redis 7 multipart persistence before starting the exact stock image."""

import gzip
import hashlib
import io
import re
import tarfile

RAW_LIMIT = 51 * 1024**2
PACK_LIMIT = 16 * 1024**2
MANIFEST = "appendonlydir/appendonly.aof.manifest"
PART = r"appendonly[.]aof[.][0-9]+[.](?:base[.](?:rdb|aof)|incr[.]aof)"


class Refused(ValueError):
    pass


def need(ok, why):
    if not ok:
        raise Refused(why)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def members(data):
    need(0 < len(data) <= RAW_LIMIT, "Redis archive outside size allowance")
    files = set()
    manifest = None
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as stream:
        for obj in stream:
            name = obj.name.removeprefix("./")
            if name == "appendonlydir" and obj.isdir():
                continue
            need(
                obj.isfile()
                and not obj.sparse
                and not obj.mode & 0o7000
                and name not in files
                and (name in (MANIFEST, "dump.rdb") or re.fullmatch("appendonlydir/" + PART, name))
                and len(files) < 256,
                "Unexpected Redis persistence member",
            )
            files.add(name)
            if name == MANIFEST:
                need(0 < obj.size <= 65536, "Invalid manifest length")
                manifest = stream.extractfile(obj).read().decode("ascii")
    need(manifest, "Multipart Redis manifest is absent")
    active = set()
    allowed = {MANIFEST, "dump.rdb"}
    for line in manifest.splitlines():
        match = re.fullmatch(
            "file (" + PART + r") seq ([0-9]+) type ([bih])(?: startoffset ([0-9]{1,20}))?", line
        )
        need(match and (match[4] is None or match[3] == "i"), "Invalid AOF manifest")
        name = "appendonlydir/" + match[1]
        need(name not in allowed, "Duplicate manifest member")
        allowed.add(name)
        if match[3] != "h":
            active.add(name)
    need(active and active <= files <= allowed, "Manifest and frozen files differ")
    return len(files)


def unpack(packed):
    need(0 < len(packed) <= PACK_LIMIT, "Compressed Redis point exceeds limit")
    with gzip.GzipFile(fileobj=io.BytesIO(packed)) as stream:
        data = stream.read(RAW_LIMIT + 1)
    members(data)
    return data
