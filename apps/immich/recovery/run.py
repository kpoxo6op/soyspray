"""Run the maintained Immich restore with shared locking and interruption cleanup."""

import hashlib
import json
import os
import re
import secrets
import socket
import ssl
from pathlib import Path

from scripts.restore_common import identity, require, run_restore, save_report

ROOT = Path(__file__).resolve().parents[3]
PRIVATE = Path.home() / ".config/soyspray/recovery"


MEDIA_GIB = 1
DATABASE_GIB = 2
HOME_REPOSITORY = "s3:https://192.168.20.10:9443/soyspray-home-pilot/immich"


def profile():
    name = os.environ.get("SOYSPRAY_IMMICH_RESTORE_PROFILE", "aws")
    require(name in {"aws", "home-pilot"}, "Select a supported Immich recovery profile.")
    return name


def home_inputs(vault, credentials):
    require(credentials["RESTIC_REPOSITORY"] == HOME_REPOSITORY, "Wrong home repository.")
    cert = vault.get("home_ca_pem", "")
    pin = vault.get("home_ca_sha256", "")
    require(
        isinstance(cert, str) and cert.strip().count("-----BEGIN CERTIFICATE-----") == 1,
        "Supply the pinned home CA certificate.",
    )
    der = ssl.PEM_cert_to_DER_cert(cert.strip())
    require(hashlib.sha256(der).hexdigest() == pin, "The home CA fingerprint differs.")
    snapshot = os.environ.get("SOYSPRAY_IMMICH_SNAPSHOT", "")
    require(re.fullmatch(r"[0-9a-f]{64}", snapshot), "Supply the exact home snapshot ID.")
    return {"recovery_home_ca": cert, "recovery_requested_snapshot": snapshot}


def has_replica_space(node, over, minimum):
    spec = node["spec"]
    status = node["status"]
    if not spec.get("allowScheduling") or spec.get("evictionRequested"):
        return False

    def ready(resource):
        return {"Ready", "Schedulable"} <= {
            c["type"] for c in resource.get("conditions", []) if c["status"] == "True"
        }

    needed = (MEDIA_GIB + DATABASE_GIB) * 1024**3
    for disk_id, disk in status.get("diskStatus", {}).items():
        config = spec["disks"][disk_id]
        if (
            not ready(status)
            or not ready(disk)
            or not config.get("allowScheduling")
            or config.get("evictionRequested")
        ):
            continue
        if config.get("diskType", "filesystem") != "filesystem":
            continue
        maximum = disk["storageMaximum"]
        schedulable = (maximum - config.get("storageReserved", 0)) * over // 100 - disk[
            "storageScheduled"
        ]
        free = disk["storageAvailable"] - maximum * minimum // 100
        if schedulable >= needed and free > needed:
            return True
    return False


def check_home_capacity(operation):
    other_pg = operation.kube(
        "get", "clusters.postgresql.cnpg.io", "-A", "-l", "soyspray.vip/cnpg-home-run"
    )
    require(
        not any(
            c["metadata"].get("annotations", {}).get("cnpg.io/hibernation") != "on"
            for c in other_pg["items"]
        ),
        "A CNPG home pilot is using scratch storage.",
    )
    other_pods = operation.kube(
        "get",
        "pods",
        "-A",
        "-l",
        "soyspray.vip/longhorn-home-run",
        "--field-selector",
        "status.phase!=Succeeded,status.phase!=Failed",
    )
    other_backups = operation.kube(
        "get",
        "backups.longhorn.io",
        "-n",
        "longhorn-system",
        "-l",
        "soyspray.vip/longhorn-home-run",
    )
    require(
        not other_pods["items"]
        and all(
            b.get("status", {}).get("state") in {"Completed", "Error"}
            for b in other_backups["items"]
        ),
        "A Longhorn home pilot is active.",
    )
    storage_class = operation.kube("get", "storageclass", "longhorn")
    params = storage_class["parameters"]
    require(
        params.get("numberOfReplicas") == "3"
        and storage_class.get("reclaimPolicy") == "Delete"
        and not any(
            params.get(k) for k in ["nodeSelector", "diskSelector", "recurringJobSelector"]
        ),
        "Review the scratch Longhorn class before the home restore.",
    )

    def setting(name):
        return int(
            operation.kube("get", "settings.longhorn.io", name, "-n", "longhorn-system")["value"]
        )

    over = setting("storage-over-provisioning-percentage")
    minimum = setting("storage-minimal-available-percentage")
    nodes = operation.kube("get", "nodes.longhorn.io", "-n", "longhorn-system")["items"]
    require(
        sum(has_replica_space(n, over, minimum) for n in nodes) >= 3,
        "Three eligible Longhorn nodes each need 3 GiB of additional schedulable space.",
    )


def restore(operation):
    resources = [
        ("deployment", "immich-server", "immich"),
        ("pvc", "immich-library", "immich"),
        ("service", "immich-db-active", "postgresql"),
        ("cluster.postgresql.cnpg.io", "immich-db-a", "postgresql"),
    ]

    def fingerprints():
        result = []
        for kind, name, namespace in resources:
            resource = operation.kube("get", kind, name, "-n", namespace)
            result.append(
                (
                    identity(resource),
                    hashlib.sha256(
                        json.dumps(resource.get("data"), sort_keys=True).encode()
                    ).hexdigest(),
                )
            )
        return result

    name = profile()
    if name == "home-pilot":
        operation.report.pop("git_revision", None)
    compare_production = name == "aws" and os.environ.get("SOYSPRAY_COMPARE_PRODUCTION") == "1"
    before = fingerprints() if compare_production else None
    vault = operation.vault()
    credentials = vault.get(
        "immich_home_restic_credentials" if name == "home-pilot" else "immich_restic_credentials",
        {},
    )
    expected_credential_keys = {
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_DEFAULT_REGION",
        "RESTIC_REPOSITORY",
        "RESTIC_PASSWORD",
    }
    require(
        isinstance(credentials, dict)
        and set(credentials) == expected_credential_keys
        and all(isinstance(value, str) and value for value in credentials.values()),
        "The encrypted Immich recovery input is incomplete.",
    )
    variables = {
        "recovery_check_id": operation.check_id,
        "recovery_profile": name,
        "recovery_report_directory": str(operation.output.resolve()),
        "recovery_db_password": secrets.token_hex(24),
        "recovery_restic_credentials": credentials,
        "recovery_server_image_digest": "ghcr.io/immich-app/immich-server:v2.3.1@sha256:f8d06a32b1b2a81053d78e40bf8e35236b9faefb5c3903ce9ca8712c9ed78445",
    }

    if name == "home-pilot":
        variables.update(home_inputs(vault, credentials))
        check_home_capacity(operation)
        variables.update(
            recovery_storage_size=f"{MEDIA_GIB}Gi",
            recovery_database_storage_size=f"{DATABASE_GIB}Gi",
        )
        variables["recovery_cluster_uid"] = operation.kube("get", "namespace", "kube-system")[
            "metadata"
        ]["uid"]

    def playbook(name, log):
        path = os.path.relpath(
            ROOT / "apps/immich/recovery" / name, ROOT / "playbooks/operations/recovery"
        )
        operation.ansible(path, variables, log)

    operation.report["cleanup"] = "pending"
    operation.report["scratch_namespace"] = "immich-recovery-" + operation.check_id
    save_report(operation.output, operation.report)
    operation.stage = "isolated restore"
    try:
        playbook("restore.yml", "restore.log")
        report = json.loads((operation.output / "report.json").read_text())
        require(report.get("status") == "passed", "The isolated restore did not pass.")
        operation.report.update(report)
        if name == "home-pilot":
            require(
                report["data"]["original_verified"] is True
                and int(report["data"]["original_bytes"]) > 0,
                "The restored original did not pass the streaming check.",
            )
    finally:
        try:
            playbook("cleanup.yml", "cleanup.log")
            operation.report["cleanup"] = "completed"
        except BaseException:
            operation.stage = "isolated resource cleanup"
            operation.report["cleanup"] = "failed - inspect cleanup.log"
            raise
        finally:
            if name == "home-pilot":
                private_report = json.loads((operation.output / "report.json").read_text())
                if private_report.get("profile") == name and isinstance(
                    private_report.get("data"), dict
                ):
                    operation.report["data"] = private_report["data"]
            if before is None:
                operation.report["production_comparison"] = "not requested"
            else:
                unchanged = fingerprints() == before
                operation.report["production_comparison"] = "unchanged" if unchanged else "changed"
                require(unchanged, "Production identities changed during the restore.")


def main():
    name = profile()
    if name == "home-pilot":
        require(
            socket.gethostname().split(".")[0] != "platt",
            "Run the home restore on an independent executor.",
        )
    return run_restore(
        "immich",
        ROOT,
        PRIVATE
        / ("immich-home-pilot.vault.yml" if name == "home-pilot" else "immich-backup.vault.yml"),
        PRIVATE / "vault-password",
        restore,
        explicit_target=True,
    )


if __name__ == "__main__":
    raise SystemExit(main())
