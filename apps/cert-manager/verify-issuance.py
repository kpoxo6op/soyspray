"""Verify explicit key reuse with a new self-signed issuer and certificate."""

import base64
import subprocess
import time

from kubernetes import client, config
from kubernetes.client.exceptions import ApiException

GROUP = "cert-manager.io"
VERSION = "v1"
NAME = "upgrade-check"


def issued_key(core, custom, namespace, hostname, previous):
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        cert = custom.get_namespaced_custom_object(GROUP, VERSION, namespace, "certificates", NAME)
        status = cert.get("status", {})
        ready = any(
            item["type"] == "Ready"
            and item["status"] == "True"
            and item.get("observedGeneration") == cert["metadata"]["generation"]
            for item in status.get("conditions", [])
        )
        revision = status.get("revision", 0)
        if ready and revision > previous:
            secret = core.read_namespaced_secret(NAME, namespace)
            pem = base64.b64decode(secret.data["tls.crt"], validate=True)
            names = subprocess.check_output(
                ["openssl", "x509", "-noout", "-ext", "subjectAltName"], input=pem
            )
            if f"DNS:{hostname}".encode() in names:
                key = subprocess.check_output(["openssl", "x509", "-pubkey", "-noout"], input=pem)
                return revision, key
        time.sleep(2)
    raise TimeoutError(f"Timed out waiting for issuance for {hostname}")


def verify():
    config.load_kube_config("/etc/kubernetes/admin.conf")
    core, custom = client.CoreV1Api(), client.CustomObjectsApi()
    namespace = core.create_namespace({"metadata": {"generateName": "cm-upgrade-proof-"}}).metadata
    try:
        custom.create_namespaced_custom_object(
            GROUP,
            VERSION,
            namespace.name,
            "issuers",
            {
                "apiVersion": "cert-manager.io/v1",
                "kind": "Issuer",
                "metadata": {"name": NAME},
                "spec": {"selfSigned": {}},
            },
        )
        first, second = "first.example.invalid", "second.example.invalid"
        custom.create_namespaced_custom_object(
            GROUP,
            VERSION,
            namespace.name,
            "certificates",
            {
                "apiVersion": "cert-manager.io/v1",
                "kind": "Certificate",
                "metadata": {"name": NAME},
                "spec": {
                    "issuerRef": {"name": NAME},
                    "secretName": NAME,
                    "privateKey": {"rotationPolicy": "Never"},
                    "dnsNames": [first],
                },
            },
        )
        revision, key = issued_key(core, custom, namespace.name, first, 0)
        custom.patch_namespaced_custom_object(
            GROUP,
            VERSION,
            namespace.name,
            "certificates",
            NAME,
            {"spec": {"dnsNames": [second]}},
        )
        renewed, new_key = issued_key(core, custom, namespace.name, second, revision)
        if key != new_key:
            raise RuntimeError(
                "The controller rotated an explicitly retained certificate key during renewal"
            )
        print(
            f"Isolated certificate issued and renewed, revisions {revision} and {renewed}. Public key preserved."
        )
    finally:
        core.delete_namespace(
            namespace.name,
            body=client.V1DeleteOptions(preconditions=client.V1Preconditions(uid=namespace.uid)),
        )
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            try:
                core.read_namespace(namespace.name)
            except ApiException as exc:
                if exc.status == 404:
                    break
                raise
            time.sleep(2)
        else:
            raise TimeoutError(f"Namespace cleanup pending for {namespace.name}")


if __name__ == "__main__":
    verify()
