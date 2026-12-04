"""Exercise real Restic forget/prune and interrupted reference cleanup using only fresh node-0 RAM fixtures."""

import hashlib
import importlib
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

import file_rotation
import policy
import restic_rotation
import secureio as io

sys.path.append("/opt/soyspray-longhorn-bridge")
import bridge

DIGEST = "docker.io/restic/restic@sha256:39d9072fb5651c80d75c7a811612eb60b4c06b32ffe87c2e9f3c7222e1797e76"
BASE = 1800000000 // policy.DAY * policy.DAY


@contextmanager
def tree(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        yield bridge.PrivateTree(fd)
    finally:
        os.close(fd)


def restic(directory, argv, data=None):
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
        "--log-driver=none",
        "--tmpfs",
        "/tmp:rw,size=64m,nosuid,nodev,noexec",
        "-v",
        str(directory) + ":/work:rw",
    ]
    if data is not None:
        cmd.append("-i")
    cp = subprocess.run(
        cmd + ["--entrypoint", "/bin/sh", DIGEST, *argv],
        input=data,
        capture_output=True,
        timeout=150,
    )
    policy.need(cp.returncode == 0, "Disposable Restic fixture failed")
    return cp.stdout


class Demo:
    tag = "fixture-only"

    def __init__(self, path):
        self.p = path
        self.context = tree(path / "control")

    def start(self, t):
        self.tree = t

    def call(self, args, write=False):
        return restic(
            self.p,
            [
                "-ec",
                'exec restic --no-cache --repo /work/repo --password-file /work/key "$@"',
                "fixture",
                *args,
            ],
        )

    def records(self, missing=()):
        rows = json.loads(self.call(["snapshots", "--json"]))
        out = []
        for r in rows:
            policy.need(
                r["hostname"] == "fixture" and r["paths"] == ["/example"] and len(r["tags"]) == 1,
                "Foreign fixture snapshot",
            )
            n = int(r["tags"][0].removeprefix("gen-"))
            t = BASE + n * policy.DAY
            out.append(policy.Point(r["id"], t, t + 8))
        self.nums = {p.key: (p.captured - BASE) // policy.DAY for p in out}
        return out

    def verify(self, p):
        content = self.call(["dump", p.key, "/example"])
        policy.need(
            content == f"fixture-{self.nums[p.key]}".encode(), "Protected fixture data differs"
        )

    def metadata(self, p):
        k = "receipts/" + p.key + ".json"
        self.tree.publish(k, io.json_bytes({"id": p.key}))
        return [io.item(self.tree, k, 1024)]

    def validate_key(self, k):
        return k.startswith("receipts/") and k.endswith(".json")

    def budget(self):
        policy.need(
            self.p.parent == Path("/dev/shm")
            and self.p.name.startswith("soyspray-rotation-fixture-"),
            "Not disposable RAM",
        )


def exercise_restic(path):
    path.joinpath("control").mkdir(mode=0o700)
    path.joinpath("key").write_bytes(secrets.token_bytes(24).hex().encode())
    shell = """set -eu
export RESTIC_REPOSITORY=/work/repo RESTIC_PASSWORD_FILE=/work/key
restic --no-cache init >/dev/null
i=0
while test "$i" -lt 32; do
 printf fixture-%s "$i" | restic --no-cache backup --host fixture --stdin --stdin-filename example --tag gen-"$i" >/dev/null
 i=$((i+1))
done
"""
    restic(path, ["-ec", shell])
    now = BASE + 31 * policy.DAY + 60
    plan = restic_rotation.run(Demo(path), "plan", now)
    policy.need(plan["eligible"] == 2, "Synthetic cutoff differs")
    actual = restic_rotation.run(Demo(path), "apply", now)
    policy.need(
        actual["expired"] == 2 and actual["verified_remaining"] == 30,
        "Synthetic Restic recovery failed",
    )
    return {"restic_original": 32, "restic_remaining": 30, "protected_boundaries_read": 2}


class SyntheticVault:
    tag = "vaultwarden"
    critical = True

    def __init__(self, path):
        self.context = tree(path)
        self.real = file_rotation.Archives.__new__(file_rotation.Archives)
        self.real.critical = True
        self.real.tag = "vaultwarden"
        sys.path.insert(0, "/opt/soyspray-vaultwarden-points")
        archive = importlib.import_module("archive")
        self.real.module = type("identity", (), {"IDS": {"test": "fixture"}})
        self.real.core = type("modules", (), {"archive": archive})
        self.a = archive

    def records(self, t, excluded=()):
        return self.real.records(t, excluded)

    def file_targets(self, t, p):
        return self.real.file_targets(t, p)

    def remove_unused(self, t, x):
        return self.real.remove_unused(t, x)

    def verify(self, t, p):
        data, _ = self.a.assemble(t, p.key, self.real.module.IDS)
        policy.need(data.startswith(b"fixture-"), "Boundary fixture payload changed")


def exercise_chunks(path):
    path.mkdir(mode=0o700)
    b = SyntheticVault(path)
    from datetime import datetime, timezone

    with tree(path) as t:
        for i in range(32 * 48):
            epoch = BASE + i * 1800
            k = datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y%m%d%H%M")
            # One chunk is shared by many points; some abandoned chunks have exactly one owner.
            raw = b"fixture-" + (b"common" if i % 2 else str(i).encode())
            h = hashlib.sha256(raw).hexdigest()
            ck = "chunks/" + h[:2] + "/" + h + ".bin"
            t.publish(ck, raw)
            m = {
                "schema": "vaultwarden-logical-v1",
                "slot": k,
                "identities": b.real.module.IDS,
                "captured": epoch,
                "tar_bytes": len(raw),
                "sha256": h,
                "chunks": [h],
                "new_bytes": 0,
            }
            t.publish("points/" + k + ".json", io.json_bytes(m))
            t.publish(
                "receipts/" + k + ".json",
                io.json_bytes(
                    {"captured": epoch, "checked": epoch + 5, "users": 1, "encrypted_records": 1}
                ),
            )
    now = BASE + (32 * 48 - 1) * 1800 + 30
    plan = file_rotation.run(SyntheticVault(path), "plan", now)
    applied = file_rotation.run(SyntheticVault(path), "apply", now)
    policy.need(
        plan["eligible"] == 48 and applied["expired"] == 48,
        "Unexpected synthetic half-hour retirement",
    )
    with tree(path) as t:
        live = b.records(t)
        for p in live:
            b.verify(t, p)
        orphan = io.digest(b"fixture-0")
        policy.need(
            t.read("chunks/" + orphan[:2] + "/" + orphan + ".bin", 1024) is None,
            "Expired unique chunk still present",
        )
    return {
        "half_hour_initial": 1536,
        "half_hour_remaining": len(live),
        "all_retained_chunks_read": True,
    }


def main():
    policy.need(
        socket.gethostname().split(".")[0] == "node-0"
        and os.geteuid() == 0
        and len(Path("/proc/swaps").read_text().splitlines()) == 1,
        "Use the registered unswapped fixture host",
    )
    os.umask(0o077)
    with tempfile.TemporaryDirectory(dir="/dev/shm", prefix="soyspray-rotation-fixture-") as x:
        path = Path(x)
        result = exercise_restic(path)
        result.update(exercise_chunks(path / "synthetic-vault"))
        print(json.dumps(result))


if __name__ == "__main__":
    main()
