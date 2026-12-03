"""Stream a declared recovery-input catalog into an encrypted sink; verify without extraction."""

import hashlib
import io
import json
import re
import stat
import struct
import zipfile
from pathlib import PurePosixPath

LIMIT = 16 * 1024**2
MAX_FILES = 512
CHUNK = 65536
NODE_FILES = {"fstab", "hostname", "hosts", "50-cloud-init.yaml"}
NODES = {f"nodes/node-{n}/{name}" for n in range(3) for name in NODE_FILES}
MODELS = {
    "gi-v7.tflite": "e61dd9f2880f226b05b8f9885c053fa7ec7805170c3f3b4d56427c6294cb4be0",
    "gi-v2.tflite": "4b89c92d8500243404a77af30a7d8f8a618718403a355a3564e18108bc8f9739",
}
REQUIRED_LOCAL = {
    "local/kubeconfig",
    "local/ssh/config",
    "local/ssh/known_hosts",
    "local/aws/config",
}


def require(condition):
    if not condition:
        raise ValueError("Recovery archive verification failed")


def catalog_fingerprint(names):
    # Keep this metadata private. Use an independently enrolled name set to establish coverage.
    return hashlib.sha256(
        json.dumps(sorted(names), ensure_ascii=True, separators=(",", ":")).encode()
    ).hexdigest()


def validate_names(names, models):
    require(0 < len(names) <= MAX_FILES and len(set(names)) == len(names))
    for name in names:
        path = PurePosixPath(name)
        require(
            isinstance(name, str)
            and name == str(path)
            and not path.is_absolute()
            and ".." not in path.parts
            and all(ord(c) >= 32 for c in name)
            and "\\" not in name
            and 0 < len(name.encode()) <= 512
        )
        require(
            name in NODES
            or name in {"voice/" + m for m in models}
            or name in REQUIRED_LOCAL
            or name == "local/aws/credentials"
            or any(
                name.startswith("local/" + p + "/")
                for p in ("recovery", "kubespray", "kube-files", "ssh")
            )
        )
    require(
        NODES <= names
        and REQUIRED_LOCAL <= names
        and any(n.startswith("local/kubespray/") for n in names)
    )
    require(
        {"voice/" + m for m in models} <= names
        and {"local/recovery/voice-models/" + m for m in models} <= names
    )


def summarize(stream, name, remaining, models, destination=None):
    digest = hashlib.sha256()
    size = 0
    prefix = bytearray()
    while part := stream.read(CHUNK):
        size += len(part)
        require(size <= remaining)
        prefix.extend(part[: max(0, 64 - len(prefix))])
        digest.update(part)
        if destination is not None:
            destination.write(part)
    if name.startswith("nodes/") and name.endswith("/hostname"):
        require(size <= 64 and bytes(prefix).strip() == name.split("/")[1].encode())
    if name.startswith(("voice/", "local/recovery/voice-models/")):
        model = name.rsplit("/", 1)[-1]
        if model in models:
            require(bytes(prefix[4:8]) == b"TFL3" and digest.hexdigest() == models[model])
    return {"bytes": size, "sha256": digest.hexdigest()}


def produce(wire, catalog, expected_catalog, models=None):
    """Catalog returns logical name -> context manager factory; no source metadata leaves the envelope."""
    models = MODELS if models is None else models
    sources = catalog()
    validate_names(set(sources), models)
    require(catalog_fingerprint(sources) == expected_catalog)
    manifest = {}
    total = 0
    with zipfile.ZipFile(wire, "w", compression=zipfile.ZIP_STORED, allowZip64=False) as archive:
        for name in sorted(sources):
            with sources[name]() as source, archive.open(name, "w") as entry:
                item = summarize(source, name, LIMIT - total, models, entry)
            manifest[name] = item
            total += item["bytes"]
        # Re-open the approved catalog. This also detects a newly added or removed member.
        current = catalog()
        require(current.keys() == sources.keys())
        for name, opener in current.items():
            with opener() as source:
                require(summarize(source, name, manifest[name]["bytes"], models) == manifest[name])
        archive.writestr(
            "manifest.json", json.dumps(manifest, sort_keys=True, separators=(",", ":"))
        )


def verify_archive(plaintext, expected_catalog, models=None):
    models = MODELS if models is None else models
    require(22 <= len(plaintext) <= LIMIT and plaintext.startswith(b"PK\x03\x04"))
    # Bound the central directory before zipfile allocates its entry table. No ZIP64, split archive or comment.
    sig, disk, cd_disk, per_disk, count, cd_size, cd_pos, comment = struct.unpack(
        "<4s4H2LH", plaintext[-22:]
    )
    require(
        sig == b"PK\x05\x06"
        and disk == cd_disk == comment == 0
        and 1 < count == per_disk <= MAX_FILES + 1
        and cd_size <= (MAX_FILES + 1) * 600
        and cd_pos + cd_size == len(plaintext) - 22
    )
    with zipfile.ZipFile(io.BytesIO(plaintext)) as archive:
        records = archive.infolist()
        names = [item.filename for item in records]
        require(
            len(records) == count and len(names) == len(set(names)) and names[-1] == "manifest.json"
        )
        validate_names(set(names[:-1]), models)
        require(catalog_fingerprint(names[:-1]) == expected_catalog)
        for item in records:
            require(
                item.orig_filename == item.filename
                and item.compress_type == zipfile.ZIP_STORED
                and not item.flag_bits & 1
                and not item.is_dir()
                and item.file_size == item.compress_size
                and stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG)
            )
        require(records[-1].file_size <= 512 * 1024 and sum(i.file_size for i in records) <= LIMIT)
        manifest = json.loads(archive.read(records[-1]))
        require(isinstance(manifest, dict) and set(manifest) == set(names[:-1]))
        total = 0
        for entry in records[:-1]:
            with archive.open(entry) as stream:
                actual = summarize(stream, entry.filename, LIMIT - total, models)
            claimed = manifest[entry.filename]
            require(
                isinstance(claimed, dict)
                and type(claimed.get("bytes")) is int
                and re.fullmatch("[0-9a-f]{64}", claimed.get("sha256", ""))
                and actual == claimed
            )
            total += actual["bytes"]
    return {"integrity": "verified", "members_verified": len(manifest), "bytes_verified": total}
