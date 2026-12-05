"""Own one cold source clone and a read-only node-0 attachment. Production objects never enter cleanup."""

from pathlib import Path

import operation as durable
import source_schedule as schedules

CLAIM = "home-assistant-config"
C = durable.CLAIMS[CLAIM]
JOB = "seagate-ha-src"
NS = "lh-home-ha-restic"
OWN = {"soyspray.vip/ha-restic": "source-clone"}
GIB = 1024**3


def authentik_healthy():
    db = schedules.get("clusters.postgresql.cnpg.io", "authentik-postgresql", "authentik")
    return (
        db["status"].get("readyInstances") == db["spec"]["instances"] == 3
        and db["status"].get("phase") == "Cluster in healthy state"
    )


def source_room(api):
    durable.original(api, CLAIM)
    v = api.get("Volume", C["source"], durable.LH)
    schedules.room((C["namespace"], CLAIM, C["source"][4:], 3), v)
    durable.space(api, C, False)
    if not authentik_healthy():
        node = next(
            x for x in schedules.items("nodes.longhorn.io") if x["metadata"]["name"] == "node-2"
        )
        over = int(
            schedules.get("settings.longhorn.io", "storage-over-provisioning-percentage")["value"]
        )
        room = [
            (s["storageMaximum"] - node["spec"]["disks"][k]["storageReserved"]) * over // 100
            - s["storageScheduled"]
            for k, s in node["status"]["diskStatus"].items()
            if node["spec"]["disks"][k]["allowScheduling"]
        ]
        durable.require(
            v["status"]["currentNodeID"] in ("node-0", "node-1") and max(room, default=0) < GIB,
            "Incident isolation no longer guaranteed",
        )
    return v


def ensure_namespace(api):
    api.ensure("Namespace", NS, "", OWN)
    api.ensure(
        "NetworkPolicy",
        "deny-all",
        NS,
        OWN,
        spec={"podSelector": {}, "policyTypes": ["Ingress", "Egress"]},
    )
    ps = api.request("GET", "/apis/networking.k8s.io/v1/namespaces/" + NS + "/networkpolicies")[
        "items"
    ]
    durable.require(
        len(ps) == 1 and not ps[0]["spec"].get("ingress") and not ps[0]["spec"].get("egress"),
        "Scratch isolation changed",
    )


def snapshot(api, rec):
    obj = api.get("Snapshot", rec["point"], durable.LH)
    durable.require(
        durable.ready_point(obj, C["source"], rec.get("source-job", durable.DAILY))
        and obj["metadata"]["uid"] == rec["point-uid"]
        and obj["status"]["creationTime"] == rec["captured"],
        "Native snapshot does not match recorded source",
    )
    return "snap://" + C["source"] + "/" + rec["point"]


def names(rec):
    uid = rec["point-uid"]
    durable.require(durable.re.fullmatch(r"[0-9a-f-]{36}", uid), "Invalid source point identity")
    short = uid.replace("-", "")[:16]
    return "ha-restic-" + short, {**OWN, "soyspray.vip/ha-source-point": uid}


def binding(api, pvc, name, labels, origin):
    durable.require(
        pvc
        and durable.matches(labels, pvc["metadata"]["labels"])
        and pvc["spec"]["storageClassName"] == name
        and pvc["spec"]["volumeName"] == "pvc-" + pvc["metadata"]["uid"]
        and pvc["spec"]["volumeName"] not in durable.HANDLES,
        "Unrecognized scratch claim",
    )
    h = pvc["spec"]["volumeName"]
    pv = api.get("PersistentVolume", h)
    v = api.get("Volume", h, durable.LH)
    durable.require(
        pv
        and v
        and durable.matches(
            {
                "claimRef": {"uid": pvc["metadata"]["uid"], "namespace": NS, "name": name},
                "csi": {"driver": "driver.longhorn.io", "volumeHandle": h},
                "storageClassName": name,
            },
            pv["spec"],
        )
        and durable.matches(
            {
                "spec": {
                    "numberOfReplicas": 1,
                    "backupTargetName": durable.TARGET,
                    "dataSource": origin,
                    "cloneMode": "full-copy",
                    "dataLocality": "disabled",
                    "size": str(GIB),
                }
            },
            v,
        ),
        "Scratch native lineage changed",
    )
    return h


def open_clone(api, rec):
    origin = snapshot(api, rec)
    name, labels = names(rec)
    api.ensure(
        "StorageClass",
        name,
        "",
        labels,
        provisioner="driver.longhorn.io",
        reclaimPolicy="Delete",
        volumeBindingMode="Immediate",
        parameters={
            "dataEngine": "v1",
            "fsType": "ext4",
            "numberOfReplicas": "1",
            "backupTargetName": durable.TARGET,
            "recurringJobSelector": "[]",
            "dataSource": origin,
            "cloneMode": "full-copy",
            "dataLocality": "disabled",
        },
    )
    api.ensure(
        "PersistentVolumeClaim",
        name,
        NS,
        labels,
        spec={
            "accessModes": ["ReadWriteOnce"],
            "volumeMode": "Filesystem",
            "storageClassName": name,
            "resources": {"requests": {"storage": "1Gi"}},
        },
    )
    pvc = durable.wait(
        api, "PersistentVolumeClaim", name, NS, lambda x: x["status"].get("phase") == "Bound", 140
    )
    h = binding(api, pvc, name, labels, origin)

    def cloned(v):
        state = v["status"].get("cloneStatus", {}).get("state", "")
        durable.require(state not in ("failed", "error"), "Native full-copy clone failed")
        return durable.matches(
            {"state": "completed", "sourceVolume": rec["source"], "snapshot": rec["point"]},
            v["status"].get("cloneStatus", {}),
        )

    durable.wait(api, "Volume", h, durable.LH, cloned, 600)
    replica_node = durable.reader_node(api, h)
    durable.require(
        replica_node in ("node-0", "node-1") or (replica_node == "node-2" and authentik_healthy()),
        "Clone landed on the affected database node",
    )
    spec = {
        "nodeSelector": {"kubernetes.io/hostname": "node-0"},
        "automountServiceAccountToken": False,
        "enableServiceLinks": False,
        "restartPolicy": "Never",
        "terminationGracePeriodSeconds": 1,
        "securityContext": {
            "runAsNonRoot": True,
            "runAsUser": 65534,
            "runAsGroup": 65534,
            "seccompProfile": {"type": "RuntimeDefault"},
        },
        "containers": [
            {
                "name": "hold",
                "image": durable.IMAGE,
                "imagePullPolicy": "IfNotPresent",
                "command": ["sleep", "infinity"],
                "resources": {
                    "requests": {"cpu": "1m", "memory": "4Mi"},
                    "limits": {"cpu": "20m", "memory": "16Mi"},
                },
                "securityContext": {
                    "allowPrivilegeEscalation": False,
                    "readOnlyRootFilesystem": True,
                    "capabilities": {"drop": ["ALL"]},
                },
                "volumeMounts": [{"name": "scratch", "mountPath": "/data", "readOnly": True}],
            }
        ],
        "volumes": [
            {"name": "scratch", "persistentVolumeClaim": {"claimName": name, "readOnly": True}}
        ],
    }
    api.ensure("Pod", name, NS, labels, spec=spec)
    pod = durable.wait(api, "Pod", name, NS, lambda x: x["status"].get("phase") == "Running", 180)
    durable.require(
        pod["spec"]["nodeName"] == "node-0" and durable.matches(spec, pod["spec"]),
        "Holder identity changed",
    )
    base = (
        Path("/var/lib/kubelet/pods")
        / pod["metadata"]["uid"]
        / "volumes/kubernetes.io~csi"
        / h
        / "mount"
    )
    return h, base


def release(api, rec):
    name, labels = names(rec)
    origin = "snap://" + C["source"] + "/" + rec["point"]
    pod = api.get("Pod", name, NS)
    if pod:
        durable.require(
            durable.matches(labels, pod["metadata"]["labels"])
            and pod["spec"]["volumes"]
            == [
                {"name": "scratch", "persistentVolumeClaim": {"claimName": name, "readOnly": True}}
            ],
            "Foreign holder",
        )
        api.remove("Pod", name, NS, labels, checked=pod)
    pvc = api.get("PersistentVolumeClaim", name, NS)
    if pvc:
        h = binding(api, pvc, name, labels, origin)
        if not pvc["metadata"].get("deletionTimestamp"):
            api.remove("PersistentVolumeClaim", name, NS, labels, checked=pvc)
        op = durable.Durable(api, CLAIM)
        op.ns = NS
        op.wait_for_release(name, h[4:], h)
    api.remove("StorageClass", name, "", labels)
