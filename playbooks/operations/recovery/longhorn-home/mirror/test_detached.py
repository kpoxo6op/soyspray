import io
import json
import os
import struct
import tempfile
from pathlib import Path

import pytest
from anchor import OFFLINE_POINTS
from bridge import BLOCK, MIB, Point, PrivateTree, checksum, mirror
from detached import objects, reader_args, reader_program, source, validate_pod
from detached_reader import bounded_cfg, frame, receive_blocks, receive_configs, verify_raw
from fixture import NOW, VOLUME, content, pack


def test_private_committed_point_to_sparse_10gib_raw(tmp_path):
    # All payload is fabricated. The backing tmpfs allocates one 2 MiB data extent.
    point = Point(VOLUME, "backup-sparse", "snapshot-sparse", NOW, NOW, 10 * 1024 * MIB, BLOCK)
    data = content(b"Q")
    key = checksum(data)
    offset = point.size - BLOCK
    vd = json.dumps({"Name": point.volume, "Size": str(point.size)}).encode()
    bd = json.dumps(
        {
            "Name": point.backup,
            "VolumeName": point.volume,
            "Size": str(BLOCK),
            "SnapshotName": point.snapshot,
            "CreatedTime": NOW,
            "SnapshotCreatedAt": NOW,
            "CompressionMethod": "lz4",
            "Blocks": [{"Offset": offset, "BlockChecksum": key}],
        }
    ).encode()
    objects = {
        point.prefix + "volume.cfg": vd,
        point.prefix + "backups/backup_" + point.backup + ".cfg": bd,
        point.prefix + f"blocks/{key[:2]}/{key[2:4]}/{key}.blk": pack(data),
    }
    with tempfile.TemporaryDirectory(dir="/dev/shm") as tmp:
        root = Path(tmp)
        src = root / "sender"
        src.mkdir(mode=0o700)
        dst = root / "reader"
        dst.mkdir()
        assert mirror(src, point, lambda name, cap: objects[name]) == 1
        fd = os.open(src, PrivateTree.dirflags)
        try:
            chunks, receipt = source(PrivateTree(fd), point)
            message = b"".join(struct.pack(">I", len(buf)) + buf for buf in chunks)
        finally:
            os.close(fd)
        stream = io.BytesIO(message + bytes(4))
        keys = receive_configs(dst, point, stream)
        receive_blocks(dst / "store" / point.prefix, keys, stream)
        # Exercise the exact -I/-B bootstrap sent by kubectl exec, including module resolution.
        import subprocess

        other = root / "wire"
        other.mkdir()
        tool = reader_program()
        cfg_batch = b"".join(struct.pack(">I", len(x)) + x for x in (vd, bd)) + bytes(4)
        subprocess.run(
            reader_args("configs", point, tool),
            input=tool + cfg_batch,
            cwd=other,
            check=True,
            capture_output=True,
        )
        assert (other / "store" / point.prefix / "volume.cfg").read_bytes() == vd
        raw = dst / "result.raw"
        with raw.open("wb") as f:
            f.truncate(point.size)
            os.pwrite(f.fileno(), data, offset)
        result = verify_raw(raw, point, vd, bd)
        assert result["allocated_bytes"] <= BLOCK + 4096 and result["verified_offsets"] == 1
        assert result["backup_cfg_sha256"] == receipt["backup_cfg_sha256"]
        with raw.open("r+b") as f:
            os.pwrite(f.fileno(), b"bad", 8192)
        with pytest.raises(ValueError, match="unmapped extent"):
            verify_raw(raw, point, vd, bd)
        with raw.open("r+b") as f:
            os.pwrite(f.fileno(), b"X", offset)
        with pytest.raises(ValueError, match="restored extent"):
            verify_raw(raw, point, vd, bd)


@pytest.mark.parametrize(
    "msg",
    [
        b"",
        b"123",
        struct.pack(">I", 0),
        struct.pack(">I", 6) + b"1" * 6,
        struct.pack(">I", 5) + b"12",
    ],
)
def test_frame_bounds(msg):
    with pytest.raises(ValueError):
        frame(io.BytesIO(msg), 5)


def test_missing_or_substituted_scratch_is_not_accepted():
    with tempfile.TemporaryDirectory(dir="/dev/shm") as tmp:
        path = Path(tmp) / "manifest"
        path.symlink_to("/dev/null")
        with pytest.raises(OSError):
            bounded_cfg(path)


def test_workload_is_resource_bounded_without_credentials_or_writer_mounts():
    import copy

    run = "a" * 16
    _, policy, desired = objects(run, next(iter(OFFLINE_POINTS.values())))
    observed = copy.deepcopy(desired)
    observed["spec"]["nodeName"] = "node-1"
    assert policy["spec"] == {"podSelector": {}, "policyTypes": ["Ingress", "Egress"]}
    validate_pod(observed, desired, run)
    observed["spec"]["volumes"].append({"name": "secret", "secret": {"secretName": "foreign"}})
    with pytest.raises(ValueError):
        validate_pod(observed, desired, run)
