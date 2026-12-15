"""Fail-closed classification for the recorded invalid-label backup failure.

This admission check performs no mutation. A caller must independently list the
entire exact receiver prefix with the dedicated reader and recheck all live
identities under the maintenance lock before any subsequent action.
"""

import hashlib
import json
import re
import sys
import time
from urllib.parse import urlencode

from pilot import matches, require


def list_receiver(clone):
    """List the exact clone prefix using only the installed receiver reader."""
    import boto3
    from botocore.config import Config

    sys.path.insert(0, "/opt/soyspray-native-home")
    import native

    shared = native.load_common()
    native.configure(shared, "longhorn")
    identity = native.identity(shared, shared.seed(), "reader")
    client = boto3.client(
        "s3",
        endpoint_url="https://192.168.20.10:9444",
        region_name="us-east-1",
        aws_access_key_id=identity["AWS_ACCESS_KEY_ID"],
        aws_secret_access_key=identity["AWS_SECRET_ACCESS_KEY"],
        verify="/etc/soyspray-seagate/tls/ca.pem",
        config=Config(s3={"addressing_style": "path"}, retries={"max_attempts": 1}),
    )
    return client.list_objects_v2(
        Bucket="longhorn-home", Prefix=receiver_prefix(clone), MaxKeys=1000
    )


def receiver_prefix(clone):
    require(
        re.fullmatch(r"pvc-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", clone),
        "Invalid clone",
    )
    h = hashlib.sha512(clone.encode()).hexdigest()[:64]
    return f"longhorn/backupstore/volumes/{h[:2]}/{h[2:4]}/{clone}/"


def retry_store_labels(rec, tree, attempt):
    """Make the failed empty publisher label valid without changing its digest."""
    require(tree.get("csi-publisher") == "", "Original publisher is not the known failure")
    values = {**rec, **tree, "csi-publisher": "unknown", "attempt": attempt}
    require(
        all(re.fullmatch(r"[0-9a-f]{64}", values.get(k, "")) for k in ("sha256", "csi-sha256")),
        "Missing original filesystem digests",
    )
    return {"soyspray-" + key: value for key, value in values.items()}


def retained_scratch_class(classes, pvc, pv, labels, expected_uid):
    """Admit only the pinned failed clone's class, never another active proof.

    This check alone does not authorize a retry or release the retained clone.
    """
    require(len(classes) == 1, "Unexpected durable scratch classes")
    sc = classes[0]
    meta = sc.get("metadata", {})
    claim = pvc.get("metadata", {})
    name = meta.get("name")
    require(
        meta.get("uid") == expected_uid
        and expected_uid
        and not meta.get("deletionTimestamp")
        and matches(labels, meta.get("labels", {}))
        and matches(labels, claim.get("labels", {}))
        and not claim.get("deletionTimestamp")
        and pvc.get("spec", {}).get("storageClassName") == name
        and pvc.get("spec", {}).get("volumeName") == pv.get("metadata", {}).get("name")
        and pv.get("spec", {}).get("storageClassName") == name
        and pv.get("spec", {}).get("claimRef", {}).get("uid") == claim.get("uid")
        and claim.get("uid")
        and sc.get("provisioner") == "driver.longhorn.io",
        "Retained scratch class or binding changed",
    )
    return name


def retained_restore_class(op, classes, archive):
    """Admit a second scratch class only when its complete binding is pinned.

    An interrupted creation without a receipt remains unresolved and fails
    closed. This check never creates or removes either scratch volume.
    """
    receipt = op.ticket("mqtt-retry-restore-binding")
    require(
        receipt and archive and receipt.get("backup-uid") == archive.get("uid"),
        "Restore binding is not pinned to the retry archive",
    )
    name = op.ns + "-retry-restore"
    require(len(classes) == 1, "Unexpected additional scratch classes")
    sc = classes[0]
    meta = sc.get("metadata", {})
    pvc = op.api.get("PersistentVolumeClaim", name, op.ns)
    require(
        meta.get("name") == name
        and meta.get("uid") == receipt.get("class-uid")
        and meta.get("uid")
        and not meta.get("deletionTimestamp")
        and matches(op.labels, meta.get("labels", {}))
        and sc.get("provisioner") == "driver.longhorn.io"
        and sc.get("parameters", {}).get("fromBackup") == archive.get("url")
        and pvc
        and pvc.get("metadata", {}).get("uid") == receipt.get("claim-uid")
        and not pvc.get("metadata", {}).get("deletionTimestamp")
        and matches(op.labels, pvc.get("metadata", {}).get("labels", {}))
        and op.volume(pvc, name, archive["url"]) == receipt.get("handle"),
        "Restore scratch identity or archive binding changed",
    )
    return receipt["handle"]


def checked_scratch_classes(op, classes, submitted):
    """Permit the second class only after its archive and binding are pinned."""
    clone_name = op.ns + "-clone"
    clone = [sc for sc in classes if sc.get("metadata", {}).get("name") == clone_name]
    extra = [sc for sc in classes if sc.get("metadata", {}).get("name") != clone_name]
    require(len(clone) == 1, "Retained clone class missing or duplicated")
    if extra:
        require(submitted, "Restore class exists before retry submission")
        archive = op.ticket("mqtt-retry-archive")
        retained_restore_class(op, extra, archive)
    else:
        require(not op.ticket("mqtt-retry-restore-binding"), "Pinned restore class missing")
    return clone


def failed_attempt(backup, intent, backup_ticket, expected_labels):
    """Identify the original failed attempt independently of receiver contents."""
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
    return {"failed_uid": meta["uid"], "clone": clone, "point": point, "prefix": prefix}


def admit(backup, intent, backup_ticket, expected_labels, listing):
    """Check the original immutable attempt and a complete exact-prefix listing."""
    result = failed_attempt(backup, intent, backup_ticket, expected_labels)
    require(
        listing.get("Prefix") == result["prefix"]
        and listing.get("IsTruncated") is False
        and listing.get("KeyCount") == 0
        and not listing.get("Contents")
        and not listing.get("CommonPrefixes")
        and not listing.get("NextContinuationToken"),
        "Receiver prefix not proven empty",
    )
    return result


def check_locked(op, selected, *, submitted=False):
    """Recheck the failed attempt and its source; caller holds the native lock.

    This is an admission check only. It intentionally neither removes the
    original scratch nor creates a replacement backup.
    """
    from operation import LH, TAG, TARGET, path, stable_identity

    ns = op.api.get("Namespace", op.ns)
    require(ns, "Original proof namespace absent")
    op.pin(ns)
    rec = op.ticket("source-point")
    require(rec == selected, "Active source record changed")
    op.lineage(rec, True)
    tree = op.ticket("source-tree")
    intent = op.ticket("backup-intent")
    ticket = op.ticket("backup-object")
    topology = op.ticket("clone-engine")
    require(tree and intent and ticket and topology, "Original evidence incomplete")
    clone = tree["clone"]
    require(clone == intent["clone"] == topology["clone"], "Clone identity changed")
    snapshot = op.api.get("Snapshot", op.point, LH)
    require(
        snapshot
        and intent.get("snapshot-uid")
        and snapshot.get("metadata", {}).get("uid") == intent.get("snapshot-uid")
        and not snapshot.get("metadata", {}).get("deletionTimestamp")
        and snapshot.get("spec", {}).get("volume") == clone
        and snapshot.get("status", {}).get("readyToUse") is True,
        "Original scratch snapshot changed or is not ready",
    )
    origin = "snap://" + rec["source"] + "/" + rec["point"]
    pvc = op.api.get("PersistentVolumeClaim", op.ns + "-clone", op.ns)
    require(pvc and op.volume(pvc, op.ns + "-clone", "") == clone, "Clone binding changed")
    classes = op.api.request("GET", path("StorageClass") + "?" + urlencode({"labelSelector": TAG}))[
        "items"
    ]
    classes = checked_scratch_classes(op, classes, submitted)
    class_uid = classes[0].get("metadata", {}).get("uid")
    pv = op.api.get("PersistentVolume", clone)
    require(pv, "Retained scratch PV absent")
    retained_scratch_class(classes, pvc, pv, op.labels, class_uid)
    volume = op.api.get("Volume", clone, LH)
    require(
        volume
        and matches({"spec": {"dataSource": origin, "cloneMode": "full-copy"}}, volume)
        and matches(
            {
                "state": "completed",
                "sourceVolume": rec["source"],
                "snapshot": rec["point"],
            },
            volume.get("status", {}).get("cloneStatus", {}),
        ),
        "Clone origin changed",
    )
    identity = stable_identity(op.api, clone)
    fingerprint = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    require(
        fingerprint == topology["topology"] == intent["topology"],
        "Clone topology changed",
    )
    backup = op.api.get("Backup", op.point, LH)
    require(backup, "Failed backup absent")
    labels = {**op.labels, "backup-target": TARGET, "backup-volume": clone}
    if submitted:
        reservation = op.ticket("mqtt-retry-intent")
        marker = op.ticket("mqtt-retry-submission")
        pinned = op.ticket("mqtt-retry-object")
        require(reservation and marker, "Retry evidence incomplete")
        require(
            marker == {"point": reservation["point"], "attempt": reservation["attempt"]},
            "Retry submission marker changed",
        )
        store_labels = retry_store_labels(rec, tree, reservation["attempt"])
        retry = op.api.get("Backup", reservation["point"], LH)
        require(retry, "Retry submission outcome unresolved; preserve evidence")
        candidate = pinned or {
            "uid": retry.get("metadata", {}).get("uid"),
            "attempt": reservation["attempt"],
        }
        submitted_retry(retry, reservation, candidate, labels, store_labels)
        result = failed_attempt(backup, intent, ticket, labels)
        require(
            all(reservation.get(k) == v for k, v in result.items() if k != "point")
            and reservation.get("original-point") == result["point"]
            and reservation.get("scratch-class-uid") == class_uid,
            "Retry reservation no longer matches the original attempt",
        )
    else:
        result = admit(backup, intent, ticket, labels, list_receiver(clone))
    op.lineage(rec, True)
    require(
        stable_identity(op.api, clone) == identity,
        "Clone topology changed during receiver check",
    )
    again = op.api.request("GET", path("StorageClass") + "?" + urlencode({"labelSelector": TAG}))[
        "items"
    ]
    again = checked_scratch_classes(op, again, submitted)
    retained_scratch_class(
        again,
        op.api.get("PersistentVolumeClaim", op.ns + "-clone", op.ns),
        op.api.get("PersistentVolume", clone),
        op.labels,
        class_uid,
    )
    result["scratch-class-uid"] = class_uid
    return result


def reserve_retry(op, selected):
    """Pin a new attempt before submission; never replace the failed attempt.

    Call while holding the durable lock. This reservation does not submit a
    Backup and cannot itself establish a successful recovery.
    """
    import uuid

    current = check_locked(op, selected)
    existing = op.ticket("mqtt-retry-intent")
    if existing:
        require(
            all(existing.get(k) == v for k, v in current.items() if k != "point")
            and existing.get("original-point") == current["point"]
            and re.fullmatch(r"[0-9a-f]{32}", existing.get("attempt", ""))
            and existing.get("point") == op.point + "-retry",
            "Retry reservation differs from the original failure or scratch",
        )
        return existing
    record = {
        **current,
        "original-point": current["point"],
        "point": op.point + "-retry",
        "attempt": uuid.uuid4().hex,
    }
    saved = op.ticket("mqtt-retry-intent", record)
    require(saved == record, "Retry reservation was replaced")
    return saved


def submitted_retry(backup, reservation, ticket, labels, store_labels):
    """Identify a previously submitted retry without assuming an empty receiver.

    An absent or replaced object remains ambiguous and must never cause another
    submission. The caller must separately check source and scratch identities.
    """
    require(reservation and ticket and backup, "Retry submission outcome unresolved")
    meta = backup.get("metadata", {})
    spec = backup.get("spec", {})
    require(
        ticket.get("uid")
        and ticket.get("attempt") == reservation.get("attempt")
        and meta.get("uid") == ticket["uid"]
        and meta.get("name") == reservation.get("point")
        and not meta.get("deletionTimestamp")
        and matches(labels, meta.get("labels", {}))
        and spec.get("snapshotName") == reservation.get("original-point")
        and spec.get("backupMode") == "incremental"
        and matches(store_labels, spec.get("labels", {}))
        and store_labels.get("soyspray-attempt") == reservation.get("attempt")
        and store_labels.get("soyspray-clone") == reservation.get("clone")
        and store_labels.get("soyspray-csi-publisher")
        and re.fullmatch(r"[0-9a-f]{64}", store_labels.get("soyspray-csi-sha256", "")),
        "Submitted retry identity or strict digest changed",
    )
    return backup


def submit_once(op, reservation, labels, store_labels):
    """Submit once, or pin an exactly matching object after an interrupted create.

    The caller must hold the native lock and recheck source, clone and topology.
    Once the immutable submission marker exists, absence is ambiguous: never
    repeat the create automatically, even if the API returned no response.
    """
    from operation import LH

    name = reservation["point"]
    attempt = reservation["attempt"]
    marker = {"point": name, "attempt": attempt}
    previous = op.ticket("mqtt-retry-submission")
    if previous:
        require(previous == marker, "Retry submission marker changed")
        backup = op.api.get("Backup", name, LH)
        require(backup, "Retry submission outcome unresolved; preserve evidence")
    else:
        require(not op.api.get("Backup", name, LH), "Unexpected retry Backup exists")
        require(op.ticket("mqtt-retry-submission", marker) == marker, "Marker changed")
        backup = op.api.ensure(
            "Backup",
            name,
            LH,
            labels,
            spec={
                "snapshotName": reservation["original-point"],
                "backupMode": "incremental",
                "labels": store_labels,
            },
        )
    uid = backup.get("metadata", {}).get("uid")
    candidate = {"uid": uid, "attempt": attempt}
    submitted_retry(backup, reservation, candidate, labels, store_labels)
    pinned = op.ticket("mqtt-retry-object", candidate)
    require(pinned == candidate, "Retry Backup UID changed")
    return submitted_retry(backup, reservation, pinned, labels, store_labels)


def release_clone_reader(op, selected, *, submitted=False):
    """Release only the owned reader while preserving the clone and its evidence."""
    from operation import MIB, legacy_reader, reader_spec

    check_locked(op, selected, submitted=submitted)
    name = op.ns + "-clone-hash"
    old = op.api.get("Pod", name, op.ns)
    if old:
        spec = reader_spec(op.ns + "-clone", op.c["mib"] * MIB)
        require(
            matches(op.labels, old.get("metadata", {}).get("labels", {}))
            and (
                matches(spec, old.get("spec", {}))
                or legacy_reader(old, op.ns + "-clone", op.c["mib"] * MIB)
            ),
            "Foreign clone hash reader",
        )
        op.api.remove("Pod", name, op.ns, op.labels, checked=old)
        deadline = time.monotonic() + 120
        while op.api.get("Pod", name, op.ns):
            require(time.monotonic() < deadline, "Clone hash reader still releasing")
            time.sleep(1)
        check_locked(op, selected, submitted=submitted)


def prepare_retry(op, selected):
    """Recheck receiver capacity and fresh retained digest before reservation."""
    from operation import space_for_receiver

    release_clone_reader(op, selected)
    tree = op.ticket("source-tree")
    observed = op.digest("clone", tree["clone"])
    require(
        all(observed.get(k) == tree.get(k) for k in ("sha256", "bytes", "files", "entries"))
        and re.fullmatch(r"[0-9a-f]{64}", tree.get("sha256", "")),
        "Retained clone strict filesystem evidence changed",
    )
    space_for_receiver(op.api, op.c)
    return reserve_retry(op, selected)


def reconcile_submission(op, selected):
    """Reconcile one submission under the durable lock; never release scratch.

    This only identifies or creates the native Backup. Completion, strict
    restore comparison and application verification are separate prerequisites.
    """
    from operation import TARGET

    marker = op.ticket("mqtt-retry-submission")
    if marker:
        check_locked(op, selected, submitted=True)
        reservation = op.ticket("mqtt-retry-intent")
    else:
        reservation = prepare_retry(op, selected)
        # Reservation does not authorize a create if live evidence has changed.
        check_locked(op, selected)
    tree = op.ticket("source-tree")
    rec = op.ticket("source-point")
    labels = {**op.labels, "backup-target": TARGET, "backup-volume": tree["clone"]}
    store_labels = retry_store_labels(rec, tree, reservation["attempt"])
    result = submit_once(op, reservation, labels, store_labels)
    check_locked(op, selected, submitted=True)
    return result


def await_retry_archive(op, selected):
    """Pin a completed retry only while its original lineage remains intact.

    This does not release the retained clone or assert that a restore succeeded.
    """
    from operation import LH, TARGET
    from pilot import complete, wait

    check_locked(op, selected, submitted=True)
    reservation = op.ticket("mqtt-retry-intent")
    pinned = op.ticket("mqtt-retry-object")
    tree = op.ticket("source-tree")
    labels = {**op.labels, "backup-target": TARGET, "backup-volume": tree["clone"]}
    store_labels = retry_store_labels(selected, tree, reservation["attempt"])

    def ready(obj):
        submitted_retry(obj, reservation, pinned, labels, store_labels)
        return complete(obj, reservation["point"], tree["clone"])

    backup = wait(op.api, "Backup", reservation["point"], LH, ready, seconds=1800)
    require(
        matches(store_labels, backup.get("status", {}).get("labels", {})),
        "Completed retry origin or strict digest differs",
    )
    check_locked(op, selected, submitted=True)
    record = {
        "uid": pinned["uid"],
        "url": backup["status"]["url"],
        "attempt": reservation["attempt"],
    }
    require(op.ticket("mqtt-retry-archive", record) == record, "Retry archive receipt changed")
    return record


def record_retry_restore(op, handle, observed, archive):
    """Record only an exact filesystem restore from the pinned retry archive.

    The caller must independently establish the restored volume's archive binding
    and hold the durable lock. Broker verification remains a separate step.
    """
    from operation import HANDLES

    tree = op.ticket("source-tree")
    pinned = op.ticket("mqtt-retry-archive")
    require(archive == pinned and pinned and pinned.get("uid"), "Retry archive changed")
    require(
        re.fullmatch(r"pvc-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", handle or "")
        and handle not in HANDLES
        and handle != tree["clone"],
        "Restore is not a distinct scratch volume",
    )
    require(
        all(
            observed.get(k) == tree.get(k)
            for k in ("sha256", "csi-sha256", "entries", "files", "bytes")
        )
        and re.fullmatch(r"[0-9a-f]{64}", observed.get("sha256", ""))
        and re.fullmatch(r"[0-9a-f]{64}", observed.get("csi-sha256", "")),
        "Retry restore strict filesystem evidence differs",
    )
    receipt = {**observed, "handle": handle, "backup-uid": pinned["uid"]}
    require(op.ticket("mqtt-retry-restored", receipt) == receipt, "Retry restore receipt changed")
    return receipt


def create_retry_restore(op, selected):
    """Create one archive-bound scratch restore, failing closed on interruption.

    An interrupted creation is deliberately not adopted without a binding receipt.
    The retained clone and any partial resources remain available for inspection.
    """
    from operation import HANDLES, LH, MIB, TARGET, space

    check_locked(op, selected, submitted=True)
    archive = op.ticket("mqtt-retry-archive")
    require(archive and archive.get("uid") and archive.get("url"), "Retry archive missing")
    existing = op.ticket("mqtt-retry-restore-binding")
    if existing:
        check_locked(op, selected, submitted=True)
        return existing["handle"]
    name = op.ns + "-retry-restore"
    require(
        not op.ticket("mqtt-retry-restore-creation"),
        "Interrupted restore creation requires inspection",
    )
    require(
        not op.api.get("StorageClass", name)
        and not op.api.get("PersistentVolumeClaim", name, op.ns),
        "Unexpected unpinned restore resources",
    )
    space(op.api, op.c, write=False)
    marker = {"backup-uid": archive["uid"], "url": archive["url"]}
    require(op.ticket("mqtt-retry-restore-creation", marker) == marker, "Restore marker changed")
    n = op.c["mib"]
    size = f"{n // 1024}Gi" if n % 1024 == 0 else f"{n}Mi"
    handle = op.storage("retry-restore", archive["url"], size=size)
    sc = op.api.get("StorageClass", name)
    pvc = op.api.get("PersistentVolumeClaim", name, op.ns)
    volume = op.api.get("Volume", handle, LH)
    require(
        sc
        and pvc
        and volume
        and handle not in HANDLES
        and handle != op.ticket("source-tree")["clone"]
        and matches(
            {"spec": {"numberOfReplicas": 1, "size": str(n * MIB), "backupTargetName": TARGET}},
            volume,
        ),
        "Unexpected restored scratch volume",
    )
    binding = {
        "backup-uid": archive["uid"],
        "class-uid": sc["metadata"]["uid"],
        "claim-uid": pvc["metadata"]["uid"],
        "handle": handle,
    }

    # Verify the full binding before writing immutable evidence.
    class Proxy:
        def __init__(self, wrapped):
            self.wrapped = wrapped

        def __getattr__(self, key):
            return getattr(self.wrapped, key)

        def ticket(self, key):
            return binding if key == "mqtt-retry-restore-binding" else op.ticket(key)

    retained_restore_class(Proxy(op), [sc], archive)
    require(op.ticket("mqtt-retry-restore-binding", binding) == binding, "Restore binding changed")
    check_locked(op, selected, submitted=True)
    return handle


def verify_retry_filesystem(op, selected):
    """Verify the pinned archive on a distinct scratch volume under the lock."""
    from operation import LH
    from pilot import wait

    check_locked(op, selected, submitted=True)
    archive = op.ticket("mqtt-retry-archive")
    binding = op.ticket("mqtt-retry-restore-binding")
    require(archive and binding, "Pinned retry restore missing")
    handle = binding["handle"]
    wait(
        op.api,
        "Volume",
        handle,
        LH,
        lambda v: (
            v.get("status", {}).get("restoreInitiated")
            and v["status"].get("restoreRequired") is False
        ),
    )
    # digest permits only one hash reader in the namespace; keep the clone and
    # remove its reader only after rechecking its identity and pinned lineage.
    release_clone_reader(op, selected, submitted=True)
    check_locked(op, selected, submitted=True)
    observed = op.digest("retry-restore", handle)
    check_locked(op, selected, submitted=True)
    return record_retry_restore(op, handle, observed, archive)


def reconcile_empty(op):
    """Run the pinned recovery stages while the caller holds the durable lock."""
    selected = op.ticket("source-point")
    require(selected, "Original source record absent")
    reconcile_submission(op, selected)
    await_retry_archive(op, selected)
    create_retry_restore(op, selected)
    verify_retry_filesystem(op, selected)
    return verify_retry_broker(op, selected)


def verify_retry_broker(op, selected):
    """Prove the pinned restore with the native broker while retaining scratch."""
    from mosquitto import broker_check

    check_locked(op, selected, submitted=True)
    archive = op.ticket("mqtt-retry-archive")
    binding = op.ticket("mqtt-retry-restore-binding")
    restored = op.ticket("mqtt-retry-restored")
    tree = op.ticket("source-tree")
    require(
        archive
        and binding
        and restored
        and tree
        and restored.get("backup-uid") == archive.get("uid")
        and restored.get("handle") == binding.get("handle")
        and binding.get("backup-uid") == archive.get("uid"),
        "Require the pinned filesystem proof before broker verification",
    )
    record_retry_restore(op, binding["handle"], restored, archive)
    broker_check(op, binding["handle"], archive, selected, tree, role="retry-restore")
    check_locked(op, selected, submitted=True)
    proof = op.ticket("broker-verified")
    require(
        proof
        and proof.get("backup-uid") == archive["uid"]
        and proof.get("restore") == binding["handle"]
        and proof.get("tree") == tree["sha256"]
        and proof.get("source-uid") == selected.get("source-uid")
        and proof.get("captured") == selected.get("captured"),
        "Native broker proof does not match the retry lineage",
    )
    return proof
