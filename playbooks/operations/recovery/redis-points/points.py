"""Immutable daily Redis AOF points captured from a stable source and tested in a blank stock server."""

import gzip
import json
import os
import re
import resource
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import common_points as core
import proof
import verify

NS = "lh-home-redis-logical"
LABEL = {"soyspray.vip/home-restore": "redis-logical"}
LEAF = ".soyspray-redis-logical-v1"
IMAGE = "docker.io/bitnamilegacy/redis@sha256:25bf63f3caf75af4628c0dfcf39859ad1ac8abe135be85e99699f9637b16dc28"
UID = "ca4bbe4d-6f2a-4417-b483-4d16170740ae"
VUID = "af124bd2-08a8-4f7a-8e93-edd21b3f8302"
PVC = "redis-data-redis-master-0"
VOL = "pvc-" + UID
IDS = {"claim_uid": UID, "volume_uid": VUID, "image": IMAGE}
HERE = Path(__file__).resolve().parent
UTC = timezone.utc
MIB = 1024**2


def source(api):
    p = api.get("Pod", "redis-master-0", "redis")
    c = api.get("PersistentVolumeClaim", PVC, "redis")
    v = api.get("Volume", VOL, "longhorn-system")
    pv = api.get("PersistentVolume", VOL)
    verify.need(
        p
        and c
        and v
        and pv
        and c["metadata"]["uid"] == UID
        and c["spec"]["volumeName"] == VOL
        and c["status"]["phase"] == "Bound"
        and pv["spec"]["claimRef"]["uid"] == UID
        and pv["spec"]["csi"]["driver"] == "driver.longhorn.io"
        and pv["spec"]["csi"]["volumeHandle"] == VOL
        and v["metadata"]["uid"] == VUID
        and v["spec"]["numberOfReplicas"] == 3
        and v["spec"]["backupTargetName"] == "critical-s3"
        and v["status"]["robustness"] == "healthy"
        and not p["metadata"].get("deletionTimestamp"),
        "Registered Redis source differs",
    )
    volumes = {
        x["name"]
        for x in p["spec"]["volumes"]
        if x.get("persistentVolumeClaim", {}).get("claimName") == PVC
    }
    verify.need(
        any(
            c["name"] == "redis"
            and any(m["name"] in volumes and m["mountPath"] == "/data" for m in c["volumeMounts"])
            for c in p["spec"]["containers"]
        )
        and any(
            x["name"] == "redis" and x["ready"] and x["imageID"] == IMAGE
            for x in p["status"]["containerStatuses"]
        ),
        "Ready Redis source container differs",
    )
    return p["metadata"]["uid"]


def capture(api):
    uid = source(api)
    command = [
        *proof.KUBE,
        "-n",
        "redis",
        "exec",
        "redis-master-0",
        "-c",
        "redis",
        "--",
        "/bin/sh",
        "-ec",
        (HERE / "capture.sh").read_text(),
    ]
    with tempfile.TemporaryFile(dir="/dev/shm") as f:
        cp = subprocess.run(command, stdout=f, stderr=subprocess.DEVNULL, timeout=55)
        verify.need(
            cp.returncode == 0 and 0 < f.tell() <= verify.RAW_LIMIT,
            "Source inventory changed or exceeded capture bounds",
        )
        f.seek(0)
        data = f.read(verify.RAW_LIMIT + 1)
    verify.need(uid == source(api), "Production Redis changed during capture")
    verify.members(data)
    return data


def app(api, data, slot):
    spec = proof.spec()
    s = spec["securityContext"]
    s.update(runAsUser=1001, runAsGroup=1001, fsGroup=1001)
    spec["volumes"][0]["emptyDir"]["sizeLimit"] = "120Mi"
    c = spec["containers"][0]
    c.pop("env")
    c.update(image=IMAGE, workingDir="/data")
    c["resources"]["limits"]["memory"] = "320Mi"
    c["command"] = [
        "/bin/sh",
        "-ec",
        """until test -f /data/.redis-home-ready; do sleep 1; done
cd /data
redis-check-aof appendonlydir/appendonly.aof.manifest >/dev/null 2>&1
if test -e dump.rdb; then redis-check-rdb dump.rdb >/dev/null 2>&1; fi
exec redis-server --dir /data --appendonly yes --save "" --port 0 --unixsocket /data/.redis-home.sock --unixsocketperm 700 --aof-load-truncated no --auto-aof-rewrite-percentage 0 --logfile /dev/null >/dev/null 2>&1""",
    ]
    with proof.isolated(api, core.vault.wait, slot, NS, LABEL, IMAGE, spec) as pod:
        verify.need(
            proof.command(
                pod,
                [
                    "tar",
                    "--extract",
                    "--file=-",
                    "--no-same-owner",
                    "--no-same-permissions",
                    "-C",
                    "/data",
                ],
                data,
                55,
                ns=NS,
            )
            == 0,
            "Isolated Redis transfer failed",
        )
        verify.need(
            proof.command(pod, ["touch", "/data/.redis-home-ready"], ns=NS) == 0,
            "Isolated start failed",
        )
        smoke = """set -eu
sock=/data/.redis-home.sock
for i in $(seq 1 50); do test "$(redis-cli -s "$sock" PING 2>/dev/null)" != PONG || break; sleep 1; done
sum=0
samples=0
for db in $(seq 0 15); do
 n=$(redis-cli -s "$sock" -n "$db" DBSIZE)
 case "$n" in ""|*[!0-9]*) exit 7;; esac
 sum=$((sum+n))
 if test "$n" -gt 0; then
  sz=$(redis-cli -s "$sock" -n "$db" EVAL_RO "local k=redis.call('RANDOMKEY'); if not k then return 0 end; local v=redis.call('DUMP',k); if not v then return 0 end; return #v" 0)
  case "$sz" in ""|*[!0-9]*) exit 8;; esac
  test "$sz" -gt 0
  samples=$((samples+1))
 fi
done
test "$sum" -gt 0 && test "$samples" -gt 0
redis-check-aof /data/appendonlydir/appendonly.aof.manifest >/dev/null 2>&1
printf '%s %s\\n' "$sum" "$samples"
"""
        cp = subprocess.run(
            [*proof.KUBE, "-n", NS, "exec", pod, "-c", "app", "--", "/bin/sh", "-ec", smoke],
            capture_output=True,
            timeout=85,
        )
        verify.need(
            cp.returncode == 0 and re.fullmatch(rb"[0-9]{1,9} [1-9][0-9]?\n", cp.stdout),
            "Strict stock Redis startup or value read failed",
        )
        keys, samples = map(int, cp.stdout.split())
        return {
            "restored_keys": keys,
            "sampled_databases": samples,
            "aof_truncation_allowed": False,
        }


def main(action):
    verify.need(action in ("capture", "status"), "Unknown action")
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    verify.need(
        len(Path("/proc/swaps").read_text().splitlines()) == 1
        and core.receiver.show("findmnt", "-rnT", "/dev/shm", "-o", "FSTYPE") == "tmpfs"
        and os.statvfs("/dev/shm").f_bavail * os.statvfs("/dev/shm").f_frsize > 128 * MIB,
        "Private receiver RAM unavailable",
    )
    api = core.vault.Api()
    with core.storage(LEAF, IDS) as tree:
        slots = core.entries(tree)
        now = int(time.time())
        slot = datetime.fromtimestamp(now, UTC).strftime("%Y%m%d") + "0000"
        if action == "status":
            recent = [json.loads(tree.read("receipts/" + s + ".json", 4096)) for s in slots]
            ages = [r["checked"] - p["captured"] for p, r in zip(recent, recent[1:], strict=False)]
            if recent:
                ages.append(now - recent[-1]["captured"])
            print(
                json.dumps(
                    {
                        "points": len(slots),
                        "first": slots[:1],
                        "latest": slots[-1:],
                        "allocated_bytes": core.archive.used(tree.fd),
                        "max_observed_age_seconds": max(ages, default=0),
                        "seven_days_observed": bool(
                            recent and now - recent[0]["checked"] >= 7 * 86400
                        ),
                    }
                )
            )
            return
        receipt_key = "receipts/" + slot + ".json"
        receipt = tree.read(receipt_key, 4096)
        if receipt:
            stamp = json.loads(receipt)["captured"]
            core.watch.lease(api, "redis", "source", core.moment(stamp))
            return
        verify.need(
            len(slots) < 32
            and (
                not slots
                or now - datetime.strptime(slots[0], "%Y%m%d%H%M").replace(tzinfo=UTC).timestamp()
                < 32 * 86400
            ),
            "Qualification window reached",
        )
        core.receiver.capacity(
            tree.fd,
            verify.PACK_LIMIT + 1024 * MIB,
            core.receiver.other_staging(),
            core.receiver.boys_forecast(),
        )
        obj = "archives/" + slot + ".tar.gz"
        key = "points/" + slot + ".json"
        meta = tree.read(key, 2048)
        if not meta:
            # Pair the compressed data and its capture time in a single immutable object first.
            # A reconciliation after loss of power can recover without rereading production.
            entry = tree.read(obj, verify.PACK_LIMIT + 8)
            if entry is None:
                data = capture(api)
                packed = gzip.compress(data, compresslevel=2, mtime=0)
                verify.need(len(packed) <= verify.PACK_LIMIT, "Compressed point exceeds admission")
                entry = now.to_bytes(8, "big") + packed
                tree.publish(obj, entry)
                del data
            timestamp = int.from_bytes(entry[:8], "big")
            core.publish_receipt(
                tree,
                key,
                {"captured": timestamp, "digest": verify.digest(entry), "bytes": len(entry)},
            )
            meta = tree.read(key, 2048)
        m = json.loads(meta)
        entry = tree.read(obj, verify.PACK_LIMIT + 8)
        verify.need(
            entry
            and verify.digest(entry) == m["digest"]
            and len(entry) == m["bytes"]
            and int.from_bytes(entry[:8], "big") == m["captured"]
            and datetime.fromtimestamp(m["captured"], UTC).strftime("%Y%m%d") + "0000" == slot,
            "Independent readback disagrees with manifest",
        )
        data = verify.unpack(entry[8:])
        r = app(api, data, slot)
        checked = int(time.time())
        core.publish_receipt(
            tree, receipt_key, {"captured": m["captured"], "checked": checked, **r}
        )
        core.watch.lease(api, "redis", "source", core.moment(m["captured"]))
        print(
            json.dumps(
                {
                    "source_utc": core.moment(m["captured"]).isoformat(),
                    "file_bytes": len(data),
                    "compressed_bytes": len(entry) - 8,
                    **r,
                }
            )
        )


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except Exception as e:
        safe = (
            str(e)
            if isinstance(
                e,
                (
                    verify.Refused,
                    proof.Refused,
                    core.archive.Stop,
                    core.receiver.Refused,
                    core.vault.PilotError,
                ),
            )
            else type(e).__name__
        )
        print("Redis home operation stopped:", safe, file=sys.stderr)
        raise SystemExit(1) from None
