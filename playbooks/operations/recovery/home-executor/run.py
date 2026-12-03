"""Invoke the ordinary Immich restore entirely on the independent control-plane node."""

import hashlib
import json
import os
import re
import secrets
import socket
import ssl
import stat
import subprocess
import sys
from pathlib import Path

from ansible.parsing.vault import VaultLib, VaultSecret

BASE = Path("/var/lib/soyspray-home-executor")
IDENTITY = Path("/etc/soyspray-seagate-escrow/immich-home-reader.json")
REPOSITORY = "s3:https://192.168.20.10:9443/soyspray-home-pilot/immich"


def exclusive_file(path, value):
    with path.open("xb") as stream:
        stream.write(value)


def local_private_file(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o077:
        raise ValueError("Unexpected private input type, owner or permissions.")
    return path.read_bytes()


def main(revision, snapshot):
    if socket.gethostname().split(".")[0] != "node-1" or os.geteuid() != 0:
        raise ValueError("Use the dedicated node-1 executor.")
    if not re.fullmatch("[a-f0-9]{40}", revision) or (
        snapshot != "latest" and not re.fullmatch("[a-f0-9]{64}", snapshot)
    ):
        raise ValueError("Expected a delivered Git revision and the full candidate snapshot ID.")
    os.umask(0o077)
    checkout = BASE / "releases" / revision
    home = BASE / "home"
    private = home / ".config/soyspray/recovery"
    private.mkdir(mode=0o700, parents=True, exist_ok=True)
    identity = json.loads(local_private_file(IDENTITY))
    certificate = identity["ca_cert"]
    vault_data = {
        "home_ca_pem": certificate,
        "home_ca_sha256": hashlib.sha256(ssl.PEM_cert_to_DER_cert(certificate)).hexdigest(),
        "immich_home_restic_credentials": {
            "AWS_ACCESS_KEY_ID": identity["access_key"],
            "AWS_SECRET_ACCESS_KEY": identity["secret_key"],
            "AWS_DEFAULT_REGION": "us-east-1",
            "RESTIC_PASSWORD": identity["restic_password"],
            "RESTIC_REPOSITORY": REPOSITORY,
        },
    }
    password = private / "vault-password"
    if not password.exists():
        exclusive_file(password, secrets.token_hex(32).encode() + b"\n")
    vault = VaultLib([("default", VaultSecret(local_private_file(password).strip()))])
    input_path = private / "immich-home-pilot.vault.yml"
    if input_path.exists():
        if json.loads(vault.decrypt(local_private_file(input_path))) != vault_data:
            raise ValueError(
                "Stored reader identity differs; resolve the trust change before restore."
            )
    else:
        exclusive_file(input_path, vault.encrypt(json.dumps(vault_data).encode()))
    inventory = BASE / "executor-inventory.ini"
    contents = (
        f"[kube_control_plane]\nnode-1 ansible_connection=local "
        f"ansible_python_interpreter={BASE}/runtime/bin/python\n"
    ).encode()
    if inventory.exists():
        if local_private_file(inventory) != contents:
            raise ValueError("The dedicated executor inventory differs.")
    else:
        exclusive_file(inventory, contents)
    if snapshot == "latest":
        ca_file = Path("/etc/soyspray-seagate-escrow/ca.pem")
        if local_private_file(ca_file).decode() != certificate:
            raise ValueError("Reader certificate differs from the escrowed CA.")
        reader_environment = {
            **os.environ,
            **vault_data["immich_home_restic_credentials"],
            "RESTIC_CACERT": str(ca_file),
            "AWS_EC2_METADATA_DISABLED": "true",
        }
        result = subprocess.run(
            [
                str(BASE / "bin/restic"),
                "--no-lock",
                "--no-cache",
                "snapshots",
                "--json",
                "--latest",
                "1",
                "--host",
                "immich",
                "--tag",
                "restore-candidate",
            ],
            env=reader_environment,
            capture_output=True,
            check=False,
            timeout=90,
        )
        if result.returncode:
            raise ValueError("Unable to read the home snapshot catalog with the isolated reader.")
        candidates = json.loads(result.stdout)
        if (
            len(candidates) != 1
            or candidates[0].get("hostname") != "immich"
            or "restore-candidate" not in candidates[0].get("tags", [])
            or not re.fullmatch("[a-f0-9]{64}", candidates[0].get("id", ""))
        ):
            raise ValueError("Expected one completed paired home candidate.")
        snapshot = candidates[0]["id"]
    os.chdir(checkout)
    os.environ.update(
        HOME=str(home),
        PATH=f"{BASE}/bin:{BASE}/runtime/bin:" + os.environ["PATH"],
        ANSIBLE_COLLECTIONS_PATH=str(BASE / "collections"),
        SOYSPRAY_RECOVERY_INVENTORY=str(inventory),
        SOYSPRAY_RECOVERY_KUBECONFIG="/etc/kubernetes/admin.conf",
        SOYSPRAY_IMMICH_RESTORE_PROFILE="home-pilot",
        SOYSPRAY_IMMICH_SNAPSHOT=snapshot,
    )
    os.execlp("make", "make", "restore-check", "APP=immich")


if __name__ == "__main__":
    main(*sys.argv[1:])
