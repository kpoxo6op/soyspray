"""Poll native metadata; do no AWS reads. Publish one bounded local Boys point per source point."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import subprocess
from datetime import datetime
from itertools import pairwise

from capacity import check as check_capacity
from operation import HERE, SOURCE, Boys, age, inspect, list_resources, validate_record
from pilot import LH, TARGET, Api, complete, matches, require, wait

RECORD = "active-source-point"
STREAM = {"soyspray.vip/stream": "boys-parallel"}


class Stream(Boys):
    def __init__(self, api):
        super().__init__(api, "parallel")
        self.labels.update(STREAM)
        self.pin(self.object("Namespace", self.ns, ""))
        network = self.object(
            "NetworkPolicy",
            self.ns,
            self.ns,
            spec={"podSelector": {}, "policyTypes": ["Ingress", "Egress"]},
        )
        require(
            not network["spec"].get("ingress") and not network["spec"].get("egress"),
            "Untrusted isolation policy",
        )

    def backups(self):
        return list_resources(
            self.api, "Backup", LH, "soyspray.vip/stream=boys-parallel,backup-target=" + TARGET
        )

    def pack_pod(self, rec, token, clone, shadow):
        name = f"copy-{token}"
        source_role = f"c-{token}"
        restrictions = {
            "allowPrivilegeEscalation": False,
            "capabilities": {"drop": ["ALL"]},
            "readOnlyRootFilesystem": True,
        }
        resources = {
            "requests": {"cpu": "10m", "memory": "32Mi"},
            "limits": {"cpu": "500m", "memory": "96Mi"},
        }
        cmd = (
            (HERE / "archive.py").read_text()
            + "\nfrom pathlib import Path\nresult=pack(Path('/input'),Path('/shadow'),json.loads(os.environ['POINT']))\nPath('/dev/termination-log').write_text(json.dumps(result))"
        )
        common = {"image": rec["image"], "securityContext": restrictions, "resources": resources}
        pod = self.object(
            "Pod",
            name,
            self.ns,
            spec={
                "automountServiceAccountToken": False,
                "enableServiceLinks": False,
                "restartPolicy": "Never",
                "activeDeadlineSeconds": 1200,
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
                        "name": "input",
                        "persistentVolumeClaim": {
                            "claimName": self.ns + "-" + source_role,
                            "readOnly": True,
                        },
                    },
                    {"name": "shadow", "persistentVolumeClaim": {"claimName": self.ns + "-shadow"}},
                ],
                "initContainers": [
                    {
                        **common,
                        "name": "pack",
                        "command": ["python", "-c", cmd],
                        "env": [
                            {"name": "POINT", "value": json.dumps(rec, sort_keys=True)},
                            {"name": "BOUND_VOLUMES", "value": clone + "," + shadow},
                        ],
                        "volumeMounts": [
                            {"name": "input", "mountPath": "/input", "readOnly": True},
                            {"name": "shadow", "mountPath": "/shadow"},
                        ],
                    }
                ],
                "containers": [
                    {
                        **common,
                        "name": "hold",
                        "command": ["python", "-c", "import time;time.sleep(1150)"],
                    }
                ],
            },
        )

        def ready(obj):
            require(obj["metadata"]["uid"] == pod["metadata"]["uid"], "Packer was replaced")
            require(
                obj.get("status", {}).get("phase") not in ("Failed", "Succeeded"),
                "Pack failed or expired",
            )
            return obj.get("status", {}).get("phase") == "Running"

        pod = wait(self.api, "Pod", name, self.ns, ready)
        term = pod["status"]["initContainerStatuses"][0]["state"]["terminated"]
        require(term["exitCode"] == 0, "Packer failed")
        info = json.loads(term["message"])
        require(
            matches(rec, info) and re.fullmatch(r"[0-9a-f]{64}", info["sha256"]),
            "Packer attestation differs",
        )
        return info

    def cycle(self):
        active = self.api.get("ConfigMap", RECORD, self.ns)
        rec = active["data"] if active else inspect(self.api, stream=True)
        validate_record(rec)
        token = hashlib.sha256(rec["snapshotUID"].encode()).hexdigest()[:16]
        point = "backup-boys-local-" + token
        src = f"snap://{SOURCE}/{rec['snapshot']}"
        existing = self.api.get("Backup", point, LH)
        if existing and not active:
            require(
                matches(STREAM, existing["metadata"].get("labels", {}))
                and complete(existing, point, existing["metadata"]["labels"]["backup-volume"]),
                "Foreign or failed local point",
            )
            print(
                json.dumps(
                    {"result": "already-stored", "backup": point, "captured": rec["captured"]}
                )
            )
            return existing
        if not existing:
            window = self.object(
                "ConfigMap",
                "qualification-window",
                self.ns,
                immutable=True,
                data={"source": SOURCE, "windowDays": "32"},
            )
            require(
                age(window["metadata"]["creationTimestamp"]) <= 32 * 86400,
                "32-day qualification period ended; all backups preserved",
            )
            print(json.dumps(check_capacity(self.api)))
        active = self.object("ConfigMap", RECORD, self.ns, immutable=True, data=rec)
        shadow = self.storage("shadow", size="256Mi")
        role = "c-" + token
        if not existing:
            # A last, uploaded snapshot may remain attached until its successor exists.
            # Stop with native headroom if older transient snapshots are accumulating.
            snapshots = list_resources(self.api, "Snapshot", LH, "longhornvolume=" + shadow)
            limit = self.api.get("Volume", shadow, LH)["spec"]["snapshotMaxCount"]
            require(
                0 < len([s for s in snapshots if s["metadata"]["name"] != point]) + 1 < int(limit),
                "Transient snapshots approach the native shadow volume limit",
            )
            clone = self.storage(role, clone_from=src, size="256Mi")
            require(len({SOURCE, clone, shadow}) == 3, "Duplicate volume identities")

            def cloned(v):
                st = v.get("status", {}).get("cloneStatus", {})
                require(
                    st.get("state") != "failed",
                    "Selected frozen point no longer clones; inspect active source record",
                )
                return matches(
                    {"state": "completed", "sourceVolume": SOURCE, "snapshot": rec["snapshot"]}, st
                )

            wait(self.api, "Volume", clone, LH, cloned)
            info = self.pack_pod(rec, token, clone, shadow)
            self.object("Snapshot", point, LH, spec={"volume": shadow, "createSnapshot": True})
            wait(self.api, "Snapshot", point, LH, lambda o: o.get("status", {}).get("readyToUse"))
            existing = self.api.ensure(
                "Backup",
                point,
                LH,
                {**self.labels, "backup-volume": shadow, "backup-target": TARGET},
                spec={
                    "snapshotName": point,
                    "backupMode": "incremental",
                    "labels": {
                        "soyspray-source": SOURCE,
                        "soyspray-point": rec["snapshot"],
                        "soyspray-image": rec["image"],
                        "soyspray-source-time": rec["captured"],
                        "soyspray-source-job": rec.get("sourceJob", "critical-recent"),
                        "soyspray-sha256": info["sha256"],
                        "soyspray-clone": clone,
                    },
                },
            )
        require(
            matches(
                {**self.labels, "backup-volume": shadow, "backup-target": TARGET},
                existing["metadata"]["labels"],
            ),
            "Foreign local backup",
        )
        b = wait(self.api, "Backup", point, LH, lambda o: complete(o, point, shadow))
        labels = b["status"]["labels"]
        require(
            labels["soyspray-source"] == SOURCE and labels["soyspray-point"] == rec["snapshot"],
            "Wrong native archive",
        )
        # Server creationTimestamp conservatively bounds when the completed upload was observed.
        self.api.ensure(
            "ConfigMap",
            "stored-" + token,
            self.ns,
            {**self.labels, "soyspray.vip/evidence": "local-availability"},
            immutable=True,
            data={
                "backupUID": b["metadata"]["uid"],
                "captured": rec["captured"],
                "sourceJob": rec.get("sourceJob", "critical-recent"),
            },
        )
        self.api.remove("Pod", "copy-" + token, self.ns, self.labels)
        self.release(role, labels["soyspray-clone"], clone_source=src)
        snap = self.api.get("Snapshot", point, LH)
        if snap:
            require(
                matches(self.labels, snap["metadata"].get("labels", {}))
                and snap["spec"]["volume"] == shadow
                and shadow != SOURCE,
                "Refusing to release a non-shadow snapshot",
            )
            self.api.remove("Snapshot", point, LH, self.labels, checked=snap)
        self.api.remove("ConfigMap", RECORD, self.ns, self.labels, checked=active)
        print(
            json.dumps(
                {
                    "result": "stored",
                    "backup": point,
                    "source": SOURCE,
                    "captured": rec["captured"],
                    "shadow": shadow,
                }
            )
        )
        return b

    def prove(self, b):
        point = b["metadata"]["name"]
        labels = b["status"]["labels"]
        require(
            complete(b, point, b["status"]["volumeName"]) and labels["soyspray-source"] == SOURCE,
            "Not a completed Boys home point",
        )
        token = point.removeprefix("backup-boys-local-")
        require(
            re.fullmatch(r"[a-f0-9]{16}", token)
            and re.fullmatch(
                r"ghcr.io/kpoxo6op/boys@sha256:[a-f0-9]{64}", labels["soyspray-image"]
            ),
            "Unknown point or application image",
        )
        url = b["status"]["url"]
        role = "r-" + token
        restored = self.storage(role, url, size="256Mi")
        require(
            restored not in (SOURCE, b["status"]["volumeName"]),
            "Unsafe restored identity",
        )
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
        reader = self.reader(role, {"image": labels["soyspray-image"]}, restored)
        # Both plain and archived data are checked by the exact same app-level gate.
        body = (HERE / "payload.py").read_text()
        bundle = (
            "VERIFIER="
            + repr((HERE / "check_restore.py").read_text())
            + "\nARCHIVE="
            + repr((HERE / "archive.py").read_text())
            + "\n"
            + body
        )
        result = subprocess.run(
            [
                "kubectl",
                "--kubeconfig=/etc/kubernetes/admin.conf",
                "-n",
                self.ns,
                "exec",
                "-i",
                reader,
                "-c",
                "check",
                "--",
                "python",
                "-",
            ],
            input=bundle,
            text=True,
            capture_output=True,
            timeout=150,
        )
        require(result.returncode == 0, "Isolated application verification failed")
        info = json.loads(result.stdout)
        require(
            info["sha256"] == labels["soyspray-sha256"]
            and info["application_checked"]
            and info["point"] == labels["soyspray-point"]
            and info["captured"] == labels["soyspray-source-time"],
            "Restored archive differs from original frozen point",
        )
        receipt = self.object(
            "ConfigMap",
            "verified-" + token,
            self.ns,
            immutable=True,
            data={
                "backupUID": b["metadata"]["uid"],
                "source": SOURCE,
                "sha256": info["sha256"],
                "captured": info["captured"],
            },
        )
        self.api.remove("Pod", reader, self.ns, self.labels)
        self.release(role, restored, url=url)
        print(
            json.dumps(
                {
                    "result": "verified-application",
                    "receipt": receipt["metadata"]["name"],
                    "backup": point,
                    "captured": info["captured"],
                    "raw_files_sha256": info["sha256"],
                    "live_identity_checked": False,
                }
            )
        )

    def selected_source(self, backup):
        mode = self.api.get("ConfigMap", "independent-source-policy", self.ns)
        return (
            not mode
            or backup.get("status", {}).get("labels", {}).get("soyspray-source-job")
            == "seagate-home-src"
        )

    def gate(self):
        mode = self.api.get("ConfigMap", "independent-source-policy", self.ns)
        for b in self.backups():
            if (
                mode
                and b.get("status", {}).get("labels", {}).get("soyspray-source-job")
                != "seagate-home-src"
            ):
                continue
            stamp = b.get("status", {}).get("labels", {}).get("soyspray-source-time")
            if not stamp or not 0 <= age(stamp) <= 1800:
                continue
            token = b["metadata"]["name"].removeprefix("backup-boys-local-")
            receipt = self.api.get("ConfigMap", "verified-" + token, self.ns)
            if (
                receipt
                and matches(self.labels, receipt["metadata"].get("labels", {}))
                and receipt.get("immutable")
                and receipt["data"].get("backupUID") == b["metadata"]["uid"]
                and receipt["data"].get("sha256") == b["status"]["labels"].get("soyspray-sha256")
                and complete(b, b["metadata"]["name"], b["metadata"]["labels"]["backup-volume"])
            ):
                print("Verified fresh application point; bounded timer may start")
                return
        raise RuntimeError(
            "Require a <=30 minute application-verified stream point before timer activation"
        )


def coverage(api):
    captures = []
    for b in list_resources(api, "Backup", LH, "backup-target=" + TARGET):
        name = b["metadata"]["name"]
        status = b.get("status", {})
        tags = status.get("labels", {})
        if (
            not re.fullmatch(r"backup-boys-local-[a-f0-9]{16}", name)
            or tags.get("soyspray-source") != SOURCE
            or status.get("state") != "Completed"
        ):
            continue
        require(complete(b, name, status["volumeName"]), "Invalid indexed home point")
        stamp = tags["soyspray-source-time"]
        captures.append((stamp, name, b["metadata"]["uid"], tags["soyspray-sha256"]))
    captures.sort()
    if not captures:
        return {"completed": 0}
    oldest, newest = captures[0], captures[-1]
    times = [
        int(datetime.fromisoformat(entry[0].replace("Z", "+00:00")).timestamp())
        for entry in captures
    ]
    halves, days = {t // 1800 for t in times}, {t // 86400 for t in times}

    def verified(point):
        _, name, uid, digest = point
        r = api.get(
            "ConfigMap",
            "verified-" + name.removeprefix("backup-boys-local-"),
            "lh-home-boys-parallel",
        )
        return bool(
            r
            and r.get("immutable")
            and matches(STREAM, r["metadata"].get("labels", {}))
            and matches({"backupUID": uid, "source": SOURCE, "sha256": digest}, r["data"])
        )

    evidence = list_resources(
        api,
        "ConfigMap",
        "lh-home-boys-parallel",
        "soyspray.vip/evidence=local-availability,soyspray.vip/stream=boys-parallel",
    )
    by_uid = {c[2]: c[0] for c in captures}
    available = sorted(
        (r["metadata"]["creationTimestamp"], r["data"]["captured"])
        for r in evidence
        if r.get("immutable")
        and r.get("data", {}).get("sourceJob") == "seagate-home-src"
        and by_uid.get(r["data"].get("backupUID")) == r["data"].get("captured")
    )
    newest_capture = None
    worst_age = 0
    for observed, captured in available:
        if newest_capture is not None:
            worst_age = max(worst_age, age(newest_capture) - age(observed))
        newest_capture = max(newest_capture or captured, captured)
    if newest_capture:
        worst_age = max(worst_age, age(newest_capture))
    return {
        "independent_confirmed_points": len(available),
        "worst_independent_recovery_age_seconds": round(worst_age) if available else None,
        "independent_gap_at_least_one_hour": worst_age >= 3600 if available else None,
        "first_independent_observation": available[0][0] if available else None,
        "independent_observed_span_seconds": round(age(available[0][0]) - age(available[-1][0]))
        if available
        else 0,
        "independent_seven_day_rpo_baseline": bool(
            available
            and age(available[0][0]) - age(available[-1][0]) >= 7 * 86400
            and worst_age < 3600
        ),
        "completed": len(captures),
        "oldest": oldest[1],
        "newest": newest[1],
        "oldest_app_verified": verified(oldest),
        "newest_app_verified": verified(newest),
        "newest_source_age_seconds": round(age(newest[0])),
        "elapsed_seconds": times[-1] - times[0],
        "recent_48_consecutive_half_hours": set(range(max(halves) - 47, max(halves) + 1)) <= halves,
        "seven_days_consecutive_half_hours": set(range(max(halves) - 335, max(halves) + 1))
        <= halves,
        "thirty_consecutive_utc_dates": set(range(max(days) - 29, max(days) + 1)) <= days,
        "maximum_source_interval_seconds": max((y - x for x, y in pairwise(times)), default=0),
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["cycle", "prove", "gate", "restore", "status"])
    p.add_argument("--backup", default="")
    args = p.parse_args()
    if args.action == "status":
        print(json.dumps(coverage(Api())))
        return
    os.umask(0o077)
    # Root-only operator files on node-1. No assistant or cloud scheduler is involved.
    with (HERE / "stream.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        op = Stream(Api())
        if args.action == "gate":
            op.gate()
        elif args.action == "restore":
            require(
                re.fullmatch(r"backup-boys-local-[0-9a-f]{16}", args.backup),
                "Invalid restore point",
            )
            backup = op.api.get("Backup", args.backup, LH)
            require(
                backup
                and backup.get("status", {}).get("labels", {}).get("soyspray-source") == SOURCE,
                "Absent or foreign point",
            )
            op.prove(backup)
        else:
            b = op.cycle()
            if args.action == "prove":
                require(
                    op.selected_source(b),
                    "Earlier in-flight source completed; rerun for the independent point",
                )
                op.prove(b)


if __name__ == "__main__":
    main()
