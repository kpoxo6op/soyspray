"""Read-only admission of the three observed anchor CRs. No AWS/network client."""

import json
import sys

from bridge import BLOCK, MAX_PACKED, MIB, Point, require

TARGET = "critical-s3"
BASE = "s3://soyspray-recovery-au2-403732031071@ap-southeast-2/longhorn/"
# Volume, volume UID, claim, native backup, backup UID, mapped blocks in this grant.
ANCHORS = (
    (
        "pvc-49aaa871-5b77-4c68-8cc7-1b3e76f3384d",
        "fbc175fe-7149-4a96-a609-7fa5a461d05a",
        "obsidian/obsidian-livesync-couchdb-rescue-longhorn",
        "backup-6c543c7adbaa4cfe",
        "9c77d8c4-b2ef-45d4-b0b2-bcc1492e23d0",
        254,
    ),
    (
        "pvc-0cafb217-3fe4-4a65-bcd7-3252d4eb2754",
        "bb9eeb8f-e474-462a-89cb-2119a5ad022e",
        "media/dispatcharr-data",
        "backup-5a33ae6672af4af3",
        "db8e70a4-ec6d-47e8-aa05-1486de8b0e98",
        246,
    ),
    (
        "pvc-ee997b0e-d7c7-40e2-a48f-de964de7769d",
        "ffd55b9a-00e2-423e-b512-c12c43df854c",
        "media/lazylibrarian-books",
        "backup-e5e51be049794f2f",
        "89c1f8bd-d722-4eb8-aa20-645cb87cce72",
        139,
    ),
)


def admit(anchor, volume, backup):
    return admit_point(anchor, volume, backup, OFFLINE_POINTS[anchor[0]])


def admit_point(anchor, volume, backup, expected):
    name, uid, claim, bname, buid, count = anchor
    spec = volume["spec"]
    ks = volume["status"]["kubernetesStatus"]
    vm, bm, bs = volume["metadata"], backup["metadata"], backup["status"]
    for obj, meta, kind in ((volume, vm, "Volume"), (backup, bm, "Backup")):
        require(
            obj["apiVersion"] == "longhorn.io/v1beta2"
            and obj["kind"] == kind
            and meta["namespace"] == "longhorn-system"
            and not meta.get("deletionTimestamp"),
            "wrong or terminating resource",
        )
    require(
        (vm["name"], vm["uid"], bm["name"], bm["uid"]) == (name, uid, bname, buid),
        "anchor UID/name changed",
    )
    require(
        f"{ks['namespace']}/{ks['pvcName']}" == claim and ks["pvName"] == name,
        "production PVC identity differs",
    )
    require(
        spec["dataEngine"] == "v1"
        and not spec["backingImage"]
        and int(spec["backupBlockSize"]) == BLOCK
        and int(spec["size"]) == expected.size
        and spec["backupTargetName"] == TARGET,
        "volume geometry",
    )
    require(
        bs["state"] == "Completed"
        and bs["progress"] == 100
        and not bs["volumeBackingImageName"]
        and bs["compressionMethod"] == "lz4"
        and bs["backupTargetName"] == TARGET
        and bm["labels"]["backup-target"] == TARGET
        and bm["labels"]["backup-volume"] == name
        and int(bs["size"]) == count * BLOCK
        and bs["volumeName"] == name
        and bs["volumeSize"] == spec["size"]
        and bs["snapshotName"] == backup["spec"]["snapshotName"]
        and bs["url"] == BASE + f"?backup={bname}&volume={name}",
        "backup identity/completion",
    )
    point = Point(
        name,
        bname,
        bs["snapshotName"],
        bs["snapshotCreatedAt"],
        bs["backupCreatedAt"],
        int(bs["volumeSize"]),
        int(bs["size"]),
    )
    require(point == expected, "observed source capture changed")
    return point


# Offline recovery binds the archived manifests to the exact source captures in the grant.
CAPTURES = (
    (
        "critical-5909e789-db5f-4236-b308-242e9c39fd1b",
        "2026-12-03T04:00:06Z",
        "2026-12-03T04:00:10Z",
    ),
    (
        "durable--626949e8-20dd-4bba-b469-8295c4236c59",
        "2026-12-02T15:45:36Z",
        "2026-12-02T15:45:43Z",
    ),
    (
        "durable--973c6ffd-e01a-43e0-bfd7-f8cc6a8ffe1a",
        "2026-12-02T15:48:09Z",
        "2026-12-02T15:48:12Z",
    ),
)
OFFLINE_POINTS = {
    row[0]: Point(row[0], row[3], *capture, 10 * 1024 * MIB, row[5] * BLOCK)
    for row, capture in zip(ANCHORS, CAPTURES, strict=True)
}


if __name__ == "__main__":
    items = json.load(sys.stdin)["items"]
    require(len(items) == 6, "expected three volumes and three pinned completed backups")
    by_uid = {obj["metadata"]["uid"]: obj for obj in items}
    for row in ANCHORS:
        point = admit(row, by_uid[row[1]], by_uid[row[4]])
        print(
            f"{row[2]}: {point.backup}, maximum GETs {2 + row[5]}, bytes {2 * MIB + row[5] * MAX_PACKED}"
        )
