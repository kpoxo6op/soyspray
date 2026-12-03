"""Recover a native snapshot of the real Boys volume using only scratch-mounted data clients."""

import argparse
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

from pilot import (
    LH,
    SECRET,
    TARGET,
    URL,
    Api,
    Pilot,
    complete,
    credentials,
    matches,
    path,
    require,
    wait,
)

SOURCE = "pvc-0283d8b0-df1b-4755-816b-55a629268beb"
SIZE = 256 * 1024**2
HERE = Path(__file__).resolve().parent
GROUP = "critical-recent"


def age(when):
    dt = datetime.fromisoformat(when.replace("Z", "+00:00"))
    return (datetime.now(timezone.utc) - dt).total_seconds()


def list_resources(api, kind, ns, labels):
    query = urlencode({"labelSelector": labels})
    return api.request("GET", path(kind, ns) + "?" + query)["items"]


def scratch_capacity(api, required=2 * SIZE):
    base = "/apis/longhorn.io/v1beta2/namespaces/longhorn-system/"
    pct = int(api.request("GET", base + "settings/storage-over-provisioning-percentage")["value"])
    minimum = int(
        api.request("GET", base + "settings/storage-minimal-available-percentage")["value"]
    )
    headroom = []
    for node in api.request("GET", base + "nodes")["items"]:
        if not node["spec"].get("allowScheduling") or node["spec"].get("evictionRequested"):
            continue
        for name, disk in node["spec"]["disks"].items():
            status = node["status"].get("diskStatus", {}).get(name, {})
            if (
                not disk.get("allowScheduling")
                or disk.get("evictionRequested")
                or not any(
                    c["type"] == "Schedulable" and c["status"] == "True"
                    for c in status.get("conditions", [])
                )
            ):
                continue
            total = status["storageMaximum"]
            headroom.append(
                min(
                    (total - disk["storageReserved"]) * pct // 100 - status["storageScheduled"],
                    status["storageAvailable"] - total * minimum // 100,
                )
            )
    require(
        any(x >= required for x in headroom),
        "No schedulable Longhorn disk has the bounded scratch headroom",
    )


def validate_record(record):
    uid = r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}"
    require(
        record["source"] == SOURCE
        and re.fullmatch(uid, record["sourceUID"])
        and re.fullmatch(uid, record["snapshotUID"])
        and re.fullmatch(r"[a-z0-9-]{1,63}", record["snapshot"])
        and re.fullmatch(r"ghcr[.]io/kpoxo6op/boys@sha256:[a-f0-9]{64}", record["image"])
        and age(record["captured"]) >= 0,
        "Invalid pinned source, timestamp or image",
    )


def inspect(api, *, stream=False):
    scratch_capacity(api)
    mode = (
        api.get("ConfigMap", "independent-source-policy", "lh-home-boys-parallel")
        if stream
        else None
    )
    src = api.get("Volume", SOURCE, LH)
    pvc = api.get("PersistentVolumeClaim", "boys-data", "boys")
    pv = api.get("PersistentVolume", SOURCE)
    target = api.get("BackupTarget", TARGET, LH)
    require(
        target
        and matches(
            {
                "spec": {"credentialSecret": SECRET, "backupTargetURL": URL},
                "status": {"available": True},
            },
            target,
        ),
        "Local target unavailable",
    )
    require(
        pvc
        and pvc["metadata"]["uid"] == SOURCE[4:]
        and pvc["spec"]["volumeName"] == SOURCE
        and matches(
            {
                "claimRef": {"uid": SOURCE[4:], "namespace": "boys", "name": "boys-data"},
                "csi": {"driver": "driver.longhorn.io", "volumeHandle": SOURCE},
            },
            pv["spec"],
        ),
        "Unexpected original Boys claim or backing volume",
    )
    require(
        matches(
            {
                "spec": {
                    "size": str(SIZE),
                    "numberOfReplicas": 3,
                    "freezeFilesystemForSnapshot": "enabled",
                    "dataEngine": "v1",
                },
                "status": {"robustness": "healthy", "state": "attached"},
            },
            src,
        )
        and (
            src["spec"]["backupTargetName"] in ("critical-s3", TARGET)
            if mode
            else src["spec"]["backupTargetName"] == "critical-s3"
        ),
        "Production volume guard failed",
    )
    pods = api.request("GET", path("Pod", "boys"))["items"]
    matches_app = [
        c["imageID"]
        for pod in pods
        if not pod["metadata"].get("deletionTimestamp")
        and any(
            v.get("persistentVolumeClaim", {}).get("claimName") == "boys-data"
            for v in pod["spec"].get("volumes", [])
        )
        for c in pod["status"].get("containerStatuses", [])
        if c["name"] == "web" and c.get("ready")
    ]
    require(
        len(matches_app) == 1
        and re.fullmatch(r"ghcr.io/kpoxo6op/boys@sha256:[a-f0-9]{64}", matches_app[0]),
        "Require one Ready Boys image with the expected source claim",
    )
    selected = GROUP
    if mode:
        selected = "seagate-home-src"
        schedule = api.request(
            "GET", f"/apis/longhorn.io/v1beta2/namespaces/{LH}/recurringjobs/{selected}"
        )
        require(
            matches(
                {
                    "immutable": True,
                    "metadata": {"labels": {"soyspray.vip/home-source-schedule": "v1"}},
                    "data": {"source": SOURCE, "job": selected},
                },
                mode,
            )
            and schedule
            and mode["data"]["jobUID"] == schedule["metadata"]["uid"]
            and matches(
                {
                    "task": "snapshot-force-create",
                    "cron": "10,40 * * * *",
                    "retain": 2,
                    "groups": [selected],
                    "labels": {"soyspray-home-source": selected},
                },
                schedule["spec"],
            )
            and src["metadata"]["labels"].get("recurring-job-group.longhorn.io/" + selected)
            == "enabled",
            "Independent source is paused or differs from the qualified policy",
        )
    snaps = list_resources(api, "Snapshot", LH, "longhornvolume=" + SOURCE)
    candidates = [
        s
        for s in snaps
        if s["spec"]["volume"] == SOURCE
        and s.get("status", {}).get("readyToUse")
        and not s["metadata"].get("deletionTimestamp")
        and not s["status"].get("markRemoved")
        and s["status"].get("labels", {}).get("RecurringJob") == selected
        and (selected == GROUP or s["status"]["labels"].get("soyspray-home-source") == selected)
        and s["status"].get("creationTime")
    ]
    require(candidates, "No ready native recent point")
    snap = max(candidates, key=lambda s: s["status"]["creationTime"])
    require(
        0 <= age(snap["status"]["creationTime"]) <= 1800,
        "Latest native source point exceeds 30 minutes",
    )
    return {
        "source": SOURCE,
        "sourceUID": src["metadata"]["uid"],
        "sourceJob": selected,
        "snapshot": snap["metadata"]["name"],
        "snapshotUID": snap["metadata"]["uid"],
        "captured": snap["status"]["creationTime"],
        "image": matches_app[0],
    }


class Boys(Pilot):
    def __init__(self, api, run):
        require(re.fullmatch(r"[a-z][a-z0-9]{0,11}", run), "Invalid Boys proof ID")
        super().__init__(api, "boys-" + run)
        self.labels["soyspray.vip/real-source"] = "boys"

    def init(self):
        self.pin(self.object("Namespace", self.ns, ""))
        isolated = self.object(
            "NetworkPolicy",
            self.ns,
            self.ns,
            spec={"podSelector": {}, "policyTypes": ["Ingress", "Egress"]},
        )
        require(
            not isolated["spec"].get("ingress") and not isolated["spec"].get("egress"),
            "Unsafe isolation",
        )
        existing = self.api.get("ConfigMap", "source-point", self.ns)
        record = existing["data"] if existing else inspect(self.api)
        self.object("ConfigMap", "source-point", self.ns, immutable=True, data=record)
        validate_record(record)
        return record

    def reader(self, role, record, volume):
        name = f"{self.ns}-{role}-check"
        pod = self.object(
            "Pod",
            name,
            self.ns,
            spec={
                "restartPolicy": "Never",
                "automountServiceAccountToken": False,
                "enableServiceLinks": False,
                "activeDeadlineSeconds": 3600,
                "securityContext": {
                    "runAsNonRoot": True,
                    "runAsUser": 1000,
                    "runAsGroup": 1000,
                    "seccompProfile": {"type": "RuntimeDefault"},
                },
                "volumes": [
                    {
                        "name": "volume",
                        "persistentVolumeClaim": {
                            "claimName": f"{self.ns}-{role}",
                            "readOnly": True,
                        },
                    },
                    {"name": "tmp", "emptyDir": {"medium": "Memory", "sizeLimit": "64Mi"}},
                ],
                "containers": [
                    {
                        "name": "check",
                        "image": record["image"],
                        "command": ["python", "-c", "import time; time.sleep(3500)"],
                        "env": [
                            {"name": "PINNED_VOLUME", "value": volume},
                            {"name": "PYTHONDONTWRITEBYTECODE", "value": "1"},
                        ],
                        "volumeMounts": [
                            {"name": "volume", "mountPath": "/data", "readOnly": True},
                            {"name": "tmp", "mountPath": "/tmp"},
                        ],
                        "resources": {
                            "requests": {"cpu": "10m", "memory": "32Mi"},
                            "limits": {"cpu": "500m", "memory": "192Mi"},
                        },
                        "securityContext": {
                            "readOnlyRootFilesystem": True,
                            "allowPrivilegeEscalation": False,
                            "capabilities": {"drop": ["ALL"]},
                        },
                    }
                ],
            },
        )

        def ready(obj):
            require(obj["metadata"]["uid"] == pod["metadata"]["uid"], "Reader was replaced")
            require(
                obj.get("status", {}).get("phase") not in ("Failed", "Succeeded"),
                "Reader expired; release it before retry",
            )
            return any(c.get("ready") for c in obj.get("status", {}).get("containerStatuses", []))

        wait(self.api, "Pod", name, self.ns, ready)
        return name

    def evidence(self, pod, app):
        source = (HERE / "payload.py").read_text()
        verifier = (HERE / "check_restore.py").read_text() if app else ""
        program = "VERIFIER = " + repr(verifier) + "\n" + source
        result = subprocess.run(
            [
                "kubectl",
                "--kubeconfig=/etc/kubernetes/admin.conf",
                "-n",
                self.ns,
                "exec",
                "-i",
                pod,
                "-c",
                "check",
                "--",
                "python",
                "-",
            ],
            input=program,
            text=True,
            capture_output=True,
            timeout=150,
        )
        require(
            result.returncode == 0,
            "Read-only archive or application verification failed; payload output withheld",
        )
        data = json.loads(result.stdout)
        require(
            re.fullmatch(r"[0-9a-f]{64}", data["sha256"])
            and data["files"] > 0
            and data["application_checked"] == app,
            "Incomplete Boys evidence",
        )
        return data

    def release(self, role, handle, url="", clone_source=""):
        name = self.ns + "-" + role
        require(
            re.fullmatch(r"pvc-[0-9a-f-]{36}", handle) and handle != SOURCE,
            "Invalid scratch release identity",
        )
        pvc = self.api.get("PersistentVolumeClaim", name, self.ns)
        if pvc:
            require(
                matches(self.labels, pvc["metadata"].get("labels", {}))
                and "pvc-" + pvc["metadata"]["uid"] == handle
                and pvc["spec"]["volumeName"] == handle,
                "Foreign scratch claim",
            )
            if not pvc["metadata"].get("deletionTimestamp"):
                require(self.volume(pvc, name, url) == handle, "Unexpected scratch volume")
                if clone_source:
                    vol = self.api.get("Volume", handle, LH)
                    require(
                        vol["spec"].get("dataSource") == clone_source
                        and vol["spec"].get("cloneMode") == "full-copy",
                        "Unexpected clone source",
                    )
                self.api.remove("PersistentVolumeClaim", name, self.ns, self.labels, checked=pvc)
        self.wait_for_release(name, handle.removeprefix("pvc-"), handle)
        self.api.remove("StorageClass", name, "", self.labels)

    def run_real(self):
        credentials(self.api)
        record = self.init()
        source = f"snap://{SOURCE}/{record['snapshot']}"
        clone = self.storage("clone", clone_from=source, size="256Mi")
        require(clone != SOURCE, "Refusing to mount original as scratch")

        def cloned(obj):
            state = obj.get("status", {}).get("cloneStatus", {})
            require(
                state.get("state") != "failed",
                "Native clone failed; selected source point may have rotated",
            )
            return matches(
                {"state": "completed", "sourceVolume": SOURCE, "snapshot": record["snapshot"]},
                state,
            )

        wait(self.api, "Volume", clone, LH, cloned, seconds=600)
        source_pod = self.reader("clone", record, clone)
        before = self.evidence(source_pod, False)
        self.object("Snapshot", self.point, LH, spec={"volume": clone, "createSnapshot": True})
        wait(self.api, "Snapshot", self.point, LH, lambda s: s.get("status", {}).get("readyToUse"))
        self.api.ensure(
            "Backup",
            self.point,
            LH,
            {**self.labels, "backup-target": TARGET, "backup-volume": clone},
            spec={
                "snapshotName": self.point,
                "backupMode": "incremental",
                "labels": {
                    "soyspray-source": SOURCE,
                    "soyspray-source-point": record["snapshot"],
                    "soyspray-content-sha256": before["sha256"],
                    "soyspray-source-time": record["captured"],
                },
            },
        )
        backup = wait(self.api, "Backup", self.point, LH, lambda b: complete(b, self.point, clone))
        self.api.remove("Pod", source_pod, self.ns, self.labels)
        url = backup["status"]["url"]
        restored = self.storage("restore", url, size="256Mi")
        require(restored not in (SOURCE, clone), "Unexpected restored volume identity")
        wait(
            self.api,
            "Volume",
            restored,
            LH,
            lambda v: (
                v.get("status", {}).get("restoreInitiated")
                and v["status"].get("restoreRequired") is False
            ),
        )
        restored_pod = self.reader("restore", record, restored)
        after = self.evidence(restored_pod, True)
        require(
            before["sha256"] == after["sha256"] and before["files"] == after["files"],
            "Restored filesystem differs from the actual Boys source point",
        )
        self.api.remove("Pod", restored_pod, self.ns, self.labels)
        print(
            json.dumps(
                {
                    "status": "verified-boys-data",
                    "source": SOURCE,
                    "point": record["snapshot"],
                    "captured": record["captured"],
                    "local_backup": self.point,
                    "backup_uid": backup["metadata"]["uid"],
                    "clone": clone,
                    "restored": restored,
                    "files": after["files"],
                    "source_bytes": after["bytes"],
                    "sha256": after["sha256"],
                    "application_checked": True,
                    "original_login_identity_checked": False,
                }
            )
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["inspect", "prove", "cleanup"])
    parser.add_argument("run")
    args = parser.parse_args()
    require(args.run != "parallel", "Reserved stream identity")
    api = Api()
    op = Boys(api, args.run)
    if args.action == "inspect":
        print(json.dumps(inspect(api)))
    elif args.action == "prove":
        op.run_real()
    else:
        ns = api.get("Namespace", op.ns)
        require(ns, "Unknown proof")
        op.pin(ns)
        op.api.remove("Pod", f"{op.ns}-restore-check", op.ns, op.labels)
        op.api.remove("Pod", f"{op.ns}-clone-check", op.ns, op.labels)
        backup = api.get("Backup", op.point, LH)
        record = api.get("ConfigMap", "source-point", op.ns)
        require(
            backup
            and matches(op.labels, backup["metadata"]["labels"])
            and record
            and matches(op.labels, record["metadata"]["labels"]),
            "Missing owned backup or source record",
        )
        clone = backup["metadata"]["labels"]["backup-volume"]
        require(
            complete(backup, op.point, clone)
            and clone != SOURCE
            and record["data"]["source"] == SOURCE,
            "No completed local clone backup",
        )
        op.labels.pop("soyspray.vip/pilot-namespace-uid")
        op.cleanup()
        op.release("clone", clone, clone_source=f"snap://{SOURCE}/{record['data']['snapshot']}")


if __name__ == "__main__":
    main()
