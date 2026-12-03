"""Publish only the Longhorn v2 pilot credential using the node-local receiver identity."""

import argparse
import base64
import json
import os
import ssl
import stat
import subprocess
import sys

RECORD = "/etc/soyspray-seagate-longhorn/longhorn-writer.json"
NAME = "longhorn-home-s3-v2"
LABEL = {"soyspray.vip/native-lane": "longhorn"}
KUBE = [
    "kubectl",
    "--kubeconfig=/etc/kubernetes/admin.conf",
    "--request-timeout=15s",
    "-n",
    "longhorn-system",
]


def fields(record):
    ca = record["ca.crt"].strip()
    ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT).load_verify_locations(cadata=ca)
    if (
        not record["AWS_ACCESS_KEY_ID"]
        or not record["AWS_SECRET_ACCESS_KEY"]
        or record["AWS_REGION"] != "us-east-1"
    ):
        raise ValueError("Invalid native receiver identity")
    return {
        "AWS_ACCESS_KEY_ID": record["AWS_ACCESS_KEY_ID"],
        "AWS_SECRET_ACCESS_KEY": record["AWS_SECRET_ACCESS_KEY"],
        "AWS_CERT": ca,
        "AWS_ENDPOINTS": "https://192.168.20.10:9444",
        "VIRTUAL_HOSTED_STYLE": "false",
    }


def ensure(check=False):
    with os.fdopen(os.open(RECORD, os.O_NOFOLLOW | os.O_RDONLY)) as stream:
        info = os.fstat(stream.fileno())
        if not (
            stat.S_ISREG(info.st_mode)
            and info.st_uid == 0
            and info.st_nlink == 1
            and stat.S_IMODE(info.st_mode) == 0o600
        ):
            raise ValueError("Invalid receiver identity file ownership")
        data = {
            k: base64.b64encode(v.encode()).decode() for k, v in fields(json.load(stream)).items()
        }
    old = subprocess.check_output(
        [*KUBE, "get", "secret", NAME, "--ignore-not-found", "-o", "json"],
        stderr=subprocess.DEVNULL,
    )
    if old.strip():
        secret = json.loads(old)
        if not (
            secret.get("data") == data
            and secret.get("immutable") is True
            and secret.get("type") == "Opaque"
            and secret["metadata"].get("labels", {}).get("soyspray.vip/native-lane") == "longhorn"
            and not secret["metadata"].get("deletionTimestamp")
        ):
            raise ValueError("Existing v2 credential differs or is foreign")
        print("matched")
    elif check:
        print("absent")
    else:
        doc = {
            "apiVersion": "v1",
            "kind": "Secret",
            "metadata": {"name": NAME, "labels": LABEL},
            "immutable": True,
            "type": "Opaque",
            "data": data,
        }
        subprocess.run(
            [*KUBE, "create", "-f", "-"],
            input=json.dumps(doc).encode(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
        )
        print("created")


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--check", action="store_true")
    try:
        ensure(args.parse_args().check)
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError):
        sys.exit("Longhorn v2 credential validation or creation failed on node-0")
