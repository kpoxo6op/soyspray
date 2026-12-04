"""One source-pinned, serial filesystem proof per allowlisted daily volume."""

import argparse
import fcntl
import hashlib
import json
import re
import socket
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import urlencode

import capacity
from boys_operation import age, list_resources
from pilot import (
    IMAGE,
    LH,
    SECRET,
    TARGET,
    URL,
    Api,
    Pilot,
    PilotError,
    complete,
    credentials,
    matches,
    path,
    require,
    wait,
)
from scratch_identity import stable_identity

HERE = Path(__file__).resolve().parent
CLAIMS = json.loads((HERE / "claims.json").read_text())
HANDLES = {c["source"] for c in CLAIMS.values()}
GROUP = "recurring-job-group.longhorn.io/durable-small"
DAILY = "durable-small-daily"
TAG = "soyspray.vip/durable-source"
MIB = 1024**2
INDEPENDENT = {
    "mosquitto-data": "seagate-mqtt-src",
    "jellyfin-config-v2": "seagate-jf-src",
    "home-assistant-config": "seagate-ha-src",
}


def original(api, claim, *, independent=False):
    c = CLAIMS[claim]
    source, ns = c["source"], c["namespace"]
    require(not independent or claim in INDEPENDENT, "Unsupported independent source")
    vol = api.get("Volume", source, LH)
    pvc = api.get("PersistentVolumeClaim", claim, ns)
    pv = api.get("PersistentVolume", source)
    require(
        vol
        and pvc
        and pv
        and not any(o["metadata"].get("deletionTimestamp") for o in (vol, pvc, pv)),
        "Expected all original objects",
    )
    require(
        matches(
            {
                "metadata": {
                    "uid": c["volume_uid"],
                    "labels": {
                        (
                            "recurring-job-group.longhorn.io/" + INDEPENDENT[claim]
                            if independent
                            else GROUP
                        ): "enabled"
                    },
                },
                "spec": {
                    "size": str(c["mib"] * MIB),
                    **({} if independent else {"backupTargetName": "critical-s3"}),
                    "numberOfReplicas": 3,
                    "freezeFilesystemForSnapshot": "enabled",
                    "dataEngine": "v1",
                },
                "status": {"robustness": "healthy", "state": "attached"},
            },
            vol,
        )
        and (not independent or vol["spec"].get("backupTargetName") in ("critical-s3", TARGET)),
        "Production volume or policy differs",
    )
    require(
        matches(
            {
                "metadata": {"uid": source[4:]},
                "spec": {"volumeName": source},
                "status": {"phase": "Bound"},
            },
            pvc,
        )
        and matches(
            {
                "claimRef": {"name": claim, "namespace": ns, "uid": source[4:]},
                "csi": {"driver": "driver.longhorn.io", "volumeHandle": source},
                "volumeMode": "Filesystem",
            },
            pv["spec"],
        )
        and pv["spec"]["csi"].get("fsType", "ext4") == "ext4",
        "Production filesystem claim binding differs",
    )


def ready_point(obj, source, job=DAILY):
    return bool(
        obj
        and not obj["metadata"].get("deletionTimestamp")
        and matches(
            {
                "spec": {"volume": source},
                "status": {"readyToUse": True, "labels": {"RecurringJob": job}},
            },
            obj,
        )
        and (job == DAILY or obj["status"]["labels"].get("soyspray-home-source") == job)
        and not obj["status"].get("markRemoved")
    )


def target(api):
    t = api.get("BackupTarget", TARGET, LH)
    require(
        t
        and matches(
            {
                "spec": {"credentialSecret": SECRET, "backupTargetURL": URL},
                "status": {"available": True},
            },
            t,
        ),
        "Independent Longhorn receiver unavailable",
    )


def headroom(api):
    base = "/apis/longhorn.io/v1beta2/namespaces/longhorn-system/"
    pct = int(api.request("GET", base + "settings/storage-over-provisioning-percentage")["value"])
    minimum = int(
        api.request("GET", base + "settings/storage-minimal-available-percentage")["value"]
    )
    kubenodes = {
        n["metadata"]["name"]
        for n in api.request("GET", "/api/v1/nodes")["items"]
        if not n["spec"].get("unschedulable")
        and not n["metadata"].get("deletionTimestamp")
        and any(c["type"] == "Ready" and c["status"] == "True" for c in n["status"]["conditions"])
    }
    room = []
    for n in api.request("GET", base + "nodes")["items"]:
        spec = n["spec"]
        conditions = {c["type"]: c["status"] for c in n["status"]["conditions"]}
        if (
            n["metadata"]["name"] not in kubenodes
            or not spec["allowScheduling"]
            or spec.get("evictionRequested")
            or spec.get("tags")
            or n["metadata"].get("deletionTimestamp")
            or not matches({"Ready": "True", "Schedulable": "True"}, conditions)
        ):
            continue
        for name, d in spec["disks"].items():
            if (
                not d["allowScheduling"]
                or d.get("evictionRequested")
                or d.get("tags")
                or d["diskType"] != "filesystem"
            ):
                continue
            st = n["status"]["diskStatus"][name]
            if not matches(
                {"Ready": "True", "Schedulable": "True"},
                {c["type"]: c["status"] for c in st["conditions"]},
            ):
                continue
            total = st["storageMaximum"]
            room.append(
                min(
                    (total - d["storageReserved"]) * pct // 100 - st["storageScheduled"],
                    st["storageAvailable"] - total * minimum // 100,
                )
            )
    return max(room, default=0)


def space(api, c, write):
    size = c["mib"] * MIB
    require(headroom(api) >= size, "No eligible Longhorn disk fits one scratch volume")
    if write:
        space_for_receiver(api, c)


def mqtt_reservation(api):
    claim = CLAIMS["mosquitto-data"]
    ns = "lh-home-ds-" + claim["source"][4:12]
    marker = api.get("ConfigMap", "mosquitto-daily-enrollment", ns)
    if not marker:
        return 0
    require(
        marker.get("immutable")
        and matches(
            {"source": claim["source"], "source-uid": claim["volume_uid"], "maximum-points": "32"},
            marker.get("data", {}),
        ),
        "Invalid Mosquitto daily reservation",
    )
    if age(marker["metadata"]["creationTimestamp"]) > 32 * 86400:
        return 0
    backups = list_resources(
        api, "Backup", LH, "soyspray.vip/durable-stream=mosquitto-data,backup-target=" + TARGET
    )
    return max(0, 32 - len(backups)) * 174 * MIB


def space_for_receiver(api, c):
    size = c["mib"] * MIB
    projected = capacity.check(api)["projected_additional_bytes"]
    free = capacity.metric(api, "avail", capacity.LANE)
    maximum = capacity.metric(api, "size", capacity.LANE)
    # Extra 10% + 64 MiB allows metadata per fresh backup. Protect the Boys lane and Vaultwarden rehearsal.
    mqtt = mqtt_reservation(api) if c["source"] != CLAIMS["mosquitto-data"]["source"] else 0
    require(
        free >= maximum / 5 + projected + mqtt + 1280 * MIB + size * 1.10 + 64 * MIB,
        "Insufficient receiver space after existing reservations",
    )


def inspect(api, claim, job=DAILY):
    require(
        job == DAILY or job == INDEPENDENT.get(claim),
        "Unregistered recurring source",
    )
    if job == DAILY:
        original(api, claim)
    else:
        original(api, claim, independent=True)
    c = CLAIMS[claim]
    points = [
        p
        for p in list_resources(api, "Snapshot", LH, "longhornvolume=" + c["source"])
        if ready_point(p, c["source"], job)
    ]
    require(points, "No Ready durable-small-daily source snapshot")
    p = max(points, key=lambda o: o["status"]["creationTime"])
    stamp = p["status"]["creationTime"]
    require(0 <= age(stamp) <= 86400, "Existing daily point exceeds 24 hours")
    return {
        "source": c["source"],
        "source-uid": c["volume_uid"],
        "point": p["metadata"]["name"],
        "point-uid": p["metadata"]["uid"],
        "captured": stamp,
        "claim": claim,
        **({"source-job": job} if job != DAILY else {}),
    }


def reader_node(api, handle):
    """Keep best-effort scratch locality from requesting a second physical copy."""
    volume = api.get("Volume", handle, LH)
    require(
        handle not in HANDLES
        and volume
        and volume["spec"]["numberOfReplicas"] == 1
        and volume["spec"]["backupTargetName"] == TARGET,
        "Unrecognized scratch locality",
    )
    replicas = api.request(
        "GET",
        "/apis/longhorn.io/v1beta2/namespaces/longhorn-system/replicas?"
        + urlencode({"labelSelector": "longhornvolume=" + handle}),
    )["items"]
    placed = []
    for r in replicas:
        attrs, state = r["spec"], r["status"]
        require(
            attrs.get("volumeName") == handle
            and not r["metadata"].get("deletionTimestamp")
            and not attrs.get("evictionRequested")
            and not attrs.get("failedAt"),
            "Unstable scratch replica",
        )
        if attrs.get("nodeID") and attrs.get("diskID") and attrs.get("dataDirectoryName"):
            placed.append(attrs["nodeID"])
        else:
            require(
                state.get("currentState") == "stopped"
                and not state.get("started")
                and not state.get("starting")
                and not any(
                    attrs.get(k)
                    for k in (
                        "nodeID",
                        "diskID",
                        "diskPath",
                        "dataDirectoryName",
                        "healthyAt",
                        "lastHealthyAt",
                        "lastFailedAt",
                    )
                )
                and not any(
                    state.get(k) for k in ("ip", "storageIP", "port", "instanceManagerName")
                ),
                "Unexpected extra scratch replica",
            )
    require(len(placed) == 1, "Expected exactly one physical scratch replica for reader placement")
    return placed[0]


def settled_clone(api, clone):
    require(
        clone not in HANDLES and re.fullmatch(r"pvc-[0-9a-f-]{36}", clone),
        "Expect an isolated scratch clone",
    )
    deadline = time.monotonic() + 240
    previous = None
    previous_sample = since = 0
    while time.monotonic() < deadline:
        try:
            identity = stable_identity(api, clone)
        except KeyError:
            identity = None
        now = time.monotonic()
        if identity is None or identity != previous or now - previous_sample > 8:
            since = now
        if now < deadline and identity and now - since >= 20:
            return identity
        previous, previous_sample = identity, now
        time.sleep(3)
    raise PilotError("No continuously stable native scratch engine and singleton RW replica")


# Only this observed manager publishes the root-file probe for which time is normalized.
CSI_PUBLISHER = "longhornio/longhorn-manager@sha256:5b0bc1b88f0cda9b335f57a733df33e44da4138dd9a86f1d5a115e8ceed04a02"
LEGACY_PAYLOAD = "6895643cf738600786938a30e8db137a7006cf4bec16ca52defbd1fe75a15e77"


def publisher(api, node):
    pods = list_resources(api, "Pod", LH, "app=longhorn-csi-plugin")
    active = [
        pod
        for pod in pods
        if pod["spec"].get("nodeName") == node
        and not pod["metadata"].get("deletionTimestamp")
        and any(
            ref["kind"] == "DaemonSet"
            and ref["name"] == "longhorn-csi-plugin"
            and ref.get("controller")
            for ref in pod["metadata"].get("ownerReferences", [])
        )
    ]
    if len(active) != 1:
        return ""
    states = active[0].get("status", {}).get("containerStatuses", [])
    return (
        CSI_PUBLISHER
        if any(
            c["name"] == "longhorn-csi-plugin"
            and c["ready"]
            and c["imageID"].removeprefix("docker.io/") == CSI_PUBLISHER
            for c in states
        )
        else ""
    )


def comparison(source, observed, canonical_source=None):
    equivalent = canonical_source or source
    require(
        all(observed[k] == source[k] == equivalent[k] for k in ("bytes", "files", "entries")),
        "Recovered filesystem counts differ",
    )
    strict = source["sha256"] == observed["sha256"]
    csi = (
        equivalent.get("csi-publisher") == observed.get("csi-publisher") == CSI_PUBLISHER
        and re.fullmatch("[0-9a-f]{64}", equivalent.get("csi-sha256", "")) is not None
        and equivalent["csi-sha256"] == observed.get("csi-sha256")
    )
    require(strict or csi, "Recovered filesystem digest differs")
    return {
        "source-sha256": source["sha256"],
        "strict-match": str(strict).lower(),
        "csi-root-mtime-match": str(csi).lower(),
    }


def legacy_reader(pod, name, size):
    expected = reader_spec(name, size)
    worker = pod.get("spec", {}).get("initContainers", [{}])[0]
    command = worker.get("command", [])
    published = (LEGACY_PAYLOAD, "74423acec927bdf2457fcf2ea5efc4e46ea39a3f46e6b488e4e87ae7a9d959a2")
    if (
        len(command) != 6
        or command[:4] != ["python", "-I", "-B", "-c"]
        or command[5] != str(size)
        or hashlib.sha256(command[4].encode()).hexdigest() not in published
    ):
        return False
    expected["initContainers"][0]["command"] = command
    return matches(expected, pod["spec"])


def reader_spec(claim, size):
    security = {
        "readOnlyRootFilesystem": True,
        "allowPrivilegeEscalation": False,
        "capabilities": {"drop": ["ALL"], "add": ["DAC_READ_SEARCH"]},
    }
    return {
        "restartPolicy": "Never",
        "enableServiceLinks": False,
        "automountServiceAccountToken": False,
        "activeDeadlineSeconds": 7200,
        "securityContext": {"runAsUser": 0, "seccompProfile": {"type": "RuntimeDefault"}},
        "volumes": [
            {"name": "scratch", "persistentVolumeClaim": {"claimName": claim, "readOnly": True}}
        ],
        "containers": [
            {
                "name": "hold",
                "image": IMAGE,
                "command": ["sleep", "7100"],
                "securityContext": {
                    "runAsNonRoot": True,
                    "runAsUser": 65534,
                    "readOnlyRootFilesystem": True,
                    "allowPrivilegeEscalation": False,
                    "capabilities": {"drop": ["ALL"]},
                },
                "resources": {
                    "requests": {"cpu": "1m", "memory": "4Mi"},
                    "limits": {"cpu": "20m", "memory": "16Mi"},
                },
                "volumeMounts": [{"name": "scratch", "mountPath": "/data", "readOnly": True}],
            }
        ],
        "initContainers": [
            {
                "name": "digest",
                "image": IMAGE,
                "command": [
                    "python",
                    "-I",
                    "-B",
                    "-c",
                    (HERE / "payload.py").read_text(),
                    str(size),
                    *(
                        ["qbit-ipc"]
                        if claim in ("lh-home-ds-2e5d6ffd-clone", "lh-home-ds-2e5d6ffd-restore")
                        else []
                    ),
                ],
                "securityContext": security,
                "resources": {
                    "requests": {"cpu": "20m", "memory": "32Mi"},
                    "limits": {"cpu": "750m", "memory": "256Mi"},
                },
                "volumeMounts": [{"name": "scratch", "mountPath": "/data", "readOnly": True}],
            }
        ],
    }


class Durable(Pilot):
    def __init__(self, api, claim):
        self.claim = claim
        self.c = CLAIMS[claim]
        super().__init__(api, "ds-" + self.c["source"][4:12])
        self.labels[TAG] = claim

    def isolate(self):
        self.pin(self.object("Namespace", self.ns, ""))
        policy = self.object(
            "NetworkPolicy",
            self.ns,
            self.ns,
            spec={"podSelector": {}, "policyTypes": ["Ingress", "Egress"]},
        )
        policies = self.api.request("GET", path("NetworkPolicy", self.ns))["items"]
        require(
            not policy["spec"].get("ingress")
            and not policy["spec"].get("egress")
            and len(policies) == 1
            and policies[0]["metadata"]["uid"] == policy["metadata"]["uid"],
            "Network isolation differs",
        )

    def ticket(self, name, values=None):
        if values is not None:
            self.object("ConfigMap", name, self.ns, immutable=True, data=values)
        obj = self.api.get("ConfigMap", name, self.ns)
        if obj:
            require(
                obj.get("immutable") is True and matches(self.labels, obj["metadata"]["labels"]),
                "Foreign evidence record",
            )
            return obj["data"]
        return None

    def lineage(self, rec, require_point):
        require(
            rec
            and all(
                rec[k] == v
                for k, v in {
                    "source": self.c["source"],
                    "source-uid": self.c["volume_uid"],
                    "claim": self.claim,
                }.items()
            )
            and re.fullmatch(r"[a-z0-9-]{1,63}", rec["point"]),
            "Pinned source record differs",
        )
        if require_point:
            if rec.get("source-job") and rec["source-job"] == INDEPENDENT.get(self.claim):
                original(self.api, self.claim, independent=True)
            else:
                original(self.api, self.claim)
            p = self.api.get("Snapshot", rec["point"], LH)
            require(
                (
                    rec.get("source-job", DAILY) == DAILY
                    or rec.get("source-job") == INDEPENDENT.get(self.claim)
                    and self.claim in INDEPENDENT
                )
                and ready_point(p, rec["source"], rec.get("source-job", DAILY))
                and p["metadata"]["uid"] == rec["point-uid"]
                and p["status"]["creationTime"] == rec["captured"]
                and 0 <= age(rec["captured"]) <= 86400,
                "Pinned daily source changed or expired",
            )

    def serial(self):
        classes = self.api.request(
            "GET", path("StorageClass") + "?" + urlencode({"labelSelector": TAG})
        )["items"]
        require(
            all(matches(self.labels, o["metadata"]["labels"]) for o in classes),
            "Another durable proof holds scratch",
        )

    def storage_one(self, role, origin="", url=""):
        self.serial()
        name = self.ns + "-" + role
        if not self.api.get("PersistentVolumeClaim", name, self.ns):
            space(self.api, self.c, write=(role == "clone"))
        n = self.c["mib"]
        size = f"{n // 1024}Gi" if n % 1024 == 0 else f"{n}Mi"
        handle = self.storage(role, url, clone_from=origin, size=size)
        require(handle not in HANDLES, "Refusing to use a production volume as scratch")
        v = self.api.get("Volume", handle, LH)
        require(
            v
            and matches(
                {"spec": {"numberOfReplicas": 1, "size": str(n * MIB), "backupTargetName": TARGET}},
                v,
            ),
            "Unexpected native scratch size, replicas or target",
        )
        return handle

    def digest(self, role, handle):
        name = self.ns + "-" + role
        pvc = self.api.get("PersistentVolumeClaim", name, self.ns)
        require(
            pvc
            and matches(self.labels, pvc["metadata"]["labels"])
            and pvc["spec"]["volumeName"] == handle == "pvc-" + pvc["metadata"]["uid"]
            and handle not in HANDLES,
            "Invalid reader backing volume",
        )
        pods = self.api.request("GET", path("Pod", self.ns))["items"]
        require(
            all(
                o["metadata"]["name"] == name + "-hash"
                and matches(self.labels, o["metadata"]["labels"])
                for o in pods
            ),
            "Foreign pod in proof namespace",
        )
        node = reader_node(self.api, handle)
        spec = reader_spec(name, self.c["mib"] * MIB)
        for current in pods:
            older = legacy_reader(current, name, self.c["mib"] * MIB)
            require(older or matches(spec, current["spec"]), "Foreign source reader")
            if older or (current["spec"].get("nodeName") and current["spec"]["nodeName"] != node):
                self.api.remove("Pod", name + "-hash", self.ns, self.labels, checked=current)
                deadline = time.monotonic() + 120
                while self.api.get("Pod", name + "-hash", self.ns):
                    require(time.monotonic() < deadline, "Legacy scratch reader still releasing")
                    time.sleep(1)
        # Retain a previous verified holder already on the correct node. A new pod
        # uses the scheduler (including ordinary capacity and taint admission).
        existing = self.api.get("Pod", name + "-hash", self.ns)
        if not existing or existing["spec"].get("nodeSelector"):
            spec["nodeSelector"] = {"kubernetes.io/hostname": node}
        pod = self.object("Pod", name + "-hash", self.ns, spec=spec)

        effective = pod["spec"]
        require(
            len(effective.get("initContainers", [])) == 1
            and not effective.get("ephemeralContainers")
            and not any(
                effective.get(k)
                for k in ("hostNetwork", "hostPID", "hostIPC", "shareProcessNamespace")
            )
            and len(effective["containers"]) == 1
            and len(effective["volumes"]) == 1
            and all(
                not c["securityContext"].get("privileged")
                and not c.get("envFrom")
                and not c.get("env")
                for c in effective["initContainers"] + effective["containers"]
            ),
            "Admission changed the verification pod boundary",
        )

        def done(obj):
            require(
                obj["metadata"]["uid"] == pod["metadata"]["uid"]
                and obj.get("status", {}).get("phase") != "Failed",
                "Digest reader replaced or failed",
            )
            return obj.get("status", {}).get("phase") == "Running" and any(
                c["name"] == "hold" and c.get("ready")
                for c in obj["status"].get("containerStatuses", [])
            )

        p = wait(self.api, "Pod", name + "-hash", self.ns, done, seconds=1850)
        msg = p["status"]["initContainerStatuses"][0]["state"]["terminated"]
        require(msg["exitCode"] == 0 and len(msg["message"]) < 512, "Missing digest")
        stats = json.loads(msg["message"])
        require(
            set(stats) == {"sha256", "csi-sha256", "entries", "files", "bytes"}
            and re.fullmatch("[0-9a-f]{64}", stats["csi-sha256"])
            and re.fullmatch("[0-9a-f]{64}", stats["sha256"])
            and all(re.fullmatch("[0-9]+", stats[k]) for k in ("entries", "files", "bytes"))
            and int(stats["entries"]) > 0,
            "Invalid filesystem evidence",
        )
        stats["csi-publisher"] = publisher(self.api, p["spec"]["nodeName"])
        return stats

    def compare(self, tree, observed):
        replay = self.ticket("source-csi-replay-v2")
        if replay:
            rec, archive = self.ticket("source-point"), self.ticket("archive")
            require(
                replay["point-uid"] == rec["point-uid"]
                and replay["backup-uid"] == archive["uid"]
                and replay["source"] == self.c["source"]
                and replay["original-strict"] == tree["sha256"],
                "Different source replay",
            )
        return comparison(tree, observed, replay)

    def release(self, role, handle, origin="", url=""):
        name = self.ns + "-" + role
        require(
            re.fullmatch(r"pvc-[0-9a-f-]{36}", handle) and handle not in HANDLES,
            "Unsafe scratch cleanup handle",
        )
        pod = self.api.get("Pod", name + "-hash", self.ns)
        if pod:
            require(
                matches(self.labels, pod["metadata"]["labels"])
                and (
                    matches(reader_spec(name, self.c["mib"] * MIB), pod["spec"])
                    or legacy_reader(pod, name, self.c["mib"] * MIB)
                ),
                "Foreign verification pod",
            )
            self.api.remove("Pod", name + "-hash", self.ns, self.labels, checked=pod)
        pvc = self.api.get("PersistentVolumeClaim", name, self.ns)
        if pvc:
            require(
                matches(self.labels, pvc["metadata"]["labels"])
                and handle == "pvc-" + pvc["metadata"]["uid"] == pvc["spec"]["volumeName"],
                "Scratch PVC changed",
            )
            if not pvc["metadata"].get("deletionTimestamp"):
                require(self.volume(pvc, name, url) == handle, "Scratch volume binding changed")
                if origin:
                    v = self.api.get("Volume", handle, LH)
                    require(
                        matches({"spec": {"dataSource": origin, "cloneMode": "full-copy"}}, v),
                        "Wrong clone origin",
                    )
                self.api.remove("PersistentVolumeClaim", name, self.ns, self.labels, checked=pvc)
        self.wait_for_release(name, handle[4:], handle)
        self.api.remove("StorageClass", name, "", self.labels)

    def archive(self, rec, tree):
        labels = {**self.labels, "backup-target": TARGET, "backup-volume": tree["clone"]}
        intent = self.ticket("backup-intent")
        require(
            intent
            and intent["clone"] == tree["clone"]
            and intent["point"] == self.point
            and re.fullmatch(r"[0-9a-f]{32}", intent["attempt"]),
            "Missing or mismatched native backup intent",
        )
        labels_in_store = {
            "soyspray-" + k: v for k, v in {**rec, **tree, "attempt": intent["attempt"]}.items()
        }
        expected = {
            "metadata": {"labels": labels},
            "spec": {
                "snapshotName": self.point,
                "backupMode": "incremental",
                "labels": labels_in_store,
            },
        }
        current = self.api.get("Backup", self.point, LH)
        require(
            current
            and matches(expected, current)
            and not current["metadata"].get("deletionTimestamp"),
            "Native backup submission outcome unresolved or foreign; preserve the object and inspect",
        )
        pinned = self.ticket(
            "backup-object", {"uid": current["metadata"]["uid"], "attempt": intent["attempt"]}
        )

        def done(o):
            require(
                o["metadata"]["uid"] == pinned["uid"]
                and matches(expected, o)
                and not o["metadata"].get("deletionTimestamp"),
                "Native backup was replaced or changed",
            )
            return complete(o, self.point, tree["clone"])

        backup = wait(self.api, "Backup", self.point, LH, done, seconds=1800)
        require(
            matches(labels_in_store, backup["status"].get("labels", {})),
            "Native backup origin or digest differs",
        )
        archived = self.ticket(
            "archive", {"uid": backup["metadata"]["uid"], "url": backup["status"]["url"]}
        )
        return archived

    def run_proof(self, *, selected_point=None, verify_application=None):
        target(self.api)
        credentials(self.api)
        self.isolate()
        self.serial()
        rec = self.ticket("source-point")
        if not rec:
            space(self.api, self.c, write=True)
            rec = self.ticket("source-point", selected_point or inspect(self.api, self.claim))
        require(
            selected_point is None or selected_point == rec,
            "Selected point differs from immutable record",
        )
        self.lineage(rec, False)
        origin = "snap://" + rec["source"] + "/" + rec["point"]
        tree = self.ticket("source-tree")
        if not self.api.get("Backup", self.point, LH):
            require(
                not self.ticket("backup-intent")
                and not self.ticket("archive")
                and not self.ticket("restored"),
                "A prior native submission is unresolved; preserve scratch and inspect the dedicated local store",
            )
            self.lineage(rec, True)
            clone = self.storage_one("clone", origin=origin)

            def cloned(o):
                state = o.get("status", {}).get("cloneStatus", {})
                require(state.get("state") != "failed", "Native source clone failed")
                return matches(
                    {"state": "completed", "sourceVolume": rec["source"], "snapshot": rec["point"]},
                    state,
                )

            wait(self.api, "Volume", clone, LH, cloned, seconds=1200)
            self.lineage(rec, True)
            if tree:
                require(tree["clone"] == clone, "Pinned source clone replaced")
                self.compare(tree, self.digest("clone", clone))
            else:
                tree = self.ticket("source-tree", {**self.digest("clone", clone), "clone": clone})
            space_for_receiver(self.api, self.c)
            identity = settled_clone(self.api, clone)
            fingerprint = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
            self.ticket("clone-engine", {"clone": clone, "topology": fingerprint})
            snap = self.object(
                "Snapshot", self.point, LH, spec={"volume": clone, "createSnapshot": True}
            )
            wait(
                self.api,
                "Snapshot",
                self.point,
                LH,
                lambda o: (
                    o["metadata"]["uid"] == snap["metadata"]["uid"]
                    and o.get("status", {}).get("readyToUse")
                ),
            )
            require(
                stable_identity(self.api, clone) == identity,
                "Scratch replica changed while snapshot was taken",
            )
            intent = self.ticket(
                "backup-intent",
                {
                    "attempt": uuid.uuid4().hex,
                    "clone": clone,
                    "point": self.point,
                    "snapshot-uid": snap["metadata"]["uid"],
                    "topology": fingerprint,
                },
            )
            require(
                stable_identity(self.api, clone) == identity,
                "Scratch replica changed before native submission",
            )
            submitted = self.api.ensure(
                "Backup",
                self.point,
                LH,
                {**self.labels, "backup-target": TARGET, "backup-volume": clone},
                spec={
                    "snapshotName": self.point,
                    "backupMode": "incremental",
                    "labels": {
                        "soyspray-" + k: v
                        for k, v in {**rec, **tree, "attempt": intent["attempt"]}.items()
                    },
                },
            )
            self.ticket(
                "backup-object", {"uid": submitted["metadata"]["uid"], "attempt": intent["attempt"]}
            )
        require(tree and tree["clone"] not in HANDLES, "No source filesystem evidence")
        archived = self.archive(rec, tree)
        self.release("clone", tree["clone"], origin=origin)
        # A controller may have changed the Backup while releasing the clone.
        require(self.archive(rec, tree) == archived, "Local backup changed after scratch removal")
        url = archived["url"]
        verified = self.ticket("restored")
        if not verified:
            handle = self.storage_one("restore", url=url)
            require(handle != tree["clone"], "Reused clone as restored volume")

            def restored(o):
                st = o.get("status", {})
                require(st.get("robustness") != "faulted", "Restore faulted")
                return st.get("restoreInitiated") and st.get("restoreRequired") is False

            wait(self.api, "Volume", handle, LH, restored, seconds=1800)
            observed = self.digest("restore", handle)
            result = self.compare(tree, observed)
            if verify_application:
                verify_application(self, handle, archived, rec, tree)
            verified = self.ticket(
                "restored", {**observed, **result, "handle": handle, "backup-uid": archived["uid"]}
            )
        require(
            verified["backup-uid"] == archived["uid"]
            and verified["handle"] != tree["clone"]
            and self.compare(tree, verified)["source-sha256"] == tree["sha256"],
            "Verification receipt mismatch",
        )
        self.release("restore", verified["handle"], url=url)
        return {
            "status": "verified-filesystem",
            "claim": self.claim,
            "captured": rec["captured"],
            "backup_uid": archived["uid"],
            "files": int(tree["files"]),
            "bytes": int(tree["bytes"]),
            "application_verified": False,
            "strict_match": verified["sha256"] == tree["sha256"],
            "csi_root_mtime_match": verified.get("csi-root-mtime-match") == "true",
        }

    def recover_scratch(self):
        ns = self.api.get("Namespace", self.ns)
        require(ns, "Unknown proof namespace")
        self.pin(ns)
        rec = self.ticket("source-point")
        self.lineage(rec, False)
        for role in ("clone", "restore"):
            name = self.ns + "-" + role
            pvc = self.api.get("PersistentVolumeClaim", name, self.ns)
            sc = self.api.get("StorageClass", name)
            if pvc or sc:
                require(
                    sc and matches(self.labels, sc["metadata"]["labels"]), "Unowned storage class"
                )
                if role == "clone":
                    origin = "snap://" + rec["source"] + "/" + rec["point"]
                    tree = self.ticket("source-tree")
                    if tree:
                        # Restartable once a digest exists: leave this specific clone until its backup is durable.
                        self.archive(rec, tree)
                    pinned = tree["clone"] if tree else None
                    url = ""
                else:
                    tree = self.ticket("source-tree")
                    require(tree, "No archive lineage")
                    url = self.archive(rec, tree)["url"]
                    origin = ""
                    verified = self.ticket("restored")
                    pinned = verified["handle"] if verified else None
                if pvc:
                    handle = pvc.get("spec", {}).get("volumeName")
                    require(
                        handle and (not pinned or pinned == handle),
                        "Unbound or replaced scratch; inspect original UID",
                    )
                else:
                    require(pinned, "Terminating scratch lacks a pinned release record")
                    handle = pinned
                self.release(role, handle, origin=origin, url=url)


def check_installed_boys_policy(deployed_digest):
    require(
        getattr(capacity, "POINT_GROWTH_SCOPE", None) == "boys-native-v1",
        "Install the Boys-only growth policy before shared-lane imports",
    )
    expected = hashlib.sha256(Path(capacity.__file__).read_bytes()).hexdigest()
    require(
        deployed_digest == expected,
        "The active node-1 Boys operator must use the same approved capacity helper",
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=("inspect", "prove", "release-scratch"))
    p.add_argument("claim", choices=sorted(CLAIMS))
    p.add_argument("--deployed-boys-sha256", default="")
    args = p.parse_args()
    require(socket.gethostname().split(".")[0] == "node-0", "Use approved node-0 entry point")
    api = Api()
    if args.action == "inspect":
        record = inspect(api, args.claim)
        target(api)
        space(api, CLAIMS[args.claim], write=True)
        print(json.dumps(record))
        return
    if args.action == "prove":
        check_installed_boys_policy(args.deployed_boys_sha256)
    op = Durable(api, args.claim)
    with Path("/run/lock/soyspray-durable-small-home.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.action == "prove":
            print(json.dumps(op.run_proof()))
        else:
            op.recover_scratch()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit(str(exc) if isinstance(exc, PilotError) else type(exc).__name__)
