"""Run on node-0. Resume only the exact declared pilot Job and wait on its UID."""

import copy
import hashlib
import json
import subprocess
import sys
import time

KUBE = [
    "kubectl",
    "--kubeconfig=/etc/kubernetes/admin.conf",
    "--request-timeout=20s",
    "-n",
    "immich",
]
ATTESTATION = "soyspray.vip/pilot-job-sha256"
LABELS = {"soyspray.vip/purpose": "immich-home-pilot"}


def kubectl(*args, resource=None):
    return (
        subprocess.check_output(
            [*KUBE, *args],
            input=json.dumps(resource).encode() if resource else None,
            stderr=subprocess.DEVNULL,
            timeout=30,
        )
        .decode()
        .strip()
    )


def semantic_spec(job):
    spec = copy.deepcopy(job["spec"])
    # Kubernetes supplies unique controller selectors and matching pod labels even
    # for a dry-run Job. Discard just those generated identities, keeping defaults
    # and admission mutations so extra env, mounts, containers or flags fail closed.
    labels = spec["template"].get("metadata", {}).get("labels", {})
    selector = spec.get("selector", {}).get("matchLabels", {})
    for key in (
        "controller-uid",
        "batch.kubernetes.io/controller-uid",
        "job-name",
        "batch.kubernetes.io/job-name",
    ):
        for mapping in (labels, selector):
            if key in mapping:
                value = job["metadata"]["uid" if key.endswith("uid") else "name"]
                if mapping.pop(key) != value:
                    raise ValueError("Unexpected controller label or selector")
    return spec


def verify(job, name, fingerprint, expected_spec, uid):
    meta = job["metadata"]
    if not (
        meta["name"] == name
        and meta["namespace"] == "immich"
        and meta.get("uid") == uid
        and uid
        and not meta.get("deletionTimestamp")
        and meta.get("labels", {}).get("soyspray.vip/purpose")
        == LABELS["soyspray.vip/purpose"]
        and meta.get("annotations", {}).get(ATTESTATION) == fingerprint
        and semantic_spec(job) == expected_spec
    ):
        raise ValueError("Pilot Job identity or admitted specification changed")


def run(inputs):
    name, desired = inputs["name"], inputs["spec"]
    if not (name == "immich-home-prepare" or name.startswith("immich-home-first-")):
        raise ValueError("Invalid pilot Job name")
    secret_uid = kubectl(
        "get", "secret", "immich-home-pilot", "-o", "jsonpath={.metadata.uid}"
    )
    if not secret_uid or not inputs["cron_uid"]:
        raise ValueError("Missing secret or CronJob identity")
    digest = hashlib.sha256(
        json.dumps(
            [name, desired, secret_uid, inputs["cron_uid"]],
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    resource = {
        "apiVersion": "batch/v1",
        "kind": "Job",
        "metadata": {
            "namespace": "immich",
            "labels": LABELS,
            "annotations": {ATTESTATION: digest},
        },
        "spec": desired,
    }
    # Use the same API server and admission chain to normalize the desired spec.
    resource["metadata"]["generateName"] = "immich-home-review-"
    normalized = json.loads(
        kubectl(
            "create", "--dry-run=server", "-f", "-", "-o", "json", resource=resource
        )
    )
    expected = semantic_spec(normalized)
    del resource["metadata"]["generateName"]
    resource["metadata"]["name"] = name
    existing = kubectl("get", "job", name, "--ignore-not-found", "-o", "json")
    job = json.loads(
        existing or kubectl("create", "-f", "-", "-o", "json", resource=resource)
    )
    uid = job["metadata"]["uid"]
    deadline = time.monotonic() + desired["activeDeadlineSeconds"] + 120
    while True:
        verify(job, name, digest, expected, uid)
        conditions = {
            c["type"]
            for c in job.get("status", {}).get("conditions", [])
            if c["status"] == "True"
        }
        if "Failed" in conditions:
            raise ValueError("Pilot Job failed")
        if "Complete" in conditions:
            print(
                ("resumed" if existing else "created") + " verified " + name + " " + uid
            )
            return
        if time.monotonic() >= deadline:
            raise ValueError("Pilot Job exceeded its deadline")
        time.sleep(5)
        job = json.loads(kubectl("get", "job", name, "-o", "json"))


if __name__ == "__main__":
    try:
        run(json.load(sys.stdin))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        sys.exit(
            str(error)
            if isinstance(error, ValueError)
            else "Pilot API operation failed."
        )
