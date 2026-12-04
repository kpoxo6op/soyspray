"""Public, pinned identity of the separately authorized Redis capture."""

import bridge

CLAIM = "redis-data-redis-master-0"
PVC_UID = "ca4bbe4d-6f2a-4417-b483-4d16170740ae"
VOLUME_UID = "af124bd2-08a8-4f7a-8e93-edd21b3f8302"
BACKUP_UID = "af6259bf-8c64-4fcc-bd04-80487c0c7af6"
POINT = bridge.Point(
    "pvc-" + PVC_UID,
    "backup-d841a13212a24337",
    "durable--24f860b0-25c9-4b80-902f-1de7d8d739cf",
    "2026-12-02T15:47:54Z",
    "2026-12-02T15:48:01Z",
    8 * 1024 * bridge.MIB,
    198 * bridge.BLOCK,
)
ANCHOR = (POINT.volume, VOLUME_UID, "redis/" + CLAIM, POINT.backup, BACKUP_UID, 198)
