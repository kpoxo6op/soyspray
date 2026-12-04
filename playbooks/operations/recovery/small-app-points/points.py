"""Daily direct captures of six small node-0 PVCs, independent of the production Longhorn target."""

import argparse
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import checks
import common_points as core
import fileset

HERE = Path(__file__).resolve().parent
CLAIMS = json.loads((HERE / "claims.json").read_text())
APPS = {
    "booklore-config": "booklore",
    "booklore-data": "booklore",
    "lazylibrarian-books": "lazylibrarian",
    "lazylibrarian-config": "lazylibrarian",
    "qbittorrent-config": "qbittorrent",
    "zigbee2mqtt-data": "zigbee2mqtt",
}
LABELS = {
    "booklore-config": "bl-cfg",
    "booklore-data": "bl-data",
    "lazylibrarian-config": "ll-cfg",
    "lazylibrarian-books": "ll-books",
    "qbittorrent-config": "qbt",
    "zigbee2mqtt-data": "zigbee",
}
DIGEST = "docker.io/restic/restic@sha256:39d9072fb5651c80d75c7a811612eb60b4c06b32ffe87c2e9f3c7222e1797e76"
LEAF = ".soyspray-small-app-restic-v1"
IDS = {k: {j: CLAIMS[k][j] for j in ("source", "volume_uid")} for k in sorted(APPS)}
MIB = 1024**2


def identity(api, claim):
    c = CLAIMS[claim]
    ns, handle = c["namespace"], c["source"]
    pvc = api.get("PersistentVolumeClaim", claim, ns)
    pv = api.get("PersistentVolume", handle)
    vol = api.get("Volume", handle, "longhorn-system")
    fileset.need(
        pvc
        and pv
        and vol
        and pvc["metadata"]["uid"] == handle[4:]
        and pvc["spec"]["volumeName"] == handle
        and pvc["status"]["phase"] == "Bound"
        and pv["spec"]["claimRef"]["uid"] == handle[4:]
        and pv["spec"]["csi"]["driver"] == "driver.longhorn.io"
        and pv["spec"]["csi"]["volumeHandle"] == handle
        and vol["metadata"]["uid"] == c["volume_uid"]
        and vol["spec"]["backupTargetName"] == "critical-s3"
        and vol["status"]["robustness"] == "healthy"
        and vol["status"]["currentNodeID"] == "node-0",
        "Registered source PVC, node or original route changed",
    )
    rows = api.request("GET", "/api/v1/namespaces/" + ns + "/pods")["items"]
    live = [
        p
        for p in rows
        if p["spec"].get("nodeName") == "node-0"
        and not p["metadata"].get("deletionTimestamp")
        and any(
            v.get("persistentVolumeClaim", {}).get("claimName") == claim
            for v in p["spec"].get("volumes", [])
        )
        and any(
            cs["name"] == APPS[claim] and cs["ready"]
            for cs in p["status"].get("containerStatuses", [])
        )
    ]
    fileset.need(len(live) == 1, "Ambiguous ready owner pod")
    uid = live[0]["metadata"]["uid"]
    fileset.need(
        re.fullmatch(r"[a-f0-9-]{36}", uid) and live[0]["status"]["phase"] == "Running",
        "Invalid pod",
    )
    return uid


@contextmanager
def root(api, claim):
    uid = identity(api, claim)
    handle = CLAIMS[claim]["source"]
    p = Path("/var/lib/kubelet/pods") / uid / "volumes/kubernetes.io~csi" / handle / "mount"
    fields = core.receiver.show("findmnt", "-rnM", p, "-o", "SOURCE,FSTYPE,FSROOT,MAJ:MIN").split()
    fileset.need(
        len(fields) == 4 and fields[:3] == ["/dev/longhorn/" + handle, "ext4", "/"],
        "Wrong mounted source filesystem",
    )
    fd = os.open(p, fileset.DIR)
    try:
        fileset.need(
            core.receiver.devno(os.fstat(fd).st_dev) == fields[3]
            and os.stat(fields[0]).st_rdev == os.fstat(fd).st_dev,
            "Source device changed",
        )
        yield fd
        fileset.need(
            identity(api, claim) == uid and p.stat().st_dev == os.fstat(fd).st_dev,
            "Pod or mount changed during capture",
        )
    finally:
        os.close(fd)


def cli(tree, args, *, data=None, readonly=True, limit=65536):
    directory = core.receiver.MOUNT / LEAF
    fileset.need(
        directory.stat().st_dev == os.fstat(tree.fd).st_dev
        and directory.stat().st_ino == os.fstat(tree.fd).st_ino,
        "Guarded directory changed",
    )
    ctx = "ro" if readonly else "rw"
    cmd = [
        "/usr/local/bin/nerdctl",
        "--namespace",
        "k8s.io",
        "run",
        "--rm",
        "--pull=never",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--memory=384m",
        "--memory-swap=384m",
        "--pids-limit=128",
        "--ulimit",
        "core=0:0",
        "--log-driver=none",
        "--tmpfs",
        "/tmp:rw,size=64m,nosuid,nodev,noexec",
        "-v",
        f"{directory}/repo:/repo:{ctx}",
        "-v",
        f"{directory}/access:/key:ro",
    ]
    if data is not None:
        cmd.append("-i")
    cmd.extend([DIGEST, "--no-cache", "--password-file", "/key", "--repo", "/repo"])
    if readonly:
        cmd.append("--no-lock")
    cmd.extend(args)
    with tempfile.TemporaryFile(dir="/dev/shm") as out:
        proc = subprocess.run(cmd, input=data, stdout=out, stderr=subprocess.DEVNULL, timeout=100)
        fileset.need(proc.returncode == 0 and out.tell() <= limit, "Restic " + args[0] + " failed")
        out.seek(0)
        return out.read(limit + 1)


def repo(tree):
    if not tree.read("access", 256):
        fileset.need(
            "repo" not in os.listdir(tree.fd),
            "Unrecognized repository without its recovery credential",
        )
        tree.publish("access", secrets.token_urlsafe(48).encode())
    try:
        os.mkdir("repo", 0o700, dir_fd=tree.fd)
        os.fsync(tree.fd)
    except FileExistsError:
        pass
    with core.receiver.fd_open("repo", core.receiver.DIR, tree.fd) as fd:
        tree.check(fd, True)
        if not os.listdir(fd):
            cli(tree, ["init", "--repository-version", "2"], readonly=False)
        fileset.need("config" in os.listdir(fd), "Incomplete repository initialization")


def existing(tree, claim, day, *, filename="/point.tar"):
    tag = claim + "-" + day
    rows = json.loads(
        cli(tree, ["snapshots", "--json", "--tag", tag, "--host", "node-0-small-apps"])
    )
    fileset.need(len(rows) <= 1, "Multiple snapshots for fixed daily tag")
    if not rows:
        return None
    row = rows[0]
    fileset.need(
        row["paths"] == [filename]
        and row["tags"] == [tag]
        and re.fullmatch("[0-9a-f]{64}", row["id"]),
        "Unexpected snapshot registration",
    )
    return row


def dates(tree, claim):
    try:
        with (
            core.receiver.fd_open("receipts", core.receiver.DIR, tree.fd) as parent,
            core.receiver.fd_open(claim, core.receiver.DIR, parent) as fd,
        ):
            names = os.listdir(fd)
    except FileNotFoundError:
        return []
    fileset.need(
        len(names) <= 32 and all(re.fullmatch(r"[0-9]{8}\.json", n) for n in names),
        "Unknown source receipt",
    )
    return sorted(n[:8] for n in names)


def run(action, claim):
    os.umask(0o077)
    fileset.need(
        claim in APPS
        and len(Path("/proc/swaps").read_text().splitlines()) == 1
        and core.receiver.show("findmnt", "-rnT", "/dev/shm", "-o", "FSTYPE") == "tmpfs"
        and os.statvfs("/dev/shm").f_bavail * os.statvfs("/dev/shm").f_frsize >= 160 * MIB,
        "Private RAM unavailable",
    )
    api = core.vault.Api()
    with core.storage(LEAF, IDS) as tree:
        slots = dates(tree, claim)
        now = int(time.time())
        day = core.moment(now).strftime("%Y%m%d")
        if action == "status":
            return {"source": claim, "dates": len(slots), "first": slots[:1], "latest": slots[-1:]}
        receipt_key = "receipts/" + claim + "/" + day + ".json"
        prior = tree.read(receipt_key, 4096)
        if prior:
            r = json.loads(prior)
            core.watch.lease(api, LABELS[claim], "source", core.moment(r["capture"]))
            return {"source": claim, "existing_verified": True}
        fileset.need(
            len(slots) < 32
            and (
                not slots
                or (
                    core.moment(now).date() - core.datetime.strptime(slots[0], "%Y%m%d").date()
                ).days
                < 32
            ),
            "Qualification reached its history bound",
        )
        core.receiver.capacity(
            tree.fd,
            1536 * MIB + 48 * MIB,
            core.receiver.other_staging(),
            core.receiver.boys_forecast(),
        )
        fileset.need(
            core.archive.used(tree.fd) + 48 * MIB < 512 * MIB,
            "Shared small-application budget reached",
        )
        repo(tree)
        tag = claim + "-" + day
        key = "intent/" + claim + "/" + day + ".json"
        staged = tree.read(key, 2048)
        snap = existing(tree, claim, day)
        if not snap:
            with root(api, claim) as fd:
                data = fileset.capture(fd, claim)
            fingerprint = hashlib.sha256(data).hexdigest()
            if staged:
                # A crash before a snapshot may be retried only with the exact same source.
                # If the source advanced, leave this date unregistered and flag the gap.
                marker = json.loads(staged)
                fileset.need(
                    marker["sha256"] == fingerprint, "Source advanced after interrupted admission"
                )
            else:
                marker = {"sha256": fingerprint, "capture": now}
                core.publish_receipt(tree, key, marker)
            cli(
                tree,
                [
                    "backup",
                    "--json",
                    "--host",
                    "node-0-small-apps",
                    "--tag",
                    tag,
                    "--stdin",
                    "--stdin-filename",
                    "point.tar",
                ],
                data=data,
                readonly=False,
            )
            del data
            snap = existing(tree, claim, day)
        fileset.need(snap, "Restic produced no exact snapshot")
        marker = json.loads(tree.read(key, 2048))
        data = cli(tree, ["dump", snap["id"], "/point.tar"], limit=fileset.TAR_LIMIT)
        fileset.need(
            hashlib.sha256(data).hexdigest() == marker["sha256"], "Recovered archive differs"
        )
        with tempfile.TemporaryDirectory(dir="/dev/shm") as tmp:
            p = Path(tmp)
            info = fileset.extract(data, p, claim)
            result = checks.check(claim, p, info)
        r = {
            "capture": marker["capture"],
            "checked": int(time.time()),
            "snapshot": snap["id"],
            **info,
            **result,
        }
        core.publish_receipt(tree, receipt_key, r)
        core.watch.lease(api, LABELS[claim], "source", core.moment(r["capture"]))
        return {"source": claim, **info, **result}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["capture", "status"])
    parser.add_argument("claim", choices=APPS)
    a = parser.parse_args()
    try:
        print(json.dumps(run(a.action, a.claim)))
    except Exception as e:
        safe = (
            str(e)
            if isinstance(
                e,
                (fileset.Refused, core.archive.Stop, core.receiver.Refused, core.vault.PilotError),
            )
            else type(e).__name__
        )
        print("Small application recovery stopped:", safe, file=sys.stderr)
        sys.exit(1)
