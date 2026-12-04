"""Frozen grant for the 2 December Redis point. No generic runtime profile selection."""

import importlib
import json
import os
import sys
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMON = HERE / "shared" if HERE.parent == Path("/opt") else HERE.parent / "mirror"
sys.path.insert(0, str(COMMON))

anchor = importlib.import_module("anchor")
bridge = importlib.import_module("bridge")
transport = importlib.import_module("receiver")

GETS = 200
BYTES = 430_309_376
identity = importlib.import_module("redis_point")
CLAIM, POINT, ANCHOR, PVC_UID = identity.CLAIM, identity.POINT, identity.ANCHOR, identity.PVC_UID
LEAF = ".soyspray-aws-redis-anchor-v1"


def admit_live():
    def get(kind, name, namespace=None):
        args = ["-n", namespace] if namespace else []
        return json.loads(
            transport.show(
                "/usr/local/bin/kubectl",
                "--kubeconfig=/etc/kubernetes/admin.conf",
                "--request-timeout=12s",
                "get",
                kind,
                name,
                *args,
                "-o",
                "json",
            )
        )

    claim = get("pvc", CLAIM, "redis")
    volume = get("pv", POINT.volume)
    cm = claim["metadata"]
    pv = volume["spec"]
    bridge.require(
        cm["uid"] == PVC_UID
        and cm["namespace"] == "redis"
        and cm["name"] == CLAIM
        and not cm.get("deletionTimestamp")
        and not volume["metadata"].get("deletionTimestamp")
        and claim["status"]["phase"] == volume["status"]["phase"] == "Bound"
        and claim["spec"]["volumeName"] == volume["metadata"]["name"] == POINT.volume
        and (pv["claimRef"]["name"], pv["claimRef"]["namespace"], pv["claimRef"]["uid"])
        == (CLAIM, "redis", PVC_UID)
        and pv["csi"]["driver"] == "driver.longhorn.io"
        and pv["csi"]["volumeHandle"] == POINT.volume,
        "Redis PVC/PV binding changed",
    )
    return anchor.admit_point(
        ANCHOR,
        get("volumes.longhorn.io", POINT.volume, "longhorn-system"),
        get("backups.longhorn.io", POINT.backup, "longhorn-system"),
        POINT,
    )


def prior_receipts(root):
    tree = bridge.PrivateTree(root)
    for point in anchor.OFFLINE_POINTS.values():
        data = tree.read(f"points/{point.volume}/{point.backup}/complete.json", 4096)
        bridge.require(data is not None, "Original three anchor receipts required")
        receipt = json.loads(data)
        bridge.require(
            (receipt["volume"], receipt["point"], receipt["snapshot"], receipt["captured"])
            == (point.volume, point.backup, point.snapshot, point.captured)
            and 0 < receipt["unique_blocks"] <= point.mapped // bridge.BLOCK,
            "Original anchor receipt mismatch",
        )


@contextmanager
def open_root(create=False):
    # The prior private root authenticates the existing 16 GiB image and its mount. This code
    # never creates the prior root, writes its ledger, or aliases its grant namespace.
    with transport.open_root() as prior:
        prior_receipts(prior)
        with transport.fd_open("..", transport.DIR, prior) as mount:
            transport.require(os.fstat(mount).st_dev == os.fstat(prior).st_dev, "Unexpected mount")
            if create:
                try:
                    os.mkdir(LEAF, 0o700, dir_fd=mount)
                except FileExistsError:
                    pass
                os.fsync(mount)
            with transport.fd_open(LEAF, transport.DIR, mount) as fd:
                bridge.PrivateTree(fd)
                transport.require(
                    os.fstat(fd).st_dev == os.fstat(prior).st_dev
                    and os.fstat(fd).st_mode & 0o777 == 0o700,
                    "Unsafe Redis grant root",
                )
                yield fd
