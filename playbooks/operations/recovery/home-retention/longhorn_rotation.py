"""Expire only the registered receiver-side Backup CR after verifying native restore receipts."""

import argparse
import fcntl
import hashlib
import importlib
import json
import re
import socket
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import policy

HOME = "seagate-home"
LH = "longhorn-system"
URL = "s3://longhorn-home@us-east-1/longhorn/"
DIR = Path("/opt/soyspray-durable-home-proof")
BOYS = Path("/opt/soyspray-boys-home-proof")


def stamp(text):
    return int(datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp())


def target(api):
    t = api.get("BackupTarget", HOME, LH)
    policy.need(
        t
        and t["spec"].get("backupTargetURL") == URL
        and t["spec"].get("credentialSecret") == "longhorn-home-s3-v2"
        and t["status"].get("available") is True,
        "Local target identity changed",
    )


def identity(b, source, shadow, selector, expected):
    m, s, spec = b["metadata"], b["status"], b["spec"]
    tags = s["labels"]
    policy.need(
        m["namespace"] == LH
        and not m.get("deletionTimestamp")
        and m["labels"].get("backup-target") == HOME
        and m["labels"].get("backup-volume") == shadow
        and all(m["labels"].get(k) == v for k, v in selector.items())
        and s.get("backupTargetName") == HOME
        and s.get("volumeName") == shadow
        and shadow != source
        and tags.get("soyspray-source") == source
        and all(tags.get(k) == v for k, v in expected.items())
        and all(
            spec.get("labels", {}).get(k) == v for k, v in tags.items() if k.startswith("soyspray-")
        )
        and re.fullmatch(r"[0-9a-f]{64}", tags["soyspray-sha256"])
        and re.fullmatch(r"[0-9]+", m["resourceVersion"])
        and spec.get("snapshotName") == m["name"]
        and spec.get("backupMode") == "incremental",
        "Unregistered native backup",
    )
    return m["name"]


class Native:
    def __init__(self, role):
        self.role = role
        sys.path.insert(0, str(BOYS if role == "boys" else DIR))
        self.p = importlib.import_module("pilot")
        self.api = self.p.Api()
        target(self.api)
        self.source_job = {
            "boys": "seagate-home-src",
            "mqtt": "seagate-mqtt-src",
            "jellyfin": "seagate-jf-src",
        }[role]
        self.selector = {"backup-target": HOME}
        if role == "boys":
            self.mod = importlib.import_module("steady")
            self.source = self.mod.SOURCE
            self.ns = "lh-home-boys-parallel"
            self.selector.update(self.mod.STREAM)
            claim = self.api.get("PersistentVolumeClaim", self.ns + "-shadow", self.ns)
            self.shadow = "pvc-" + claim["metadata"]["uid"]
            policy.need(claim["spec"]["volumeName"] == self.shadow, "Wrong stable receiver shadow")
        else:
            if role == "jellyfin":
                sys.path.insert(0, "/opt/soyspray-jellyfin-config-home")
            self.mod = importlib.import_module("mosquitto" if role == "mqtt" else "jellyfin")
            self.source = self.mod.C["source"]
            self.selector.update(self.mod.STREAM if role == "mqtt" else {self.mod.LABEL: "daily"})
        self.checked = {}

    def records(self):
        selector = ",".join(k + "=" + v for k, v in self.selector.items())
        path = self.p.path("Backup", LH)
        from urllib.parse import urlencode

        backups = self.api.request(
            "GET", path + "?" + urlencode({"labelSelector": selector, "limit": 1600})
        )
        policy.need(not backups["metadata"].get("continue"), "Registered inventory exceeds bound")
        records = []
        for b in backups["items"]:
            s, m = b.get("status", {}), b["metadata"]
            tags = s.get("labels", {})
            if (
                self.role == "boys"
                and not tags.get("soyspray-source-job")
                and s.get("state") == "Completed"
            ):
                # Migration anchors have their own immutable policy.
                continue
            if self.role == "boys":
                name = identity(
                    b,
                    self.source,
                    self.shadow,
                    self.selector,
                    {"soyspray-source-job": self.source_job},
                )
                pref = "backup-boys-local-"
                policy.need(re.fullmatch(pref + r"[a-f0-9]{16}", name), "Unrecognized Boys source")
                policy.need(self.p.complete(b, name, self.shadow), "Incomplete native Boys point")
                r = self.api.get("ConfigMap", "stored-" + name[len(pref) :], self.ns)
                policy.need(
                    r
                    and r.get("immutable")
                    and r["data"].get("backupUID") == m["uid"]
                    and r["data"].get("sourceJob") == self.source_job
                    and r["data"].get("captured") == tags["soyspray-source-time"]
                    and all(r["metadata"]["labels"].get(k) == v for k, v in self.mod.STREAM.items())
                    and r["metadata"]["labels"].get("soyspray.vip/pilot-namespace-uid")
                    == m["labels"]["soyspray.vip/pilot-namespace-uid"],
                    "Boys availability receipt differs",
                )
                captured = r["data"]["captured"]
            else:
                expected = {
                    "soyspray-source-job": self.source_job,
                    "soyspray-source-uid": self.mod.C["volume_uid"],
                }
                name = identity(b, self.source, tags["soyspray-clone"], self.selector, expected)
                token = hashlib.sha256(tags["soyspray-point-uid"].encode()).hexdigest()[:12]
                ns = "lh-home-" + ("mqtt-" if self.role == "mqtt" else "jf-") + token
                policy.need(
                    name == "backup-" + ns and self.p.complete(b, name, tags["soyspray-clone"]),
                    "Wrong temporary source clone",
                )
                uid = m["labels"].get("soyspray.vip/pilot-namespace-uid")
                namespace = self.api.get("Namespace", ns)
                policy.need(
                    namespace and namespace["metadata"]["uid"] == uid, "Namespace identity changed"
                )
                proof = "broker-verified" if self.role == "mqtt" else "jellyfin-xml"
                r = self.api.get("ConfigMap", proof, ns)
                fs = self.api.get("ConfigMap", "restored", ns)
                captured = tags["soyspray-captured"]
                policy.need(
                    r
                    and fs
                    and all(
                        x.get("immutable")
                        and x["data"].get("backup-uid") == m["uid"]
                        and x["metadata"]["labels"].get("soyspray.vip/pilot-namespace-uid") == uid
                        for x in (fs, r)
                    )
                    and r["data"].get("tree")
                    == tags["soyspray-sha256"]
                    == fs["data"].get("source-sha256", fs["data"].get("sha256"))
                    and r["data"].get("captured") == captured,
                    "Immutable application or filesystem receipt differs",
                )
            self.checked[name] = b
            records.append(
                policy.Point(name, stamp(captured), stamp(r["metadata"]["creationTimestamp"]))
            )
        return records

    def boundaries(self, points):
        # Each durable backup had its own full restored filesystem + application receipt.
        # Boys uses its stable incrementally archived shadow. Reopen both protected endpoints.
        if self.role == "boys":
            actor = self.mod.Stream(self.api)
            for p in points:
                actor.prove(self.checked[p.key])
        else:
            self.records()

    def expire(self, p):
        b = self.checked[p.key]
        target(self.api)
        self.api.remove(
            "Backup",
            p.key,
            LH,
            {**self.selector, "backup-volume": b["status"]["volumeName"]},
            checked=b,
        )
        for _ in range(36):
            live = self.api.get("Backup", p.key, LH)
            if not live:
                return
            policy.need(
                live["metadata"]["uid"] == b["metadata"]["uid"],
                "Replacement detected after retirement",
            )
            time.sleep(5)
        raise policy.Refused("Pending native retirement; dispatcher will reconcile normally")


def run(backend, mode, now):
    initial = backend.records()
    drop, reason = policy.select(initial, now, backend.role == "boys")
    report = {
        "source": backend.role,
        "registered": len(initial),
        "eligible": len(drop),
        "status": reason,
    }
    if mode == "apply" and drop:
        ends = policy.boundaries(initial, drop)
        backend.boundaries(ends)
        for p in drop:
            backend.expire(p)
        remaining = backend.records()
        policy.need(
            {p.key for p in remaining} == {p.key for p in initial} - {p.key for p in drop},
            "Native backup postcondition differs",
        )
        backend.boundaries(ends)
        report["expired"] = len(drop)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["plan", "apply"])
    parser.add_argument("role", choices=["mqtt", "boys", "jellyfin"])
    args = parser.parse_args()
    try:
        boys = args.role == "boys"
        policy.need(
            socket.gethostname().split(".")[0] == ("node-1" if boys else "node-0"),
            "Wrong native host",
        )
        lock = BOYS / "stream.lock" if boys else Path("/run/lock/soyspray-durable-small-home.lock")
        with lock.open("a") as guard:
            fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
            backend = Native(args.role)
            report = run(backend, args.mode, int(time.time()))
            if args.mode == "apply":
                import watch

                policy.need(
                    report["status"] not in ("recovery-age-gap", "missing-week"),
                    "Retention suspended on unhealthy source history",
                )
                now = datetime.now(timezone.utc)
                watch.lease(backend.api, args.role, "retention", now)
                if report["status"] in ("eligible", "policy-covered"):
                    watch.lease(backend.api, args.role, "retention-ready", now)
            print(json.dumps(report))
    except Exception as e:
        print(
            "Native rotation stopped:",
            str(e) if isinstance(e, policy.Refused) else type(e).__name__,
            file=sys.stderr,
        )
        sys.exit(1)
