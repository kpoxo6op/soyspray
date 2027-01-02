"""Retire only the stopped production archives. This is not a retention job."""

import argparse
import hashlib
import json
import subprocess
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone

from playbooks.operations.recovery.s3_usage_week import BUCKETS

STORES = {alias: name for name, alias in BUCKETS.items()}
ACCOUNT = STORES["recovery"].removeprefix("soyspray-recovery-au2-")
REGION = "ap-southeast-2"
# Inspect the complete roots. Unknown children, including new repositories, stop the run.
ROOTS = {
    ("archive", "authentik/postgresql/"): ("authentik-postgresql/",),
    ("archive", "immich/db/"): ("immich-db/", "immich-db-a-post-ssd-20260506/"),
    ("archive", "immich/media/"): ("library/", "profile/", "upload/"),
    ("recovery", "immich/"): ("snapshots/", "index/", "data/"),
}


class Stop(Exception):
    pass


def require(condition, message):
    if not condition:
        raise Stop(message)


def read(namespace, kind, name=None, *filters):
    return json.loads(
        subprocess.check_output(
            [
                "kubectl",
                "--request-timeout=20s",
                "-n",
                namespace,
                "get",
                kind,
                *([name] if name else []),
                *filters,
                "-o",
                "json",
            ],
            stderr=subprocess.DEVNULL,
        )
    )


def stopped():
    for app in ("immich-offsite-backup", "immich-db-a-initdb", "authentik-postgresql"):
        obj = read("argocd", "applications.argoproj.io", app)
        require(
            "operation" not in obj
            and obj["status"]["health"]["status"] == "Healthy"
            and obj["status"]["sync"]["status"] == "Synced",
            "Wait for the production applications to finish reconciling",
        )
    paired = read("immich", "cronjob", "immich-paired-backup")
    require(
        paired["spec"]["suspend"] and not paired["status"].get("active"), "Paired job is active"
    )
    for pod in read("immich", "pods")["items"]:
        if any(c["name"] == "restic-backup" for c in pod["spec"]["containers"]):
            require(pod["status"]["phase"] in ("Succeeded", "Failed"), "Paired pod is active")
    for job in read("immich", "jobs")["items"]:
        if any(
            c["name"] == "restic-backup" for c in job["spec"]["template"]["spec"]["containers"]
        ) and not any(
            c["type"] in ("Complete", "Failed") and c["status"] == "True"
            for c in job.get("status", {}).get("conditions", [])
        ):
            raise Stop("An unfinished Immich job references the repository")
    for ns, name, daily, store, root in (
        (
            "authentik",
            "authentik-postgresql",
            "authentik-postgresql-daily",
            "authentik-offsite",
            "authentik/postgresql/",
        ),
        ("postgresql", "immich-db-a", "immich-db-daily-a", "immich-offsite", "immich/db/"),
    ):
        schedule = read(ns, "scheduledbackups.postgresql.cnpg.io", daily)["spec"]
        require(schedule.get("suspend") and schedule["cluster"]["name"] == name, "Active schedule")
        db = read(ns, "clusters.postgresql.cnpg.io", name)
        spec = db["spec"]
        (plugin,) = spec["plugins"]
        require(
            db["status"]["phase"] == "Cluster in healthy state"
            and db["status"]["readyInstances"] == 3
            and plugin["name"] == "barman-cloud.cloudnative-pg.io"
            and plugin["enabled"] is False
            and plugin["isWALArchiver"] is False
            and plugin["parameters"]["barmanObjectName"] == store
            and "barmanObjectStore" not in spec.get("backup", {}),
            "Unexpected production database or archive writer",
        )
        target = read(ns, "objectstores.barmancloud.cnpg.io", store)
        require(
            target["spec"]["configuration"]["destinationPath"]
            == f"s3://{STORES['archive']}/{root}",
            "Archive destination changed",
        )
        pods = read(ns, "pods", None, "-l", "cnpg.io/cluster=" + name)["items"]
        require(
            len(pods) == 3
            and all(
                "deletionTimestamp" not in pod["metadata"]
                and not any(
                    "barman" in c["name"]
                    for k in ("containers", "initContainers")
                    for c in pod["spec"].get(k, [])
                )
                for pod in pods
            ),
            "Wait for old archive pods to finish",
        )
        for backup in read(ns, "backups.postgresql.cnpg.io")["items"]:
            if backup["spec"]["cluster"]["name"] == name:
                require(backup["status"]["phase"] in ("completed", "failed"), "Backup still active")


def bucket(store):
    return {"Bucket": STORES[store], "ExpectedBucketOwner": ACCOUNT}


def inventory(s3, now):
    rows = []
    kept = []
    for (store, root), children in ROOTS.items():
        target = bucket(store)
        archived = store == "archive"
        versioning = s3.get_bucket_versioning(**target)
        require(versioning.get("Status") == ("Enabled" if archived else None), "Versioning changed")
        require(s3.get_bucket_location(**target)["LocationConstraint"] == REGION, "Region changed")
        uploads = s3.list_multipart_uploads(**target, Prefix=root)
        require(not uploads.get("Uploads") and not uploads.get("IsTruncated"), "Multipart upload")
        api = "list_object_versions" if archived else "list_objects_v2"
        for page in s3.get_paginator(api).paginate(**target, Prefix=root):
            for group in ("Versions", "DeleteMarkers") if archived else ("Contents",):
                for obj in page.get(group, []):
                    key = obj["Key"]
                    require(key.startswith(root), "Out-of-scope object")
                    suffix = key[len(root) :]
                    if not archived and (suffix == "config" or suffix.startswith("keys/")):
                        kept.append((key, obj["ETag"]))
                        continue
                    marker = group == "DeleteMarkers"
                    old_probe = marker and key in (
                        "immich/db/test-db.txt",
                        "immich/media/test-media.txt",
                    )
                    require(suffix.startswith(children) or old_probe, "Unknown archive child")
                    require(
                        now - obj["LastModified"] >= timedelta(minutes=30), "Recent S3 activity"
                    )
                    version = obj.get("VersionId", "")
                    require(bool(version) == archived and version != "null", "Unexpected version")
                    tag = "" if marker else obj["ETag"].strip('"')
                    require(marker or (tag and tag != "*"), "Missing ETag")
                    # Remove older versions before current versions, and delete markers last.
                    order = (
                        (2 if marker else int(obj["IsLatest"]))
                        if archived
                        else children.index(suffix.split("/", 1)[0] + "/")
                    )
                    rows.append((store, order, key, version, tag, obj.get("Size", 0)))
                    require(len(rows) <= 180_000, "Inventory grew outside reviewed bounds")
    require(
        any(k == "immich/config" for k, _ in kept)
        and any(k.startswith("immich/keys/") for k, _ in kept),
        "Missing repository metadata",
    )
    return sorted(rows), sorted(kept)


def fingerprint(plan):
    return hashlib.sha256(json.dumps(plan, separators=(",", ":")).encode()).hexdigest()


def retire(s3, plan, approved):
    rows, kept = plan
    require(fingerprint(plan) == approved, "Inventory changed. Inspect a fresh plan.")
    stopped()
    for store in ("archive", "recovery"):
        for stage in range(3):
            objects = []
            for alias, rank, key, version, tag, _ in rows:
                if (alias, rank) != (store, stage):
                    continue
                if store == "archive":
                    objects.append({"Key": key, "VersionId": version})
                else:
                    objects.append({"Key": key, "ETag": tag})
            for offset in range(0, len(objects), 1000):
                batch = objects[offset : offset + 1000]
                reply = s3.delete_objects(
                    **bucket(store), Delete={"Objects": batch, "Quiet": False}
                )
                require(not reply.get("Errors"), "Partial S3 failure. Reinventory before retrying.")
                require(
                    Counter((x["Key"], x.get("VersionId")) for x in reply.get("Deleted", []))
                    == Counter((x["Key"], x.get("VersionId")) for x in batch),
                    "Incomplete S3 acknowledgement. Reinventory before retrying.",
                )
    after, metadata = inventory(s3, datetime.now(timezone.utc))
    require(not after and metadata == kept, "Post-retirement verification failed")
    stopped()


def main():
    import boto3
    from botocore.config import Config

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--apply-reviewed-sha256")
    args = cli.parse_args()
    config = Config(
        ignore_configured_endpoint_urls=True, retries={"total_max_attempts": 4, "mode": "standard"}
    )
    session = boto3.Session(profile_name="soyspray-operator-sdk", region_name=REGION)
    require(
        session.client("sts", config=config).get_caller_identity()["Account"] == ACCOUNT,
        "Unexpected AWS account",
    )
    s3 = session.client("s3", config=config)
    require(
        "ETag" in s3.meta.service_model.shape_for("ObjectIdentifier").members,
        "The SDK must support conditional multi-object deletes",
    )
    stopped()
    plan = inventory(s3, datetime.now(timezone.utc))
    rows, kept = plan
    summary = {
        "sha256": fingerprint(plan),
        "protected_metadata": len(kept),
        "objects_and_markers": len(rows),
        "bytes": sum(row[-1] for row in rows),
        "delete_markers": sum(row[0] == "archive" and row[1] == 2 for row in rows),
        "by_root": {
            root: sum(1 for row in rows if row[0] == store and row[2].startswith(root))
            for store, root in ROOTS
        },
        "applied": False,
    }
    if args.apply_reviewed_sha256:
        # Never repeat a write after an ambiguous network failure.
        once = Config(ignore_configured_endpoint_urls=True, retries={"total_max_attempts": 1})
        retire(session.client("s3", config=once), plan, args.apply_reviewed_sha256)
        summary["applied"] = True
    print(json.dumps(summary))


if __name__ == "__main__":
    try:
        main()
    except Stop as exc:
        sys.exit(str(exc))
    except Exception as exc:
        # SDK errors can include keys. Print only the failure class and service code.
        code = getattr(exc, "response", {}).get("Error", {}).get("Code", "")
        sys.exit(f"Stopped ({type(exc).__name__} {code}). Reinspect before proceeding.")
