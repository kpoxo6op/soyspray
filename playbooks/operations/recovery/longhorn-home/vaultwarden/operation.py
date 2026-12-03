"""Single real Vaultwarden Longhorn source, preserved local backup and isolated app proof."""

import argparse
import ast
import fcntl
import json
import re
import socket
import subprocess
import sys
from pathlib import Path

# The operator play installs these reviewed shared helpers beside this file.
import capacity
import retry
from boys_operation import Boys, age, list_resources, scratch_capacity
from pilot import (
    IMAGE,
    LH,
    SECRET,
    TARGET,
    UID_TAG,
    URL,
    Api,
    Pilot,
    PilotError,
    complete,
    matches,
    path,
    require,
    wait,
)

HERE = Path(__file__).resolve().parent
SOURCE = "pvc-036959a8-7e3d-4cad-bf8c-104441df722d"
SOURCE_UID = "d2c3c8e5-b64e-4a10-9e44-a97395782db3"
CLAIM = "vaultwarden-data"
GIB = 1024**3
UID = r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}"
APP_IMAGE = r"ghcr[.]io/dani-garcia/vaultwarden@sha256:[0-9a-f]{64}"


def target(api):
    obj = api.get("BackupTarget", TARGET, LH)
    require(
        obj
        and matches(
            {
                "spec": {"credentialSecret": SECRET, "backupTargetURL": URL},
                "status": {"available": True},
            },
            obj,
        ),
        "Local receiver unavailable",
    )


def budget(api):
    scratch_capacity(api, required=2 * GIB)
    forecast = capacity.check(api)["projected_additional_bytes"]
    free = capacity.metric(api, "avail", capacity.LANE)
    total = capacity.metric(api, "size", capacity.LANE)
    # The existing Boys rehearsal still owns its buffer and forecast on this lane.
    require(
        free >= total / 5 + 256 * 1024**2 + forecast + GIB, "Shared receiver headroom insufficient"
    )


def source(api):
    vol = api.get("Volume", SOURCE, LH)
    pvc = api.get("PersistentVolumeClaim", CLAIM, "vaultwarden")
    pv = api.get("PersistentVolume", SOURCE)
    require(
        vol
        and matches(
            {
                "metadata": {"uid": SOURCE_UID},
                "spec": {
                    "size": str(GIB),
                    "backupTargetName": "critical-s3",
                    "numberOfReplicas": 3,
                    "freezeFilesystemForSnapshot": "enabled",
                    "dataEngine": "v1",
                },
                "status": {"state": "attached", "robustness": "healthy"},
            },
            vol,
        ),
        "Production source differs",
    )
    require(
        pvc
        and pv
        and matches(
            {
                "metadata": {"uid": SOURCE[4:]},
                "spec": {"volumeName": SOURCE},
                "status": {"phase": "Bound"},
            },
            pvc,
        )
        and matches(
            {
                "claimRef": {"namespace": "vaultwarden", "name": CLAIM, "uid": SOURCE[4:]},
                "csi": {"driver": "driver.longhorn.io", "volumeHandle": SOURCE},
            },
            pv["spec"],
        ),
        "Production PVC/PV identity differs",
    )
    pods = list_resources(api, "Pod", "vaultwarden", "app.kubernetes.io/name=vaultwarden")
    images = []
    for pod in pods:
        if pod["metadata"].get("deletionTimestamp"):
            continue
        volumes = {
            v["name"]
            for v in pod["spec"]["volumes"]
            if v.get("persistentVolumeClaim", {}).get("claimName") == CLAIM
        }
        if not any(
            c["name"] == "vaultwarden"
            and any(
                m["name"] in volumes and m["mountPath"] == "/data"
                for m in c.get("volumeMounts", [])
            )
            for c in pod["spec"]["containers"]
        ):
            continue
        images.extend(
            c["imageID"]
            for c in pod["status"].get("containerStatuses", [])
            if c["name"] == "vaultwarden" and c.get("ready")
        )
    require(len(images) == 1 and re.fullmatch(APP_IMAGE, images[0]), "Ready source image differs")
    return images[0]


def ready_point(s):
    return (
        s
        and s["spec"]["volume"] == SOURCE
        and not s["metadata"].get("deletionTimestamp")
        and s.get("status", {}).get("readyToUse")
        and not s["status"].get("markRemoved")
        and s["status"].get("labels", {}).get("RecurringJob") == "critical-recent"
    )


def inspect(api):
    target(api)
    budget(api)
    image = source(api)
    points = [
        s for s in list_resources(api, "Snapshot", LH, "longhornvolume=" + SOURCE) if ready_point(s)
    ]
    require(points, "No frozen critical-recent point")
    s = max(points, key=lambda obj: obj["status"]["creationTime"])
    stamp = s["status"]["creationTime"]
    require(0 <= age(stamp) <= 1800, "Latest frozen point exceeds thirty minutes")
    return {
        "source": SOURCE,
        "source-uid": SOURCE_UID,
        "point": s["metadata"]["name"],
        "point-uid": s["metadata"]["uid"],
        "captured": stamp,
        "image": image,
    }


def valid_record(rec):
    require(
        rec["source"] == SOURCE
        and rec["source-uid"] == SOURCE_UID
        and re.fullmatch(UID, rec["point-uid"])
        and re.fullmatch(r"[a-z0-9-]{1,63}", rec["point"])
        and age(rec["captured"]) >= 0
        and re.fullmatch(APP_IMAGE, rec["image"]),
        "Invalid source record",
    )


def code_function(text, name):
    defs = [n for n in ast.parse(text).body if isinstance(n, ast.FunctionDef) and n.name == name]
    require(len(defs) == 1, "Maintained checker function unavailable")
    return ast.get_source_segment(text, defs[0])


def checker_program():
    # Execute the two actual functions unchanged; the full CLI additionally imports
    # credential and port-forward helpers, which this data-only check does not use.
    return "\n".join(
        [
            "import json,re,sqlite3",
            "from contextlib import closing",
            "from pathlib import Path",
            code_function((HERE / "restore_common.py").read_text(), "require"),
            code_function((HERE / "check_restore.py").read_text(), "check_data"),
            """try:
    r = check_data(Path('/data'))
    require(r['sqlite_integrity'] == 'ok' and r['foreign_keys'] == 'ok' and r['users'] > 0 and r['encrypted_records'] > 0, 'Empty or invalid vault')
    Path('/dev/termination-log').write_text(json.dumps({k:r[k] for k in ('users','encrypted_records','encrypted_attachments')}))
except Exception:
    raise SystemExit(2) from None
""",
        ]
    )


class Vault(Pilot):
    def __init__(self, api, run):
        require(re.fullmatch(r"[a-z][a-z0-9]{0,11}", run), "Invalid run name")
        super().__init__(api, "vw-" + run)
        self.labels["soyspray.vip/real-source"] = "vaultwarden"
        self.first = self.point
        self.snapshot = self.point

    def select_archive(self):
        key = self.record("second-attempt")
        if key:
            require(
                key.get("first") == self.first
                and key.get("name") == self.first + "-r2"
                and key.get("snapshot") in (self.first, self.first + "-r2"),
                "Invalid stored second attempt",
            )
            self.point, self.snapshot = key["name"], key["snapshot"]
        else:
            # An imported incomplete first archive can coexist with a completed second.
            primary = self.api.get("Backup", self.first, LH)
            if primary and primary.get("status", {}).get("state") == "Completed":
                return
            b = self.api.get("Backup", self.first + "-r2", LH)
            if b and b.get("status", {}).get("state") == "Completed":
                snap = b["status"].get("snapshotName")
                require(
                    snap in (self.first, self.first + "-r2"), "Unrecognized imported second archive"
                )
                self.point, self.snapshot = self.first + "-r2", snap

    def isolate(self):
        prior = self.labels.pop(UID_TAG, None)
        namespace = self.api.ensure("Namespace", self.ns, "", self.labels)
        require(prior in (None, namespace["metadata"]["uid"]), "Scratch namespace replaced")
        self.pin(namespace)
        policy = self.object(
            "NetworkPolicy",
            self.ns,
            self.ns,
            spec={"podSelector": {}, "policyTypes": ["Ingress", "Egress"]},
        )
        require(
            not policy["spec"].get("ingress") and not policy["spec"].get("egress"),
            "Isolation policy differs",
        )
        # NetworkPolicy grants are additive: require this policy alone in the owned namespace.
        all_policies = self.api.request("GET", path("NetworkPolicy", self.ns))["items"]
        require(
            len(all_policies) == 1
            and all_policies[0]["metadata"]["uid"] == policy["metadata"]["uid"],
            "Additional network grants in proof namespace",
        )

    def record(self, name, data=None):
        obj = self.api.get("ConfigMap", name, self.ns)
        if data is not None:
            obj = self.object("ConfigMap", name, self.ns, immutable=True, data=data)
        if obj:
            require(
                obj.get("immutable") is True and matches(self.labels, obj["metadata"]["labels"]),
                "Foreign proof receipt",
            )
            return obj["data"]
        return None

    def tree(self, role, handle):
        require(handle != SOURCE, "Refusing source mount")
        name = Boys.reader(self, role, {"image": IMAGE}, handle)
        result = subprocess.run(
            [
                "kubectl",
                "--kubeconfig=/etc/kubernetes/admin.conf",
                "-n",
                self.ns,
                "exec",
                "-i",
                name,
                "-c",
                "check",
                "--",
                "python",
                "-",
            ],
            input=(HERE / "payload.py").read_bytes(),
            capture_output=True,
            timeout=420,
        )
        require(result.returncode == 0, "Scratch filesystem verification failed")
        data = json.loads(result.stdout)
        require(
            re.fullmatch("[a-f0-9]{64}", data["tree"])
            and 0 < int(data["files"]) <= 100000
            and 0 < int(data["bytes"]) <= GIB,
            "Invalid tree evidence",
        )
        return data

    def capture(self):
        target(self.api)
        self.isolate()
        rec = self.record("source-point")
        if rec is None:
            rec = self.record("source-point", inspect(self.api))
        valid_record(rec)
        # Retry only a backup linked to the exact completed and recorded local clone.
        if self.api.get("Backup", self.point, LH):
            return self.restore()
        budget(self.api)
        require(source(self.api) == rec["image"], "Production source changed before clone")
        s = self.api.get("Snapshot", rec["point"], LH)
        require(
            ready_point(s)
            and s["metadata"]["uid"] == rec["point-uid"]
            and s["status"]["creationTime"] == rec["captured"],
            "Pinned source snapshot changed",
        )
        origin = "snap://" + SOURCE + "/" + rec["point"]
        clone = self.storage("clone", clone_from=origin)
        require(clone != SOURCE, "Clone resolved to production source")

        def cloned(obj):
            state = obj.get("status", {}).get("cloneStatus", {})
            require(state.get("state") != "failed", "Clone failed")
            return matches(
                {"state": "completed", "snapshot": rec["point"], "sourceVolume": SOURCE}, state
            )

        wait(self.api, "Volume", clone, LH, cloned)
        tree = self.tree("clone", clone)
        self.record("captured-tree", {**tree, "clone": clone})
        return self.submit(clone, rec, tree)

    def submit(self, clone, rec, tree):
        before = retry.settle(self.api, clone)
        snap = self.object(
            "Snapshot", self.snapshot, LH, spec={"volume": clone, "createSnapshot": True}
        )
        wait(
            self.api,
            "Snapshot",
            self.snapshot,
            LH,
            lambda o: (
                o["metadata"]["uid"] == snap["metadata"]["uid"]
                and o.get("status", {}).get("readyToUse")
            ),
        )
        require(
            retry.stable_identity(self.api, clone) == before,
            "Clone replica changed during snapshot",
        )
        self.api.ensure(
            "Backup",
            self.point,
            LH,
            {**self.labels, "backup-target": TARGET, "backup-volume": clone},
            spec={
                "snapshotName": self.snapshot,
                "backupMode": "incremental",
                "labels": {"soyspray-" + k: v for k, v in {**rec, **tree, "clone": clone}.items()},
            },
        )
        return self.restore()

    def resume(self):
        target(self.api)
        ns = self.api.get("Namespace", self.ns)
        require(ns, "Existing Vaultwarden proof namespace required")
        self.pin(ns)
        self.isolate()
        rec = self.record("source-point")
        tree = self.record("captured-tree")
        require(rec and tree, "Original capture receipts missing")
        valid_record(rec)
        name = self.ns + "-clone"
        pvc = self.api.get("PersistentVolumeClaim", name, self.ns)
        require(
            pvc
            and matches(self.labels, pvc["metadata"].get("labels", {}))
            and not pvc["metadata"].get("deletionTimestamp"),
            "Missing owned retained clone",
        )
        clone = self.volume(pvc, name, "")
        require(clone == tree["clone"] and clone != SOURCE, "Retained clone identity differs")
        v = self.api.get("Volume", clone, LH)
        require(
            matches(
                {
                    "spec": {
                        "dataSource": "snap://" + SOURCE + "/" + rec["point"],
                        "cloneMode": "full-copy",
                    },
                    "status": {
                        "cloneStatus": {
                            "snapshot": rec["point"],
                            "sourceVolume": SOURCE,
                            "state": "completed",
                        }
                    },
                },
                v,
            ),
            "Retained clone lineage differs",
        )
        self.select_archive()
        if self.point != self.first and self.api.get("Backup", self.point, LH):
            return self.restore()
        first = self.api.get("Backup", self.first, LH)
        require(first, "Missing original failed attempt")
        stable = retry.settle(self.api, clone)
        retry.failed_attempt(first, self.labels, self.first, clone, stable)
        # Only this read-only worker may be mounting the kept full-copy clone.
        mounts = [
            p
            for p in self.api.request("GET", path("Pod", self.ns))["items"]
            if any(
                v.get("persistentVolumeClaim", {}).get("claimName") == name
                for v in p["spec"].get("volumes", [])
            )
        ]
        require(
            len(mounts) == 1
            and mounts[0]["metadata"]["name"] == name + "-check"
            and matches(self.labels, mounts[0]["metadata"].get("labels", {}))
            and all(
                v["persistentVolumeClaim"].get("readOnly")
                for v in mounts[0]["spec"]["volumes"]
                if v.get("persistentVolumeClaim", {}).get("claimName") == name
            ),
            "Unexpected writer or attachment on retained clone",
        )
        observed = self.tree("clone", clone)
        require(
            all(tree.get(k) == v for k, v in observed.items()), "Retained clone contents changed"
        )
        retry.verify_partial(clone, self.first)
        budget(self.api)
        second = self.first + "-r2"
        retained = self.api.get("Snapshot", self.first, LH)
        if retained:
            require(
                matches(self.labels, retained["metadata"].get("labels", {}))
                and retained["spec"]["volume"] == clone
                and retained.get("status", {}).get("readyToUse")
                and not retained["status"].get("markRemoved")
                and not retained["metadata"].get("deletionTimestamp"),
                "An ambiguous former native snapshot still exists",
            )
        selection = {
            "first": self.first,
            "first-uid": first["metadata"]["uid"],
            "clone": clone,
            "name": second,
            "snapshot": self.first if retained else second,
            "tree": observed["tree"],
        }
        self.record("second-attempt", selection)
        self.point, self.snapshot = second, selection["snapshot"]
        require(retry.stable_identity(self.api, clone) == stable, "Clone replica changed again")
        return self.submit(clone, rec, observed)

    def archive(self, rec, expected, *, require_owner=True):
        clone = expected["clone"]
        require(
            re.fullmatch("pvc-" + UID, clone) and clone != SOURCE,
            "Unexpected archived clone identity",
        )
        b = wait(self.api, "Backup", self.point, LH, lambda o: complete(o, self.point, clone))
        require(
            (
                not require_owner
                or matches(
                    {**self.labels, "backup-target": TARGET, "backup-volume": clone},
                    b["metadata"].get("labels", {}),
                )
            )
            and b["status"].get("snapshotName") == self.snapshot
            and matches(
                {"soyspray-" + k: v for k, v in {**rec, **expected}.items()},
                b["status"].get("labels", {}),
            ),
            "Backup lineage or digest mismatched",
        )
        return b

    def restore(self):
        target(self.api)
        self.isolate()
        self.select_archive()
        rec = self.record("source-point")
        expected = self.record("captured-tree")
        if not (rec and expected):
            # A fresh control plane may have only the receiver's imported Backup.
            # Keep this path read-only toward its archive and original volume.
            b = self.api.get("Backup", self.point, LH)
            require(
                b
                and b.get("status", {}).get("volumeName")
                and complete(b, self.point, b["status"]["volumeName"]),
                "No complete local archive",
            )
            tags = b["status"].get("labels", {})
            rec = {
                k: tags.get("soyspray-" + k, "")
                for k in ("source", "source-uid", "point", "point-uid", "captured", "image")
            }
            expected = {
                k: tags.get("soyspray-" + k, "") for k in ("tree", "files", "bytes", "clone")
            }
            valid_record(rec)
            require(
                re.fullmatch("[a-f0-9]{64}", expected["tree"])
                and 0 < int(expected["files"]) <= 100000
                and 0 < int(expected["bytes"]) <= GIB,
                "Invalid archived evidence",
            )
            self.archive(rec, expected, require_owner=False)
            self.record("source-point", rec)
            self.record("captured-tree", expected)
        valid_record(rec)
        backup = self.archive(rec, expected, require_owner=False)
        if self.point == self.first:
            self.api.remove("Pod", self.ns + "-clone-check", self.ns, self.labels)
        name = self.ns + "-restore"
        if not self.api.get("PersistentVolumeClaim", name, self.ns):
            scratch_capacity(self.api, required=GIB)
        handle = self.storage("restore", backup["status"]["url"])
        require(handle not in (expected["clone"], SOURCE), "Restore identity collides with source")
        wait(
            self.api,
            "Volume",
            handle,
            LH,
            lambda o: (
                o.get("status", {}).get("restoreInitiated")
                and o["status"].get("restoreRequired") is False
            ),
            seconds=900,
        )
        ticket = "matched-" + handle
        receipt = {
            "handle": handle,
            "backup-uid": backup["metadata"]["uid"],
            "tree": expected["tree"],
        }
        if not self.record(ticket):
            observed = self.tree("restore", handle)
            require(
                all(expected[k] == v for k, v in observed.items()),
                "Restored tree differs from source",
            )
        self.record(ticket, receipt)
        self.api.remove("Pod", self.ns + "-restore-check", self.ns, self.labels)
        counts = self.application(rec["image"], handle)
        self.record("verified-" + handle, {**receipt, **{k: str(v) for k, v in counts.items()}})
        self.record(
            "qualified-" + backup["metadata"]["uid"],
            {"backup": self.point, "tree": expected["tree"]},
        )
        self.api.remove("Pod", self.ns + "-app", self.ns, self.labels)
        return {
            "status": "verified",
            "source": SOURCE,
            "captured": rec["captured"],
            "backup": self.point,
            "clone": expected["clone"],
            "restore": handle,
            "files": int(expected["files"]),
            "bytes": int(expected["bytes"]),
            **counts,
            "loopback_alive": True,
            "credential_or_attachment_decryption_checked": False,
        }

    def application(self, image, handle):
        name = self.ns + "-app"
        pod = self.object(
            "Pod",
            name,
            self.ns,
            spec=app_spec(image, self.ns + "-restore", handle, checker_program()),
        )

        def served(o):
            require(
                o["metadata"]["uid"] == pod["metadata"]["uid"]
                and o.get("status", {}).get("phase") != "Failed",
                "Isolated app failed",
            )
            status = o.get("status", {})
            for c in status.get("initContainerStatuses", []) + status.get("containerStatuses", []):
                term = c["state"].get("terminated")
                require(term is None or term["exitCode"] == 0, "Isolated checker or app failed")
            return any(
                c["name"] == "alive" and c["state"].get("terminated", {}).get("exitCode") == 0
                for c in status.get("containerStatuses", [])
            )

        pod = wait(self.api, "Pod", name, self.ns, served, seconds=360)
        check = next(c for c in pod["status"]["initContainerStatuses"] if c["name"] == "check")
        counts = json.loads(check["state"]["terminated"]["message"])
        require(
            set(counts) == {"users", "encrypted_records", "encrypted_attachments"}
            and all(type(v) is int and v >= 0 for v in counts.values())
            and counts["users"] > 0
            and counts["encrypted_records"] > 0,
            "Application evidence incomplete",
        )
        return counts

    def cleanup_owned(self):
        namespace = self.api.get("Namespace", self.ns)
        require(namespace, "Unknown proof namespace")
        self.pin(namespace)
        self.select_archive()
        rec = self.record("source-point")
        tree = self.record("captured-tree")
        require(rec and tree, "No completed capture")
        valid_record(rec)
        backup = self.archive(rec, tree, require_owner=False)
        require(
            self.record("qualified-" + backup["metadata"]["uid"])
            == {"backup": self.point, "tree": tree["tree"]},
            "No successful application proof for this archive",
        )
        for role in ("restore", "clone"):
            name = self.ns + "-" + role
            pvc = self.api.get("PersistentVolumeClaim", name, self.ns)
            pending = "releasing-" + role
            release = self.record(pending)
            sc = self.api.get("StorageClass", name)
            if not pvc and not release:
                require(not sc, "Partial cleanup needs ownership evidence")
                continue
            if pvc and not pvc["metadata"].get("deletionTimestamp"):
                handle = pvc["spec"]["volumeName"]
                require(
                    handle != SOURCE
                    and handle == "pvc-" + pvc["metadata"]["uid"]
                    and matches(self.labels, pvc["metadata"]["labels"]),
                    "Unexpected scratch identity",
                )
                url = backup["status"]["url"] if role == "restore" else ""
                require(
                    sc
                    and matches(self.labels, sc["metadata"]["labels"])
                    and self.volume(pvc, name, url) == handle,
                    "Scratch binding changed",
                )
                if role == "clone":
                    v = self.api.get("Volume", handle, LH)
                    require(
                        handle == tree["clone"]
                        and v["spec"].get("dataSource") == "snap://" + SOURCE + "/" + rec["point"]
                        and v["spec"].get("cloneMode") == "full-copy",
                        "Wrong clone",
                    )
                else:
                    require(
                        handle != tree["clone"] and self.record("verified-" + handle),
                        "No verified restored application",
                    )
                release = self.record(
                    pending,
                    {
                        "handle": handle,
                        "pvc": pvc["metadata"]["uid"],
                        "class": sc["metadata"]["uid"],
                        "backup": backup["metadata"]["uid"],
                    },
                )
            require(
                release
                and release["backup"] == backup["metadata"]["uid"]
                and re.fullmatch(UID, release["pvc"])
                and release["handle"] == "pvc-" + release["pvc"]
                and release["handle"] != SOURCE
                and (not pvc or release["pvc"] == pvc["metadata"]["uid"])
                and (not sc or release["class"] == sc["metadata"]["uid"]),
                "Scratch release owner changed",
            )
            self.api.remove("Pod", name + "-check", self.ns, self.labels)
            if role == "restore":
                self.api.remove("Pod", self.ns + "-app", self.ns, self.labels)
            if pvc and not pvc["metadata"].get("deletionTimestamp"):
                self.api.remove("PersistentVolumeClaim", name, self.ns, self.labels, checked=pvc)
            self.wait_for_release(name, release["pvc"], release["handle"])
            if sc:
                self.api.remove("StorageClass", name, "", self.labels, checked=sc)
            self.api.remove("ConfigMap", pending, self.ns, self.labels)


def app_spec(image, claim, handle, program):
    require(
        re.fullmatch(APP_IMAGE, image)
        and claim.startswith("lh-home-vw-")
        and claim.endswith("-restore")
        and re.fullmatch("pvc-" + UID, handle)
        and handle != SOURCE,
        "Wrong application restore identity",
    )
    security = {
        "readOnlyRootFilesystem": True,
        "allowPrivilegeEscalation": False,
        "capabilities": {"drop": ["ALL"]},
    }
    volumes = [
        {"name": "data", "persistentVolumeClaim": {"claimName": claim}},
        {"name": "tmp", "emptyDir": {"sizeLimit": "16Mi"}},
    ]
    mounts = [{"name": "data", "mountPath": "/data"}, {"name": "tmp", "mountPath": "/tmp"}]

    def worker(name, pinned, command):
        return {
            "name": name,
            "image": pinned,
            "command": command,
            "securityContext": security,
            "resources": {
                "requests": {"cpu": "10m", "memory": "32Mi"},
                "limits": {"cpu": "500m", "memory": "256Mi"},
            },
        }

    check = worker("check", IMAGE, ["python", "-I", "-B", "-c", program])
    check["volumeMounts"] = mounts
    server = worker("vaultwarden", image, ["/bin/sh", "-ec", "exec /vaultwarden >/dev/null 2>&1"])
    server["volumeMounts"] = mounts
    server["env"] = [
        {"name": k, "value": v}
        for k, v in {
            "ROCKET_ADDRESS": "127.0.0.1",
            "ROCKET_PORT": "8080",
            "DOMAIN": "http://localhost:8080",
            "SIGNUPS_ALLOWED": "false",
            "INVITATIONS_ALLOWED": "false",
            "PUSH_ENABLED": "false",
            "RESTORE_VOLUME_HANDLE": handle,
        }.items()
    ]
    probe = worker(
        "alive",
        IMAGE,
        [
            "python",
            "-I",
            "-B",
            "-c",
            """import time,urllib.request
client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
for _ in range(120):
    try:
        with client.open('http://127.0.0.1:8080/alive', timeout=2) as r:
            if r.status==200: break
    except OSError: pass
    time.sleep(1)
else: raise SystemExit(1)
""",
        ],
    )
    return {
        "enableServiceLinks": False,
        "automountServiceAccountToken": False,
        "restartPolicy": "Never",
        "activeDeadlineSeconds": 420,
        "securityContext": {
            "runAsNonRoot": True,
            "runAsUser": 1000,
            "runAsGroup": 1000,
            "seccompProfile": {"type": "RuntimeDefault"},
        },
        "volumes": volumes,
        "initContainers": [check],
        "containers": [server, probe],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("inspect", "prove", "resume", "restore", "cleanup"))
    parser.add_argument("run")
    args = parser.parse_args()
    require(socket.gethostname().split(".")[0] == "node-0", "Run through the node-0 operation")
    api = Api()
    op = Vault(api, args.run)
    if args.action == "inspect":
        print(json.dumps(inspect(api)))
        return
    with Path("/run/lock/soyspray-vaultwarden-home.lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.action == "cleanup":
            op.cleanup_owned()
        else:
            operations = {"prove": op.capture, "restore": op.restore, "resume": op.resume}
            print(json.dumps(operations[args.action]()))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        sys.exit(str(error) if isinstance(error, PilotError) else type(error).__name__)
