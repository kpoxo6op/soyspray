"""Submit one opt-in, bounded backup Job without changing the active CronJob."""

import copy
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
LABEL = {"soyspray.vip/purpose": "node-home-pilot"}
SECRET = "node-backup-home-writer"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def resource(run, image, pin, source_uid, secret_uid):
    require(re.fullmatch("[a-z0-9][a-z0-9-]{0,23}", run), "Invalid pilot run name.")
    require(
        re.fullmatch("ghcr.io/kpoxo6op/node-backup@sha256:[a-f0-9]{64}", image)
        and re.fullmatch("[a-f0-9]{64}", pin),
        "Supply the reviewed home image and CA pins.",
    )
    spec = yaml.safe_load((ROOT / "manifests/cronjob.yaml").read_text())["spec"]["jobTemplate"][
        "spec"
    ]
    spec.update(activeDeadlineSeconds=3600, backoffLimit=0, ttlSecondsAfterFinished=86400)
    spec["template"]["metadata"]["labels"] = LABEL
    pod = spec["template"]["spec"]
    worker = pod["containers"][0]
    worker.update(
        image=image,
        command=[
            "/usr/local/bin/python3",
            "-c",
            "import sys; sys.path.insert(0, '/scripts'); from backup import run; sys.exit(run(home_pilot=True))",
        ],
    )
    for var in worker["env"]:
        if "valueFrom" in var:
            ref = var["valueFrom"]["secretKeyRef"]
            require(ref["name"] == "node-backup-credentials", "Review the source input contract.")
            ref["name"] = SECRET
    worker["env"].extend(
        [
            {"name": "RESTIC_CACERT", "value": "/run/node-backup-secrets/home-ca.pem"},
            {"name": "NODE_HOME_CA_SHA256", "value": pin},
        ]
    )
    for volume in pod["volumes"]:
        if volume["name"] == "credentials":
            volume["secret"]["secretName"] = SECRET
            volume["secret"]["items"].append({"key": "HOME_CA_PEM", "path": "home-ca.pem"})
        if volume["name"] == "work":
            volume["emptyDir"]["sizeLimit"] = "3Gi"
    identity = hashlib.sha256(
        json.dumps([run, spec, source_uid, secret_uid], sort_keys=True).encode()
    ).hexdigest()
    return {
        "apiVersion": "batch/v1",
        "kind": "Job",
        "metadata": {
            "name": "node-home-pilot",
            "namespace": "media",
            "labels": LABEL,
            "annotations": {"soyspray.vip/home-job-inputs": identity},
        },
        "spec": spec,
    }


def kubectl(*args, manifest=None):
    config = os.environ["SOYSPRAY_RECOVERY_KUBECONFIG"]
    return (
        subprocess.check_output(
            ["kubectl", "--kubeconfig", config, "--request-timeout=15s", "-n", "media", *args],
            input=json.dumps(manifest).encode() if manifest else None,
            stderr=subprocess.DEVNULL,
            timeout=20,
        )
        .decode()
        .strip()
    )


def admitted_spec(job):
    spec = copy.deepcopy(job["spec"])
    for key in (
        "controller-uid",
        "batch.kubernetes.io/controller-uid",
        "job-name",
        "batch.kubernetes.io/job-name",
    ):
        for labels in (
            spec["template"]["metadata"].get("labels", {}),
            spec.get("selector", {}).get("matchLabels", {}),
        ):
            if key in labels:
                require(
                    labels.pop(key) == job["metadata"]["uid" if key.endswith("uid") else "name"],
                    "Unexpected controller identity.",
                )
    return spec


def main():
    require(
        socket.gethostname().split(".")[0] == "node-1", "Run from the independent node-1 executor."
    )
    live = json.loads(kubectl("get", "cronjob", "node-backup", "-o", "json"))
    require(
        not live["spec"].get("suspend") and not live.get("status", {}).get("active"),
        "The primary backup must be enabled and idle.",
    )
    secret_uid = kubectl("get", "secret", SECRET, "-o", "jsonpath={.metadata.uid}")
    require(secret_uid, "The dedicated writer Secret is unavailable.")
    job = resource(
        os.environ["RUN_ID"],
        os.environ["NODE_HOME_IMAGE"],
        os.environ["NODE_HOME_CA_SHA256"],
        live["metadata"]["uid"],
        secret_uid,
    )
    name = job["metadata"]["name"]
    check = copy.deepcopy(job)
    check["metadata"]["name"] = name + "-admission"
    expected_spec = admitted_spec(
        json.loads(kubectl("create", "--dry-run=server", "-f", "-", "-o", "json", manifest=check))
    )

    def existing():
        return kubectl("get", "job", name, "--ignore-not-found", "-o", "json")

    current = existing()
    if not current:
        try:
            current = kubectl("create", "-f", "-", "-o", "json", manifest=job)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            # A concurrent POST or a lost acknowledgement may have created it.
            current = existing()
            require(
                current,
                "The create outcome is unknown. Inspect the single pilot Job before retrying.",
            )
    actual = json.loads(current)
    require(
        actual["metadata"].get("annotations", {}).get("soyspray.vip/home-job-inputs")
        == job["metadata"]["annotations"]["soyspray.vip/home-job-inputs"],
        "Another run owns the single pilot Job. Wait for its completion and expiry.",
    )
    uid = actual["metadata"]["uid"]
    deadline = time.monotonic() + 3720
    while True:
        meta = actual["metadata"]
        require(
            meta["uid"] == uid
            and admitted_spec(actual) == expected_spec
            and meta.get("labels", {}).items() >= LABEL.items()
            and meta.get("annotations", {}).get("soyspray.vip/home-job-inputs")
            == job["metadata"]["annotations"]["soyspray.vip/home-job-inputs"]
            and not meta.get("deletionTimestamp"),
            "Pilot identity changed.",
        )
        status = {
            c["type"]
            for c in actual.get("status", {}).get("conditions", [])
            if c["status"] == "True"
        }
        require(
            "Failed" not in status and time.monotonic() < deadline, "Pilot failed or timed out."
        )
        if "Complete" in status:
            break
        time.sleep(4)
        actual = json.loads(kubectl("get", "job", name, "-o", "json"))
    # Old images reject the opt-in function argument and never reach the normal pruning branch.
    pods = json.loads(
        kubectl("get", "pods", "-l", "batch.kubernetes.io/controller-uid=" + uid, "-o", "json")
    )["items"]
    require(
        len(pods) == 1
        and any(
            o["uid"] == uid and o["kind"] == "Job" and o.get("controller")
            for o in pods[0]["metadata"].get("ownerReferences", [])
        ),
        "Pilot Pod identity changed.",
    )
    report = json.loads(kubectl("logs", pods[0]["metadata"]["name"], "-c", "node-backup"))
    require(
        report.get("status") == "passed"
        and re.fullmatch("[0-9a-f]{64}", report.get("snapshot_id", "")),
        "Pilot did not return a complete snapshot.",
    )
    print(json.dumps({"status": "completed", "snapshot_id": report["snapshot_id"]}))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        sys.exit(str(error) if type(error) is ValueError else "Home node pilot failed.")
