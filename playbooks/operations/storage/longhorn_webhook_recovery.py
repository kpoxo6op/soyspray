#!/usr/bin/env python3
"""Recover only stale Longhorn admission trust after the 1.11.3 upgrade."""

import argparse
import base64
import subprocess
import time

from kubernetes import client, config


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--kubeconfig", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    config.load_kube_config(config_file=args.kubeconfig)
    core = client.CoreV1Api()
    apps = client.AppsV1Api()
    admission = client.AdmissionregistrationV1Api()
    ds = apps.read_namespaced_daemon_set("longhorn-manager", "longhorn-system")
    images = [c.image for c in ds.spec.template.spec.containers if c.name == "longhorn-manager"]
    if len(images) != 1 or not images[0].endswith(":v1.11.3"):
        raise RuntimeError("Refusing: manager target is not v1.11.3")
    ca = core.read_namespaced_secret("longhorn-webhook-ca", "longhorn-system").data["tls.crt"]
    # Require a regenerated PKCS8 key without exposing it.
    key = core.read_namespaced_secret("longhorn-webhook-ca", "longhorn-system").data["tls.key"]
    if not base64.b64decode(key).startswith(b"-----BEGIN PRIVATE KEY-----"):
        raise RuntimeError("Refusing: webhook CA is not regenerated")
    objects = [
        (
            admission.read_mutating_webhook_configuration,
            admission.delete_mutating_webhook_configuration,
            "longhorn-webhook-mutator",
        ),
        (
            admission.read_validating_webhook_configuration,
            admission.delete_validating_webhook_configuration,
            "longhorn-webhook-validator",
        ),
    ]
    captured = []
    for read, delete, name in objects:
        obj = read(name)
        if not obj.webhooks or any(
            w.client_config.service is None
            or w.client_config.service.name != "longhorn-admission-webhook"
            or w.client_config.service.namespace != "longhorn-system"
            or not w.client_config.ca_bundle
            for w in obj.webhooks
        ):
            raise RuntimeError("Refusing: unexpected webhook configuration")
        if not any(w.client_config.ca_bundle != ca for w in obj.webhooks):
            raise RuntimeError("Refusing: webhook trust is not stale: " + name)
        captured.append((delete, name, obj.metadata.uid, obj.metadata.resource_version))
    pods = core.list_namespaced_pod("longhorn-system", label_selector="app=longhorn-manager").items
    if not pods or any(
        p.metadata.owner_references is None
        or not any(o.uid == ds.metadata.uid and o.controller for o in p.metadata.owner_references)
        for p in pods
    ):
        raise RuntimeError("Refusing: manager pod ownership differs")
    print(
        "Stale Longhorn admission trust identified; manager target and ownership verified.",
        flush=True,
    )
    if not args.apply:
        return
    for delete, name, uid, rv in captured:
        delete(
            name,
            body=client.V1DeleteOptions(
                preconditions=client.V1Preconditions(uid=uid, resource_version=rv)
            ),
        )
    for pod in pods:
        core.delete_namespaced_pod(
            pod.metadata.name,
            "longhorn-system",
            body=client.V1DeleteOptions(
                preconditions=client.V1Preconditions(
                    uid=pod.metadata.uid, resource_version=pod.metadata.resource_version
                )
            ),
        )
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        try:
            current_ca = core.read_namespaced_secret("longhorn-webhook-ca", "longhorn-system").data[
                "tls.crt"
            ]
            current = [read(name) for read, _, name in objects]
            ready = core.list_namespaced_endpoints(
                "longhorn-system", field_selector="metadata.name=longhorn-admission-webhook"
            ).items
            if (
                current_ca == ca
                and all(
                    o.webhooks and all(w.client_config.ca_bundle == ca for w in o.webhooks)
                    for o in current
                )
                and any(s.addresses for e in ready for s in (e.subsets or []))
            ):
                subprocess.run(
                    [
                        "kubectl",
                        "--kubeconfig",
                        args.kubeconfig,
                        "-n",
                        "longhorn-system",
                        "annotate",
                        "settings.longhorn.io",
                        "default-replica-count",
                        "recovery-check=true",
                        "--overwrite",
                        "--dry-run=server",
                    ],
                    check=True,
                )
                print(
                    "Admission configurations trust the CA and server-side admission succeeded.",
                    flush=True,
                )
                return
        except client.exceptions.ApiException as exc:
            if exc.status != 404:
                raise
        time.sleep(2)
    raise RuntimeError(
        "Recovery incomplete: admission not verified; stop and investigate, do not downgrade"
    )


if __name__ == "__main__":
    main()
