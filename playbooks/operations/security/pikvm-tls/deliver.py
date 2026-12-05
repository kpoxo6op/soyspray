#!/usr/bin/env python3
"""Deliver one PiKVM certificate and record the identity actually served on the LAN."""

import base64
import datetime
import json
import os
import socket
import ssl
import subprocess
import time
from pathlib import Path

HOST = "pikvm.soyspray.vip"
DIR = Path("/etc/soyspray-pikvm-tls")
KUBE = [
    "/usr/local/bin/kubectl",
    "--kubeconfig=/etc/kubernetes/admin.conf",
    "--cache-dir=/tmp/soyspray-pikvm-kube",
    "-n",
    "cert-manager",
]
LEASE = "pikvm-tls-delivery"


def served():
    context = ssl.create_default_context()
    with socket.create_connection((HOST, 443), timeout=5) as sock:
        with context.wrap_socket(sock, server_hostname=HOST) as stream:
            return stream.getpeercert(binary_form=True)


def certificate():
    output = subprocess.check_output([*KUBE, "get", "secret", "pikvm-tls", "-o", "json"])
    secret = json.loads(output)
    if secret["type"] != "kubernetes.io/tls":
        raise RuntimeError("Expected a TLS Secret")
    data = secret["data"]
    chain = base64.b64decode(data["tls.crt"], validate=True)
    key = base64.b64decode(data["tls.key"], validate=True)
    end = b"-----END CERTIFICATE-----"
    leaf = chain[: chain.index(end) + len(end)]
    subprocess.run(["openssl", "x509", "-noout", "-checkend", "864000"], input=leaf, check=True)
    return ssl.PEM_cert_to_DER_cert(leaf.decode()), {"cert": chain.decode(), "key": key.decode()}


def record_verification():
    timestamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    spec = {"holderIdentity": HOST, "renewTime": timestamp}
    resource = {
        "apiVersion": "coordination.k8s.io/v1",
        "kind": "Lease",
        "metadata": {"name": LEASE, "namespace": "cert-manager"},
        "spec": spec,
    }
    subprocess.run(
        [*KUBE, "apply", "--server-side", "--field-manager=pikvm-tls", "-f", "-"],
        input=json.dumps(resource).encode(),
        check=True,
    )


def main():
    if os.geteuid() or socket.gethostname().split(".")[0] != "node-0":
        raise RuntimeError("Run on the designated node-0 controller")
    expected, payload = certificate()
    try:
        current = served()
    except (OSError, ssl.SSLError):
        current = None
    if current != expected:
        ssh = [
            "ssh",
            "-F",
            "/dev/null",
            "-o",
            "BatchMode=yes",
            "-o",
            "IdentitiesOnly=yes",
            "-o",
            "StrictHostKeyChecking=yes",
            "-o",
            f"UserKnownHostsFile={DIR}/known_hosts",
            "-o",
            "ConnectTimeout=5",
            "-i",
            str(DIR / "id_ed25519"),
            "root@" + HOST,
        ]
        subprocess.run(ssh, input=json.dumps(payload).encode(), check=True, timeout=90)
        for _ in range(20):
            try:
                if served() == expected:
                    break
            except OSError:
                pass
            time.sleep(1)
        else:
            raise RuntimeError("PiKVM did not serve the expected trusted certificate")
    record_verification()


if __name__ == "__main__":
    main()
