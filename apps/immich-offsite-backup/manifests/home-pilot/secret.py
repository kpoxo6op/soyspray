"""Provision the pilot Secret on node-0 without returning credentials to Ansible."""

import base64
import json
import os
import ssl
import stat
import subprocess
import sys

INPUT = "/etc/soyspray-seagate/immich-home-pilot.json"
NAME = "immich-home-pilot"
KUBECTL = ["kubectl", "--kubeconfig=/etc/kubernetes/admin.conf", "-n", "immich"]


def secret_data(values):
    fields = {
        "access_key": "AWS_ACCESS_KEY_ID",
        "secret_key": "AWS_SECRET_ACCESS_KEY",
        "restic_password": "RESTIC_PASSWORD",
        "ca_cert": "ca.crt",
    }
    if set(values) != set(fields) or not all(
        isinstance(value, str) and value.strip() for value in values.values()
    ):
        raise ValueError("Incomplete receiver identity")
    ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT).load_verify_locations(
        cadata=values["ca_cert"]
    )
    return {
        name: base64.b64encode(values[field].encode()).decode()
        for field, name in fields.items()
    }


def get_secret(name):
    output = subprocess.check_output(
        [*KUBECTL, "get", "secret", name, "--ignore-not-found", "-o", "json"]
    )
    return json.loads(output) if output.strip() else None


def main():
    with os.fdopen(os.open(INPUT, os.O_RDONLY | os.O_NOFOLLOW)) as inputs:
        info = os.fstat(inputs.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o077:
            raise ValueError("Unsafe receiver identity file")
        data = secret_data(json.load(inputs))
    production = get_secret("immich-paired-backup")
    if not production or any(
        data[key] == production["data"][key]
        for key in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "RESTIC_PASSWORD")
    ):
        raise ValueError("Home credentials must be independent")
    existing = get_secret(NAME)
    if existing is not None:
        if existing["data"] != data or existing.get("immutable") is not True:
            raise ValueError("Existing pilot Secret differs")
        print("matched")
        return
    if "--check" in sys.argv:
        print("absent")
        return
    resource = {
        "apiVersion": "v1",
        "kind": "Secret",
        "metadata": {"name": NAME, "namespace": "immich"},
        "type": "Opaque",
        "immutable": True,
        "data": data,
    }
    subprocess.run(
        [*KUBECTL, "create", "-f", "-"],
        input=json.dumps(resource).encode(),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )
    print("created")


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError):
        sys.exit(
            "Pilot Secret validation or creation failed. Inspect receiver provisioning on node-0."
        )
