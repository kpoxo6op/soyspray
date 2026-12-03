"""Create and verify an isolated Longhorn backup. Run via pilot.yml on node-0."""

import argparse
import base64
import hashlib
import json
import re
import sys
import time
from urllib.parse import parse_qs, urlsplit

from kubernetes import client, config
from kubernetes.client.exceptions import ApiException

LH = "longhorn-system"
TARGET = "seagate-home"
SECRET = "longhorn-home-s3-v2"
URL = "s3://longhorn-home@us-east-1/longhorn/"
ENDPOINT = "https://192.168.20.10:9444"
IMAGE = "python:3.13-alpine@sha256:399babc8b49529dabfd9c922f2b5eea81d611e4512e3ed250d75bd2e7683f4b0"
TAG = "soyspray.vip/longhorn-home-run"
UID_TAG = "soyspray.vip/pilot-namespace-uid"
KINDS = {
    "Namespace": ("v1", "namespaces"),
    "PersistentVolumeClaim": ("v1", "persistentvolumeclaims"),
    "PersistentVolume": ("v1", "persistentvolumes"),
    "Pod": ("v1", "pods"),
    "ConfigMap": ("v1", "configmaps"),
    "Secret": ("v1", "secrets"),
    "NetworkPolicy": ("networking.k8s.io/v1", "networkpolicies"),
    "StorageClass": ("storage.k8s.io/v1", "storageclasses"),
    **{
        k: ("longhorn.io/v1beta2", p)
        for k, p in [
            ("BackupTarget", "backuptargets"),
            ("Backup", "backups"),
            ("Snapshot", "snapshots"),
            ("Volume", "volumes"),
        ]
    },
}


class PilotError(Exception):
    pass


def require(test, message):
    if not test:
        raise PilotError(message)


def path(kind, ns="", name=""):
    api, plural = KINDS[kind]
    prefix = "/api/v1" if api == "v1" else f"/apis/{api}"
    scope = f"/namespaces/{ns}" if ns else ""
    return f"{prefix}{scope}/{plural}" + (f"/{name}" if name else "")


class Api:
    def __init__(self):
        config.load_kube_config("/etc/kubernetes/admin.conf", persist_config=False)
        self.client = client.ApiClient()

    def request(self, method, resource, body=None, *, accept="application/json"):
        try:
            return self.client.call_api(
                resource,
                method,
                body=body,
                response_type="object",
                header_params={
                    "Accept": accept,
                    "Content-Type": "application/json",
                },
                auth_settings=["BearerToken"],
                _return_http_data_only=True,
                _request_timeout=20,
            )
        except ApiException as exc:
            if method == "GET" and exc.status == 404:
                return None
            # API error bodies can contain credentials. Return only resource and status.
            raise PilotError(f"{method} {resource} HTTP {exc.status}") from None

    def get(self, kind, name, ns=""):
        return self.request("GET", path(kind, ns, name))

    def ensure(self, kind, name, ns, labels, **fields):
        resource = self.get(kind, name, ns)
        metadata = {"name": name, "labels": labels}
        if ns:
            metadata["namespace"] = ns
        expected = {
            "apiVersion": KINDS[kind][0],
            "kind": kind,
            "metadata": metadata,
            **fields,
        }
        if resource is None:
            resource = self.request("POST", path(kind, ns), expected)
            print(f"CHANGED created {kind}/{name}", flush=True)
        require(matches(expected, resource), f"Refusing to adopt mismatched {kind}/{name}")
        require(
            not resource["metadata"].get("deletionTimestamp"),
            f"{kind}/{name} is terminating",
        )
        return resource

    def remove(self, kind, name, ns, labels, checked=None):
        resource = checked if checked is not None else self.get(kind, name, ns)
        if not resource:
            return
        require(
            matches(labels, resource["metadata"].get("labels", {})),
            f"Foreign {kind}/{name}",
        )
        opts = {
            "apiVersion": "v1",
            "kind": "DeleteOptions",
            "preconditions": {
                "uid": resource["metadata"]["uid"],
                "resourceVersion": resource["metadata"]["resourceVersion"],
            },
        }
        self.request("DELETE", path(kind, ns, name), opts)
        print(f"CHANGED removed {kind}/{name}", flush=True)


def matches(expected, actual):
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(
            k in actual and matches(v, actual[k]) for k, v in expected.items()
        )
    if isinstance(expected, list):
        return (
            isinstance(actual, list)
            and len(expected) == len(actual)
            and all(matches(e, a) for e, a in zip(expected, actual, strict=True))
        )
    return actual == expected


def wait(api, kind, name, ns, ready, seconds=600):
    end = time.monotonic() + seconds
    while True:
        obj = api.get(kind, name, ns)
        if obj and ready(obj):
            return obj
        if time.monotonic() >= end:
            raise PilotError(f"Timed out waiting for {kind}/{name}")
        time.sleep(4)


def credentials(api):
    obj = api.get("Secret", SECRET, LH)
    require(obj, f"Receiver must provision {LH}/{SECRET}")
    data = obj.get("data", {})

    def read(key):
        return base64.b64decode(data.get(key, ""))

    require(read("AWS_ENDPOINTS") == ENDPOINT.encode(), "Receiver endpoint mismatch")
    require(read("VIRTUAL_HOSTED_STYLE").lower() == b"false", "Require path-style S3")
    require(b"-----BEGIN CERTIFICATE-----" in read("AWS_CERT"), "Missing receiver CA")
    require(
        read("AWS_ACCESS_KEY_ID") and read("AWS_SECRET_ACCESS_KEY"),
        "Missing dedicated key",
    )


def complete(backup, name, volume):
    status = backup.get("status", {})
    require(
        status.get("state") not in ("Error", "Unknown"),
        "Native backup reported a failure",
    )
    if status.get("state") != "Completed":
        return False
    url = status.get("url", "")
    query = parse_qs(urlsplit(url).query)
    require(
        status.get("progress") == 100
        and not status.get("error")
        and not any(k.lower() == "error" and v for k, v in (status.get("messages") or {}).items())
        and status.get("backupTargetName") == TARGET
        and status.get("volumeName") == volume
        and url.split("?", 1)[0] == URL
        and query == {"backup": [name], "volume": [volume]},
        "Backup identity, destination or completion evidence mismatch",
    )
    return True


class Pilot:
    def __init__(self, api, run):
        self.api = api
        require(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,16}[a-z0-9])?", run), "Invalid run ID")
        self.ns = f"lh-home-{run}"
        self.point = f"backup-{self.ns}"
        self.labels = {TAG: run}

    def object(self, kind, name, ns, **fields):
        return self.api.ensure(kind, name, ns, self.labels, **fields)

    def pin(self, namespace):
        require(
            matches(self.labels, namespace["metadata"].get("labels", {})),
            "Foreign namespace",
        )
        self.labels[UID_TAG] = namespace["metadata"]["uid"]

    def storage(self, role, url="", *, clone_from="", size="1Gi"):
        name = f"{self.ns}-{role}"
        params = dict(
            backupTargetName=TARGET,
            dataEngine="v1",
            fsType="ext4",
            numberOfReplicas="1",
            recurringJobSelector="[]",
        )
        if clone_from:
            require(
                not url and clone_from.startswith("snap://"),
                "Require a single native snapshot clone source",
            )
            params.update(dataSource=clone_from, cloneMode="full-copy")
        if url:
            params["fromBackup"] = url
        self.object(
            "StorageClass",
            name,
            "",
            provisioner="driver.longhorn.io",
            reclaimPolicy="Delete",
            volumeBindingMode="Immediate",
            parameters=params,
        )
        self.object(
            "PersistentVolumeClaim",
            name,
            self.ns,
            spec={
                "accessModes": ["ReadWriteOnce"],
                "volumeMode": "Filesystem",
                "storageClassName": name,
                "resources": {"requests": {"storage": size}},
            },
        )
        pvc = wait(
            self.api,
            "PersistentVolumeClaim",
            name,
            self.ns,
            lambda o: o.get("status", {}).get("phase") == "Bound",
        )
        handle = self.volume(pvc, name, url)
        if clone_from:
            native = self.api.get("Volume", handle, LH)
            require(
                native["spec"].get("dataSource") == clone_from
                and native["spec"].get("cloneMode") == "full-copy",
                "Clone source or mode differs",
            )
        return handle

    def volume(self, pvc, name, url):
        pv = self.api.get("PersistentVolume", pvc["spec"]["volumeName"])
        spec = pv["spec"]
        require(
            matches(
                {"namespace": self.ns, "name": name, "uid": pvc["metadata"]["uid"]},
                spec["claimRef"],
            ),
            "Mismatched PV binding",
        )
        require(
            spec["storageClassName"] == name and spec["csi"]["driver"] == "driver.longhorn.io",
            "Unexpected volume class or driver",
        )
        handle = spec["csi"]["volumeHandle"]
        require(
            handle == pv["metadata"]["name"] and handle == f"pvc-{pvc['metadata']['uid']}",
            "Unexpected dynamic volume identity",
        )
        native = self.api.get("Volume", handle, LH)
        require(
            native
            and native["spec"]["backupTargetName"] == TARGET
            and (native["spec"].get("fromBackup") or "") == url,
            "Unexpected Longhorn volume or restore source",
        )
        return handle

    def pod(self, role, command, seed=False):
        name = f"{self.ns}-{role}"
        volume = f"{self.ns}-{'seed' if seed else 'restore'}"
        worker = {
            "name": "data-check",
            "image": IMAGE,
            "command": ["python", "-c", command],
            "volumeMounts": [
                {
                    "name": "data",
                    "mountPath": "/data",
                    **({} if seed else {"readOnly": True}),
                }
            ],
            "securityContext": {
                "allowPrivilegeEscalation": False,
                "readOnlyRootFilesystem": True,
                "capabilities": {"drop": ["ALL"]},
            },
            "resources": {
                "requests": {"cpu": "10m", "memory": "16Mi"},
                "limits": {"cpu": "100m", "memory": "64Mi"},
            },
        }
        spec = {
            "automountServiceAccountToken": False,
            "enableServiceLinks": False,
            "restartPolicy": "Never",
            "activeDeadlineSeconds": 7200,
            "securityContext": {
                "runAsNonRoot": True,
                "runAsUser": 1000,
                "runAsGroup": 1000,
                "fsGroup": 1000,
                "fsGroupChangePolicy": "OnRootMismatch",
                "seccompProfile": {"type": "RuntimeDefault"},
            },
            "volumes": [
                {
                    "name": "data",
                    "persistentVolumeClaim": {
                        "claimName": volume,
                        **({} if seed else {"readOnly": True}),
                    },
                }
            ],
            "containers": [worker],
        }
        if seed:
            holder = {k: v for k, v in worker.items() if k != "volumeMounts"}
            holder.update(name="hold", command=["python", "-c", "import time; time.sleep(7100)"])
            spec["initContainers"], spec["containers"] = [worker], [holder]
        self.object("Pod", name, self.ns, spec=spec)

        def ready(obj):
            status = obj.get("status", {})
            require(status.get("phase") != "Failed", f"{name} failed")
            if seed:
                return status.get("phase") == "Running"
            return status.get("phase") == "Succeeded"

        return wait(self.api, "Pod", name, self.ns, ready)

    def run(self):
        credentials(self.api)
        self.api.ensure(
            "BackupTarget",
            TARGET,
            LH,
            {"soyspray.vip/target": TARGET},
            spec={
                "backupTargetURL": URL,
                "credentialSecret": SECRET,
                "pollInterval": "5m0s",
            },
        )
        wait(
            self.api,
            "BackupTarget",
            TARGET,
            LH,
            lambda o: o.get("status", {}).get("available"),
        )
        ns = self.object("Namespace", self.ns, "")
        self.pin(ns)
        policy = self.object(
            "NetworkPolicy",
            self.ns,
            self.ns,
            spec={"podSelector": {}, "policyTypes": ["Ingress", "Egress"]},
        )
        require(
            not policy["spec"].get("ingress") and not policy["spec"].get("egress"),
            "Pilot isolation policy permits traffic",
        )
        source = self.storage("seed")
        payload = f"soyspray-longhorn-pilot-v1 {ns['metadata']['uid']} {source}\n"
        digest = hashlib.sha256(payload.encode()).hexdigest()
        backup_labels = {
            **self.labels,
            "backup-volume": source,
            "backup-target": TARGET,
        }
        backup = self.api.get("Backup", self.point, LH)
        if not backup:
            writer = (
                "from pathlib import Path\nimport os\n"
                f"p=Path('/data/pilot'); payload={payload.encode()!r}\n"
                "if not p.exists():\n with p.open('xb') as f:\n  f.write(payload); f.flush(); os.fsync(f.fileno())\n"
                "if p.read_bytes() != payload: raise SystemExit(1)\nos.sync()"
            )
            self.pod("writer", writer, seed=True)
            self.object(
                "Snapshot",
                self.point,
                LH,
                spec={"volume": source, "createSnapshot": True},
            )
            wait(
                self.api,
                "Snapshot",
                self.point,
                LH,
                lambda o: o.get("status", {}).get("readyToUse"),
            )
        self.api.ensure(
            "Backup",
            self.point,
            LH,
            backup_labels,
            spec={"snapshotName": self.point, "backupMode": "incremental"},
        )
        backup = wait(
            self.api,
            "Backup",
            self.point,
            LH,
            lambda o: complete(o, self.point, source),
        )
        self.api.remove("Pod", f"{self.ns}-writer", self.ns, self.labels)
        url = backup["status"]["url"]
        restored = self.storage("restore", url)
        require(restored != source, "Source and destination resolve to one volume")

        def restored_ready(obj):
            status = obj.get("status", {})
            require(status.get("robustness") != "faulted", "Restored volume faulted")
            return status.get("restoreInitiated") and status.get("restoreRequired") is False

        wait(self.api, "Volume", restored, LH, restored_ready, seconds=900)
        reader = (
            f"# Restore volume {restored}, backup UID {backup['metadata']['uid']}\n"
            "from pathlib import Path\nimport hashlib\n"
            "d=hashlib.sha256(Path('/data/pilot').read_bytes()).hexdigest()\n"
            f"if d != {digest!r}: raise SystemExit(1)\n"
            "Path('/dev/termination-log').write_text(d)"
        )
        pod = self.pod("reader", reader)
        term = pod["status"]["containerStatuses"][0]["state"]["terminated"]
        require(
            term.get("exitCode") == 0 and term.get("message") == digest,
            "Restored digest attestation mismatch",
        )
        print(
            json.dumps(
                {
                    "result": "verified-synthetic",
                    "target": TARGET,
                    "backup": self.point,
                    "backup_uid": backup["metadata"]["uid"],
                    "source_volume": source,
                    "restored_volume": restored,
                    "snapshot_time": backup["status"]["snapshotCreatedAt"],
                    "sha256": digest,
                }
            )
        )

    def cleanup(self):
        ns = self.api.get("Namespace", self.ns)
        require(ns, "Pilot namespace not found")
        self.pin(ns)
        name = f"{self.ns}-restore"
        pvc = self.api.get("PersistentVolumeClaim", name, self.ns)
        receipt_name = f"{self.ns}-release"
        receipt = self.api.get("ConfigMap", receipt_name, self.ns)
        if receipt:
            require(
                matches(self.labels, receipt["metadata"].get("labels", {}))
                and receipt.get("immutable") is True,
                "Foreign cleanup receipt",
            )
        if pvc and not (receipt and pvc["metadata"].get("deletionTimestamp")):
            require(matches(self.labels, pvc["metadata"].get("labels", {})), "Foreign restored PVC")
            backup = self.api.get("Backup", self.point, LH)
            require(
                backup
                and matches(self.labels, backup["metadata"]["labels"])
                and complete(backup, self.point, backup["metadata"]["labels"]["backup-volume"]),
                "Missing owned completed backup",
            )
            handle = self.volume(pvc, name, backup["status"]["url"])
            require(handle != backup["status"]["volumeName"], "Refusing source volume cleanup")
            receipt = self.object(
                "ConfigMap",
                receipt_name,
                self.ns,
                immutable=True,
                data={"claimUID": pvc["metadata"]["uid"], "handle": handle},
            )
        if receipt:
            uid, handle = receipt["data"]["claimUID"], receipt["data"]["handle"]
            require(
                re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", uid)
                and handle == f"pvc-{uid}",
                "Invalid release receipt",
            )
            require(not pvc or pvc["metadata"]["uid"] == uid, "Restored PVC was replaced")
        self.api.remove("Pod", f"{self.ns}-reader", self.ns, self.labels)
        if pvc and not pvc["metadata"].get("deletionTimestamp"):
            self.api.remove("PersistentVolumeClaim", name, self.ns, self.labels, checked=pvc)
        if receipt:
            # Reclaim is CSI-owned. Observe only the captured UID-derived identifiers.
            self.wait_for_release(name, uid, handle)
        self.api.remove("StorageClass", name, "", self.labels)
        if receipt:
            self.api.remove("ConfigMap", receipt_name, self.ns, self.labels, checked=receipt)
            print(f"Verified release of restored PVC {uid}, PV and native volume {handle}")

    def wait_for_release(self, name, uid, handle):
        deadline = time.monotonic() + 600
        while True:
            pvc = self.api.get("PersistentVolumeClaim", name, self.ns)
            require(not pvc or pvc["metadata"]["uid"] == uid, "PVC name was reused during cleanup")
            if (
                not pvc
                and not self.api.get("PersistentVolume", handle)
                and not self.api.get("Volume", handle, LH)
            ):
                return
            require(
                time.monotonic() < deadline, f"Waiting for CSI to release {handle}; rerun cleanup"
            )
            time.sleep(4)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["inspect", "pilot", "cleanup"])
    p.add_argument("run")
    args = p.parse_args()
    api = Api()
    pilot = Pilot(api, args.run)
    if args.action == "inspect":
        for name in ["critical-s3", "default", TARGET]:
            obj = api.get("BackupTarget", name, LH)
            print(
                json.dumps(
                    {
                        "target": name,
                        "present": bool(obj),
                        "available": (obj or {}).get("status", {}).get("available"),
                    }
                )
            )
        credentials(api)
        print("Dedicated receiver Secret present and endpoint/CA fields validated")
    elif args.action == "pilot":
        pilot.run()
    else:
        pilot.cleanup()


if __name__ == "__main__":
    try:
        main()
    except PilotError as err:
        sys.exit(str(err))
