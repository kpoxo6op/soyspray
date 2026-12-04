"""Independent logical database feeds for the two remaining registered media-service SQL stores."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import common_points as core
import fileset
import small_shared as small

HERE = Path(__file__).resolve().parent
MIB = 1024**2
PROFILES = {
    "booklore": {
        "claim": "booklore-mariadb",
        "container": "mariadb",
        "source_node": "node-2",
        "uid": 1000,
        "source_image": "lscr.io/linuxserver/mariadb@sha256:336907b0ff5bf17b26e6e1aa4bfe39c0cfedc9c3b34e79e4bdec50a908273a56",
        "image": "lscr.io/linuxserver/mariadb@sha256:336907b0ff5bf17b26e6e1aa4bfe39c0cfedc9c3b34e79e4bdec50a908273a56",
        "fields": ("tables", "books", "metadata_rows", "users", "libraries"),
    },
    "dispatch": {
        "claim": "dispatcharr-data",
        "container": "dispatcharr",
        "source_node": "node-0",
        "uid": 26,
        "source_image": "ghcr.io/dispatcharr/dispatcharr@sha256:e764cd3fb3a4b14e0c96eeb830cce645b44ef0a2494838e21462c71dde5abeb4",
        "image": "ghcr.io/cloudnative-pg/postgresql@sha256:b1deeed2aa998b2f381e39c5cadb9ec06127708c8bd62965743af19abf21628f",
        "fields": ("linked_channels", "linked_streams", "linked_accounts", "http_sources"),
    },
}
LIMIT = 16 * MIB


def source(api, p):
    c = small.CLAIMS[p["claim"]]
    vol = c["source"]
    pvc = api.get("PersistentVolumeClaim", p["claim"], "media")
    pv = api.get("PersistentVolume", vol)
    lh = api.get("Volume", vol, "longhorn-system")
    fileset.need(
        pvc
        and pv
        and lh
        and pvc["metadata"]["uid"] == vol[4:]
        and pvc["spec"]["volumeName"] == vol
        and pvc["status"]["phase"] == "Bound"
        and pv["spec"]["claimRef"]["uid"] == vol[4:]
        and pv["spec"]["csi"]["driver"] == "driver.longhorn.io"
        and pv["spec"]["csi"]["volumeHandle"] == vol
        and lh["metadata"]["uid"] == c["volume_uid"]
        and lh["status"]["robustness"] == "healthy"
        and lh["spec"]["backupTargetName"] == "critical-s3"
        and lh["status"]["currentNodeID"] == p["source_node"],
        "Original database source identity changed",
    )
    rows = api.request("GET", "/api/v1/namespaces/media/pods")["items"]
    pods = [
        o
        for o in rows
        if o["spec"].get("nodeName") == p["source_node"]
        and o["status"]["phase"] == "Running"
        and not o["metadata"].get("deletionTimestamp")
        and any(
            v.get("persistentVolumeClaim", {}).get("claimName") == p["claim"]
            for v in o["spec"].get("volumes", [])
        )
        and any(
            s["name"] == p["container"] and s["ready"] and s["imageID"] == p["source_image"]
            for s in o["status"].get("containerStatuses", [])
        )
    ]
    fileset.need(len(pods) == 1, "Exactly one bound, ready pinned source is required")
    return pods[0]["metadata"]["name"], pods[0]["metadata"]["uid"]


def capture(api, tag, p):
    name, uid = source(api, p)
    script = (HERE / (tag + "-capture.sh")).read_text()
    with tempfile.TemporaryFile(dir="/dev/shm") as f:
        cp = subprocess.run(
            [
                *core.proof.KUBE,
                "-n",
                "media",
                "exec",
                name,
                "-c",
                p["container"],
                "--",
                "/bin/sh",
                "-ec",
                script,
            ],
            stdout=f,
            stderr=subprocess.DEVNULL,
            timeout=100,
        )
        fileset.need(
            cp.returncode == 0 and 0 < f.tell() <= LIMIT,
            "Read-only application dump failed or crossed size allowance",
        )
        f.seek(0)
        data = f.read(LIMIT + 1)
    fileset.need(source(api, p) == (name, uid), "Source changed during dump")
    return data


def restore(tag, p, data):
    uid = str(p["uid"])
    ref = p["image"].split("@sha256:")[1]
    inspect = subprocess.run(
        [
            "/usr/local/bin/nerdctl",
            "--namespace",
            "k8s.io",
            "image",
            "inspect",
            "--format",
            "{{json .RepoDigests}}",
            ref,
        ],
        capture_output=True,
        timeout=15,
    )
    fileset.need(
        inspect.returncode == 0 and p["image"] in json.loads(inspect.stdout),
        "Pinned restore image is unavailable",
    )
    available = re.search(r"(?m)^MemAvailable:\s+(\d+) kB$", Path("/proc/meminfo").read_text())
    fileset.need(
        available and int(available[1]) > 1536 * 1024, "Physical restore RAM is unavailable"
    )

    cmd = [
        "/usr/local/bin/nerdctl",
        "--namespace",
        "k8s.io",
        "run",
        "--rm",
        "--pull=never",
        "--network=none",
        "--read-only",
        "--user=" + uid + ":" + uid,
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--memory=650m",
        "--memory-swap=650m",
        "--pids-limit=160",
        "--ulimit",
        "core=0:0",
        "--log-driver=none",
        "--tmpfs",
        "/tmp:rw,size=40m,mode=1777,nosuid,nodev",
        "--tmpfs",
        "/scratch:rw,size=384m,uid=" + uid + ",gid=" + uid + ",mode=0700,nosuid,nodev",
        "--tmpfs",
        ("/config" if tag == "booklore" else "/var/lib/postgresql/data")
        + ":rw,size=4m,uid="
        + uid
        + ",gid="
        + uid
        + ",mode=0700,nosuid,nodev",
        "-e",
        "HOME=/scratch",
        "-e",
        "TMPDIR=/tmp",
        "-i",
        "--entrypoint",
        "/bin/sh",
        ref,
        "-ec",
        (HERE / (tag + "-restore.sh")).read_text(),
    ]
    cp = subprocess.run(cmd, input=data, capture_output=True, timeout=120)
    stage = re.findall(rb"(?m)^restore-stage=([a-z0-9-]{1,32})$", cp.stderr)
    where = stage[-1].decode() if stage else "startup"
    fileset.need(cp.returncode == 0, "Isolated " + tag + " restore failed at " + where)
    outputs = cp.stdout.strip().split(b"\t" if tag == "booklore" else b"|")
    fileset.need(
        len(outputs) == len(p["fields"]) and all(re.fullmatch(rb"[0-9]{1,12}", x) for x in outputs),
        "Invalid aggregate receipt",
    )
    values = dict(zip(p["fields"], map(int, outputs), strict=True))
    fileset.need(
        (values["tables"] > 0 and values["users"] > 0)
        if tag == "booklore"
        else all(values.values()),
        "Application schema or linked records are missing",
    )
    return values


def run(tag, action):
    p = PROFILES[tag]
    key = "sql-" + tag
    api = core.vault.Api()
    os.umask(0o077)
    fileset.need(
        len(Path("/proc/swaps").read_text().splitlines()) == 1
        and core.receiver.show("findmnt", "-rnT", "/dev/shm", "-o", "FSTYPE") == "tmpfs"
        and os.statvfs("/dev/shm").f_bavail * os.statvfs("/dev/shm").f_frsize > 768 * MIB,
        "Insufficient unswapped restore RAM",
    )
    with core.storage(small.LEAF, small.IDS) as tree:
        claim = small.CLAIMS[p["claim"]]
        core.publish_receipt(
            tree,
            "registry/" + key + ".json",
            {"pvc": claim["source"], "volume_uid": claim["volume_uid"], "image": p["source_image"]},
        )
        slots = small.dates(tree, key)
        now = int(time.time())
        day = core.moment(now).strftime("%Y%m%d")
        if action == "status":
            return {"source": tag, "points": len(slots), "first": slots[:1], "latest": slots[-1:]}
        receipt = "receipts/" + key + "/" + day + ".json"
        prior = tree.read(receipt, 4096)
        if prior:
            core.watch.lease(api, key, "source", core.moment(json.loads(prior)["capture"]))
            return {"source": tag, "existing_verified": True}
        fileset.need(
            len(slots) < 32
            and (
                not slots
                or (
                    core.moment(now).date() - core.datetime.strptime(slots[0], "%Y%m%d").date()
                ).days
                < 32
            ),
            "Qualification limit reached",
        )
        core.receiver.capacity(
            tree.fd,
            1536 * MIB + 48 * MIB,
            core.receiver.other_staging(),
            core.receiver.boys_forecast(),
        )
        fileset.need(
            core.archive.used(tree.fd) + 48 * MIB < 512 * MIB, "Shared repository limit reached"
        )
        small.repo(tree)
        tagkey = key + "-" + day
        intent = "intent/" + key + "/" + day + ".json"
        snap = small.existing(tree, key, day, filename="/database.dump")
        if not snap:
            data = capture(api, tag, p)
            marker = tree.read(intent, 2048)
            digest = hashlib.sha256(data).hexdigest()
            if marker:
                fileset.need(
                    json.loads(marker)["sha256"] == digest,
                    "Source advanced after interrupted admission",
                )
            else:
                core.publish_receipt(tree, intent, {"sha256": digest, "capture": now})
            small.cli(
                tree,
                [
                    "backup",
                    "--json",
                    "--host",
                    "node-0-small-apps",
                    "--tag",
                    tagkey,
                    "--stdin",
                    "--stdin-filename",
                    "database.dump",
                ],
                data=data,
                readonly=False,
            )
            del data
            snap = small.existing(tree, key, day, filename="/database.dump")
        fileset.need(snap, "Missing exact SQL snapshot")
        marker = json.loads(tree.read(intent, 2048))
        data = small.cli(tree, ["dump", snap["id"], "/database.dump"], limit=LIMIT)
        fileset.need(
            hashlib.sha256(data).hexdigest() == marker["sha256"], "Restored dump digest differs"
        )
        result = restore(tag, p, data)
        core.publish_receipt(
            tree,
            receipt,
            {
                "capture": marker["capture"],
                "checked": int(time.time()),
                "snapshot": snap["id"],
                "dump_bytes": len(data),
                **result,
            },
        )
        core.watch.lease(api, key, "source", core.moment(marker["capture"]))
        return {"source": tag, "dump_bytes": len(data), **result}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["capture", "status"])
    parser.add_argument("source", choices=PROFILES)
    a = parser.parse_args()
    try:
        print(json.dumps(run(a.source, a.action)))
    except Exception as e:
        safe = (
            str(e)
            if isinstance(
                e,
                (fileset.Refused, core.archive.Stop, core.receiver.Refused, core.vault.PilotError),
            )
            else type(e).__name__
        )
        print("Application SQL recovery stopped:", safe, file=sys.stderr)
        sys.exit(1)
