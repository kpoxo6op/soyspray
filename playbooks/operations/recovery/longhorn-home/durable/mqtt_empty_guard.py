"""Fail-closed classification for the recorded invalid-label backup failure.

This admission check performs no mutation. A caller must independently list the
entire exact receiver prefix with the dedicated reader and recheck all live
identities under the maintenance lock before any subsequent action.
"""

import hashlib
import re

from pilot import matches, require


def receiver_prefix(clone):
    require(
        re.fullmatch(r"pvc-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", clone),
        "Invalid clone",
    )
    h = hashlib.sha512(clone.encode()).hexdigest()[:64]
    return f"longhorn/backupstore/volumes/{h[:2]}/{h[2:4]}/{clone}/"


def admit(backup, intent, backup_ticket, expected_labels, listing):
    """Check the original immutable attempt and a complete exact-prefix listing."""
    clone, point, attempt = intent["clone"], intent["point"], intent["attempt"]
    prefix = receiver_prefix(clone)
    require(re.fullmatch(r"[0-9a-f]{32}", attempt), "Invalid attempt")
    meta, spec, status = backup["metadata"], backup["spec"], backup["status"]
    require(
        meta.get("uid") == backup_ticket.get("uid")
        and backup_ticket.get("attempt") == attempt
        and meta.get("name") == point
        and not meta.get("deletionTimestamp")
        and matches(expected_labels, meta.get("labels", {}))
        and meta.get("labels", {}).get("backup-volume") == clone
        and spec.get("snapshotName") == point
        and spec.get("labels", {}).get("soyspray-attempt") == attempt
        and spec.get("labels", {}).get("soyspray-clone") == clone
        and spec.get("labels", {}).get("soyspray-csi-publisher") == ""
        and status.get("state") == "Error"
        and status.get("progress") == 0
        and not status.get("url")
        and not status.get("backupCreatedAt")
        and "invalid empty value for label with key soyspray-csi-publisher"
        in status.get("error", ""),
        "Failed backup or immutable lineage differs",
    )
    require(
        listing.get("Prefix") == prefix
        and listing.get("IsTruncated") is False
        and listing.get("KeyCount") == 0
        and not listing.get("Contents")
        and not listing.get("CommonPrefixes")
        and not listing.get("NextContinuationToken"),
        "Receiver prefix not proven empty",
    )
    return {"failed_uid": meta["uid"], "clone": clone, "point": point, "prefix": prefix}
