"""Node-local init and disaster handoff for the two opt-in secondary pilot clients."""

import argparse
import base64
import hashlib
import json
import os
import re
import socket
import ssl
import subprocess
import time
from pathlib import Path
from xml.etree import ElementTree

ESCROW = Path("/etc/soyspray-seagate-escrow")
REPO = "s3:https://192.168.20.10:9447/node-backup-home-pilot/node"
RESTIC = (
    "restic/restic:0.18.1@sha256:39d9072fb5651c80d75c7a811612eb60b4c06b32ffe87c2e9f3c7222e1797e76"
)
KUBE = ["kubectl", "--kubeconfig=/etc/kubernetes/admin.conf", "--request-timeout=15s"]


def need(value, reason):
    if not value:
        raise RuntimeError(reason)


def ca_pin(ca):
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(ca.strip())).hexdigest()


def node_fields(shared, seed, credentials):
    return {
        **{k: credentials[k] for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_REGION")},
        "RESTIC_PASSWORD": shared.derive(seed, "restic-password").hex(),
        "RESTIC_REPOSITORY": REPO,
    }


def kube(ns, *args, document=None):
    # Envelopes/credentials are never sent back to Ansible. Do not include API bodies in errors.
    payload = json.dumps(document).encode() if document is not None else None
    out = subprocess.run([*KUBE, "-n", ns, *args], input=payload, capture_output=True)
    need(out.returncode == 0, f"Kubernetes {args[0]} in {ns} failed")
    return json.loads(out.stdout) if out.stdout.strip() else None


def node_secret(shared, seed, writer):
    fields = {**node_fields(shared, seed, writer), "HOME_CA_PEM": writer["ca.crt"]}
    name, ns = "node-backup-home-writer", "media"
    required = {k: base64.b64encode(v.encode()).decode() for k, v in fields.items()}
    label = {"soyspray.vip/native-lane": "node"}
    existing = kube(ns, "get", "secret", name, "--ignore-not-found", "-o", "json")
    if existing:
        need(
            existing.get("data") == required
            and existing.get("immutable") is True
            and existing.get("type") == "Opaque"
            and not existing["metadata"].get("deletionTimestamp")
            and existing["metadata"].get("labels", {}).get("soyspray.vip/native-lane") == "node",
            "Existing immutable node pilot Secret is foreign or differs",
        )
    else:
        existing = kube(
            ns,
            "create",
            "-f",
            "-",
            "-o",
            "json",
            document={
                "apiVersion": "v1",
                "kind": "Secret",
                "metadata": {"name": name, "labels": label},
                "immutable": True,
                "type": "Opaque",
                "data": required,
            },
        )

    return existing["metadata"]["uid"]


def fresh_node_prefix(xml):
    listing = ElementTree.fromstring(xml)
    marker = "node/.soyspray-native-probe/marker-v1"
    return (
        listing.tag.rsplit("}", 1)[-1] == "ListBucketResult"
        and listing.findtext("{*}IsTruncated") == "false"
        and [n.text for n in listing.findall("{*}Contents/{*}Key")] == [marker]
    )


def initialize_repo(shared, writer, request, secret_uid):
    bucket = "node-backup-home-pilot"
    status, _ = request(shared, 9447, False, "HEAD", bucket + "/node/config", writer)
    need(status in (200, 404), "Unexpected Restic config preflight status")
    role = "init" if status == 404 else "check"
    job_name = f"node-restic-{role}-" + hashlib.sha256(secret_uid.encode()).hexdigest()[:16]
    existing = kube("media", "get", "job", job_name, "--ignore-not-found", "-o", "json")
    if not existing and status == 404:
        code, xml = request(
            shared, 9447, False, "GET", bucket + "?list-type=2&max-keys=2&prefix=node%2F", writer
        )
        need(
            code == 200 and fresh_node_prefix(xml),
            "Refusing to initialize a nonempty or unverified Restic prefix",
        )
    name = "node-backup-home-writer"
    secret_env = [
        {"name": key, "valueFrom": {"secretKeyRef": {"name": name, "key": key}}}
        for key in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_REGION", "RESTIC_REPOSITORY")
    ]
    script = """if restic --no-cache --no-lock cat config >/dev/null; then exit 0; else code=$?; fi
[ "$code" -eq 10 ] && [ "$ALLOW_INIT" = yes ] || exit 1
restic --no-cache init --repository-version 2 >/dev/null
restic --no-cache --no-lock cat config >/dev/null"""
    pod = {
        "automountServiceAccountToken": False,
        "restartPolicy": "Never",
        "securityContext": {
            "runAsNonRoot": True,
            "runAsUser": 1000,
            "runAsGroup": 1000,
            "fsGroup": 1000,
            "seccompProfile": {"type": "RuntimeDefault"},
        },
        "volumes": [
            {"name": "tmp", "emptyDir": {"medium": "Memory", "sizeLimit": "32Mi"}},
            {
                "name": "identity",
                "secret": {
                    "secretName": name,
                    "items": [
                        {"key": "RESTIC_PASSWORD", "path": "password"},
                        {"key": "HOME_CA_PEM", "path": "ca.pem"},
                    ],
                },
            },
        ],
        "containers": [
            {
                "name": "repository",
                "image": RESTIC,
                "command": ["/bin/sh", "-ec", script],
                "volumeMounts": [
                    {"name": "identity", "mountPath": "/identity", "readOnly": True},
                    {"name": "tmp", "mountPath": "/tmp"},
                ],
                "securityContext": {
                    "allowPrivilegeEscalation": False,
                    "readOnlyRootFilesystem": True,
                    "capabilities": {"drop": ["ALL"]},
                },
                "resources": {
                    "requests": {"cpu": "10m", "memory": "64Mi"},
                    "limits": {"cpu": "500m", "memory": "256Mi"},
                },
                "env": [
                    *secret_env,
                    {"name": "ALLOW_INIT", "value": "yes" if status == 404 else "no"},
                    {"name": "AWS_EC2_METADATA_DISABLED", "value": "true"},
                    {"name": "RESTIC_PASSWORD_FILE", "value": "/identity/password"},
                    {"name": "RESTIC_CACERT", "value": "/identity/ca.pem"},
                ],
            }
        ],
    }
    spec = {
        "backoffLimit": 0,
        "activeDeadlineSeconds": 300,
        "ttlSecondsAfterFinished": 86400,
        "template": {"spec": pod},
    }
    fp = hashlib.sha256(json.dumps([secret_uid, spec], sort_keys=True).encode()).hexdigest()
    tag = "soyspray.vip/node-repo-inputs"
    metadata = {
        "name": job_name,
        "labels": {"soyspray.vip/native-lane": "node"},
        "annotations": {tag: fp},
    }
    job = existing or kube(
        "media",
        "create",
        "-f",
        "-",
        "-o",
        "json",
        document={"apiVersion": "batch/v1", "kind": "Job", "metadata": metadata, "spec": spec},
    )
    meta = job["metadata"]

    def consistent(wanted, observed):
        if isinstance(wanted, dict):
            return isinstance(observed, dict) and all(
                k in observed and consistent(v, observed[k]) for k, v in wanted.items()
            )
        if isinstance(wanted, list):
            return (
                isinstance(observed, list)
                and len(observed) == len(wanted)
                and all(consistent(a, b) for a, b in zip(wanted, observed, strict=True))
            )
        return wanted == observed

    need(
        consistent(metadata, meta)
        and consistent(spec, job["spec"])
        and not meta.get("deletionTimestamp"),
        "Refusing to trust an unexpected or terminating Restic operation",
    )
    deadline = time.monotonic() + 360
    while time.monotonic() < deadline:
        check = kube("media", "get", "job", meta["name"], "-o", "json")
        need(check["metadata"]["uid"] == meta["uid"], "Restic init Job replaced")
        conditions = {
            v["type"]
            for v in check.get("status", {}).get("conditions", [])
            if v["status"] == "True"
        }
        need("Failed" not in conditions, "Node Restic validation or initialization failed")
        if "Complete" in conditions:
            head, _ = request(shared, 9447, False, "HEAD", bucket + "/node/config", writer)
            need(head == 200, "Completed job no longer has a Restic config")
            print(f"Restic repository authenticated by {meta['name']}")
            return
        time.sleep(4)
    raise RuntimeError("Node Restic initialization timed out")


def metadata(lane):
    import receiver_common as shared

    need(socket.gethostname().split(".")[0] == "node-0", "Read handoff fingerprint on node-0")
    output = {
        "ca_pin": ca_pin((Path("/etc/soyspray-seagate/tls/ca.pem")).read_text()),
        "seed_pin": hashlib.sha256(shared.derive(shared.seed(), "native/" + lane)).hexdigest(),
    }
    if lane == "obsidian":
        ep = kube("obsidian", "get", "endpoints", "obsidian-livesync-svc-couchdb", "-o", "json")
        refs = [
            addr["targetRef"]
            for subset in ep.get("subsets", [])
            if any(p["port"] == 5984 for p in subset.get("ports", []))
            for addr in subset.get("addresses", [])
            if addr.get("targetRef", {}).get("kind") == "Pod"
        ]
        need(len(refs) == 1, "Require one Ready CouchDB source endpoint")
        pod = kube("obsidian", "get", "pod", refs[0]["name"], "-o", "json")
        need(
            pod["metadata"]["uid"] == refs[0]["uid"]
            and not pod["metadata"].get("deletionTimestamp"),
            "Couch source pod identity changed",
        )
        images = [
            c["imageID"]
            for c in pod.get("status", {}).get("containerStatuses", [])
            if c["name"] == "couchdb" and c["ready"]
        ]
        need(
            len(images) == 1
            and re.fullmatch(r"docker.io/library/couchdb@sha256:[a-f0-9]{64}", images[0]),
            "Ready CouchDB image did not resolve to an official registry digest",
        )
        output["image"] = images[0]
    print(json.dumps(output))


def handoff(lane, ca_sha, seed_sha, image):
    import receiver_common as shared

    need(
        socket.gethostname().split(".")[0] == "node-1", "Credential materialization requires node-1"
    )
    shared.exact_dir(ESCROW)
    source = shared.run(
        "openssl",
        "pkeyutl",
        "-decrypt",
        "-inkey",
        ESCROW / "recipient.key",
        "-pkeyopt",
        "rsa_padding_mode:oaep",
        "-pkeyopt",
        "rsa_oaep_md:sha256",
        input=base64.b64decode((ESCROW / "seed.oaep.b64").read_bytes().strip(), validate=True),
    )
    seed = shared.derive(source, "native/" + lane)
    capath = ESCROW / "ca.pem"
    need(
        len(source) == 32
        and hashlib.sha256(seed).hexdigest() == seed_sha
        and ca_pin(capath.read_text()) == ca_sha,
        "Independent escrow or CA differs",
    )
    public = {"ca_file": str(capath), "ca_sha256": ca_sha}
    from native import advertised_get

    key = (
        "node-backup-home-pilot/node/.soyspray-native-probe/marker-v1"
        if lane == "node"
        else "obsidian-home-pilot/pilot/.soyspray-native-probe/obsidian-main.json"
    )
    advertised_get(
        9447 if lane == "node" else 9448,
        key,
        {
            "AWS_ACCESS_KEY_ID": shared.derive(seed, "reader-id").hex()[:20],
            "AWS_SECRET_ACCESS_KEY": shared.derive(seed, "reader-secret").hex(),
            "ca.crt": capath.read_text(),
        },
        "soyspray-native-verify-v1-" + lane,
    )
    roles = ("reader",) if lane == "node" else ("writer", "reader")
    for role in roles:
        aid = shared.derive(seed, role + "-id").hex()[:20]
        sec = shared.derive(seed, role + "-secret").hex()
        if lane == "node":
            doc = {
                **public,
                "node_backup_home_credentials": node_fields(
                    shared,
                    seed,
                    {
                        "AWS_ACCESS_KEY_ID": aid,
                        "AWS_SECRET_ACCESS_KEY": sec,
                        "AWS_REGION": "us-east-1",
                    },
                ),
            }
            name = "node-backup-home-reader"
        else:
            doc = {**public, "access_key": aid, "secret_key": sec}
            if role == "reader":
                need(
                    re.fullmatch(r"docker.io/library/couchdb@sha256:[a-f0-9]{64}", image),
                    "Invalid CouchDB pin",
                )
                doc["couch_image"] = image
            name = f"obsidian-home-{role}"
        shared.match_or_write(ESCROW / (name + ".json"), json.dumps(doc, sort_keys=True).encode())
    print(f"Independent {lane} role records verified on node-1")


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["metadata", "handoff"])
    p.add_argument("lane", choices=["node", "obsidian"])
    p.add_argument("--ca-pin", default="")
    p.add_argument("--seed-pin", default="")
    p.add_argument("--image", default="")
    args = p.parse_args()
    if args.action == "metadata":
        metadata(args.lane)
    else:
        handoff(args.lane, args.ca_pin, args.seed_pin, args.image)
