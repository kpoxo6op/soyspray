import json

import mirror
import pytest


def fixture():
    labels = {"soyspray-" + key: value for key, value in mirror.LABELS.items()}
    volume = {
        "Name": mirror.VOLUME,
        "Size": str(1024 * mirror.MIB),
        "BackingImageName": '""',
    }
    backup = {
        "Name": mirror.BACKUP,
        "SnapshotName": mirror.BACKUP,
        "VolumeName": mirror.VOLUME,
        "CreatedTime": "2026-12-03T03:01:39Z",
        "Size": str(mirror.MAPPED),
        "CompressionMethod": "lz4",
        "Labels": labels,
        "Blocks": [
            {"Offset": i * mirror.BLOCK, "BlockChecksum": f"{i:064x}"}
            for i in range(mirror.MAPPED // mirror.BLOCK)
        ],
    }
    return volume, backup


def test_exact_bounded_mirror(tmp_path):
    volume, backup = fixture()
    calls = []

    def fetch(key, cap):
        calls.append((key, cap))
        if key == "volume.cfg":
            return json.dumps(volume).encode()
        if key == "backups/backup_" + mirror.BACKUP + ".cfg":
            return json.dumps(backup).encode()
        assert key.startswith("blocks/") and key.endswith(".blk")
        return b"stored"

    mirror.mirror(tmp_path, fetch)
    assert len(calls) == 57
    assert len(list(tmp_path.rglob("*.blk"))) == 55


@pytest.mark.parametrize(
    "problem",
    [
        "traversal",
        "unaligned",
        "wrong_block_size",
        "overlap",
        "out_of_range",
        "wrong_receipt",
        "other_archive",
        "backing",
        "truncated",
    ],
)
def test_malformed_config(problem):
    vol, backup = fixture()
    last = backup["Blocks"][-1]
    if problem == "traversal":
        last["BlockChecksum"] = "../" + "a" * 61
    elif problem == "wrong_block_size":
        backup["Parameters"] = {"backup-block-size": "8Mi"}
    elif problem == "unaligned":
        last["Offset"] += 1
    elif problem == "overlap":
        last["Offset"] = 0
    elif problem == "out_of_range":
        last["Offset"] = 1024 * mirror.MIB
    elif problem == "wrong_receipt":
        backup["Labels"]["soyspray-tree"] = "f" * 64
    elif problem == "other_archive":
        backup["Name"] += "-other"
    elif problem == "backing":
        vol["BackingImageName"] = "something"
    else:
        backup["Blocks"].pop()
    with pytest.raises(ValueError):
        mirror.references(vol, backup)
