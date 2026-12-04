"""Hold the node-1 proof lock; open only this pod's verified memory-backed raw image."""

import contextlib
import fcntl
import json
import os
import re
import resource
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path
from uuid import UUID

from anchor import ANCHORS, OFFLINE_POINTS
from bridge import MIB, require
from detached_reader import verify_raw
from redis_point import CLAIM as REDIS_CLAIM
from redis_point import POINT as REDIS_POINT

HERE = Path(__file__).resolve().parent
GIB = 1024**3


def command(*args, timeout=60, passed=()):
    proc = subprocess.run(
        [str(x) for x in args],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        pass_fds=passed,
        timeout=timeout,
    )
    require(proc.returncode == 0, "node-1 proof command failed")
    return proc.stdout


def memory(minimum):
    available = next(
        int(s.split()[1]) * 1024
        for s in Path("/proc/meminfo").read_text().splitlines()
        if s.startswith("MemAvailable:")
    )
    require(
        available >= minimum and len(Path("/proc/swaps").read_text().splitlines()) == 1,
        "node-1 RAM reserve or swap guard failed",
    )
    return available


def admit(run, claim, info):
    ns = "lh-detached-" + run
    require(
        info["namespace"] == ns
        and str(UUID(info["pod_uid"])) == info["pod_uid"]
        and str(UUID(info["namespace_uid"])) == info["namespace_uid"],
        "unexpected proof identity",
    )
    kubectl = ["kubectl", "--kubeconfig=/etc/kubernetes/admin.conf"]
    namespace = json.loads(command(*kubectl, "get", "namespace", ns, "-o", "json"))
    pod = json.loads(command(*kubectl, "-n", ns, "get", "pod/proof", "-o", "json"))
    require(
        namespace["metadata"]["uid"] == info["namespace_uid"]
        and pod["metadata"]["uid"] == info["pod_uid"]
        and not pod["metadata"].get("deletionTimestamp")
        and pod["spec"]["nodeName"] == "node-1"
        and pod["metadata"]["labels"].get("soyspray.vip/detached-proof") == run,
        "different proof pod",
    )
    if claim == "synthetic":
        from detached_fixture import fixture_point

        point = fixture_point(info["verified"]["mapped_bytes"])
    elif claim == REDIS_CLAIM:
        point = REDIS_POINT
    else:
        point = next(OFFLINE_POINTS[r[0]] for r in ANCHORS if r[2].split("/")[1] == claim)
    evidence = info["verified"]
    require(
        evidence["logical_bytes"] == point.size
        and evidence["mapped_bytes"] == point.mapped
        and evidence["verified_offsets"] * 2 * MIB == point.mapped
        and re.fullmatch("[a-f0-9]{64}", evidence["map_content_sha256"]),
        "raw evidence differs from anchor",
    )
    return point


@contextlib.contextmanager
def raw_fd(uid, point, evidence):
    # All ancestors to the volume are Kubelet-owned; it ties this tmpfs to one exact pod UID.
    root = Path("/var/lib/kubelet/pods") / uid / "volumes/kubernetes.io~empty-dir/scratch"
    require(
        root == root.resolve(strict=True)
        and command("findmnt", "-rnM", root, "-o", "FSTYPE,FSROOT").split() == [b"tmpfs", b"/"],
        "expected dedicated kubelet memory emptyDir",
    )
    usage = os.statvfs(root)
    max_size = 2 * MIB + point.mapped // (2 * MIB) * (2 * MIB + 65536) + point.mapped + 96 * MIB
    require(
        usage.f_blocks * usage.f_frsize <= max_size + 4096, "actual tmpfs cap exceeds admission"
    )
    directory = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fd = os.open("result.raw", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        try:
            st = os.fstat(fd)
            require(
                stat.S_ISREG(st.st_mode)
                and st.st_uid == 1000
                and st.st_nlink == 1
                and st.st_dev == os.fstat(directory).st_dev
                and st.st_size == point.size
                and st.st_ino == evidence["raw_inode"]
                and st.st_mtime_ns == evidence["raw_mtime_ns"]
                and 0 < st.st_blocks * 512 <= point.mapped + 16 * MIB,
                "unexpected native result inode",
            )
            yield fd
        finally:
            os.close(fd)
    finally:
        os.close(directory)


def local_config(root, key, device):
    directory = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        parts = key.split("/")
        for part in parts[:-1]:
            child = os.open(part, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
            os.close(directory)
            directory = child
            require(os.fstat(child).st_dev == device, "unexpected control directory")
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=directory)
        with os.fdopen(fd, "rb") as control:
            st = os.fstat(fd)
            require(
                stat.S_ISREG(st.st_mode)
                and st.st_dev == device
                and st.st_uid == 1000
                and 0 < st.st_size <= MIB,
                "unexpected local manifest",
            )
            value = control.read(MIB + 1)
            require(len(value) == st.st_size, "manifest changed")
            return value
    finally:
        os.close(directory)


def after_check(fd, point, info):
    root = (
        Path("/var/lib/kubelet/pods") / info["pod_uid"] / "volumes/kubernetes.io~empty-dir/scratch"
    )
    prefix = "store/" + point.prefix
    device = os.fstat(fd).st_dev
    vd = local_config(root, prefix + "volume.cfg", device)
    bd = local_config(root, prefix + "backups/backup_" + point.backup + ".cfg", device)
    evidence = verify_raw(fd, point, vd, bd)
    require(
        all(info["verified"].get(k) == v for k, v in evidence.items() if k != "allocated_bytes"),
        "native contents or raw identity changed during host verification",
    )
    return evidence["allocated_bytes"]


@contextlib.contextmanager
def readonly_fs(fd, fs):
    path = "/proc/self/fd/" + str(fd)
    require(not command("losetup", "-j", path, passed=(fd,)).strip(), "raw image already mapped")
    loop = (
        command("losetup", "--find", "--show", "--read-only", path, passed=(fd,)).decode().strip()
    )
    require(re.fullmatch("/dev/loop[0-9]+", loop), "unexpected loop device")
    detached_safe = False
    try:
        entry = json.loads(
            command(
                "losetup",
                "--list",
                "--json",
                "--output",
                "NAME,BACK-INO,BACK-MAJ:MIN,RO,OFFSET,SIZELIMIT",
                loop,
            )
        )["loopdevices"][0]
        st = os.fstat(fd)
        require(
            entry["name"] == loop
            and entry["ro"] in (True, 1, "1")
            and int(entry["back-ino"]) == st.st_ino
            and entry["back-maj:min"].strip() == f"{os.major(st.st_dev)}:{os.minor(st.st_dev)}"
            and int(entry["offset"]) == int(entry["sizelimit"]) == 0,
            "unexpected read-only backing chain",
        )
        detached_safe = True
        require(
            command("blkid", "-p", "-o", "value", "-s", "TYPE", loop).strip() == b"ext4",
            "unsupported raw filesystem",
        )
        command("e2fsck", "-f", "-n", loop, timeout=180)
        command("mount", "-t", "ext4", "-o", "ro,noload,nodev,nosuid,noexec", loop, fs)
        detached_safe = False
        try:
            opts = command("findmnt", "-rnM", fs, "-o", "OPTIONS").decode().strip().split(",")
            require(
                fs.stat().st_dev == os.stat(loop).st_rdev
                and all(o in opts for o in ("ro", "nodev", "nosuid", "noexec")),
                "wrong filesystem or mount options",
            )
            yield
        finally:
            command("umount", "--", fs)
            detached_safe = True
    finally:
        if detached_safe:
            command("losetup", "--detach", loop)


def inspect_app(directory, claim, point, info, full, result):
    fs = directory / "source"
    scratch = directory / "scratch"
    fs.mkdir(mode=0o700)
    scratch.mkdir(mode=0o700)
    with raw_fd(info["pod_uid"], point, info["verified"]) as fd, readonly_fs(fd, fs):
        result["ext4_readonly_check"] = True
        if claim == "synthetic":
            canary = fs / "detached-canary"
            require(
                not canary.is_symlink()
                and canary.is_file()
                and canary.stat().st_size <= 64
                and canary.read_bytes() == b"soyspray detached synthetic proof v1\n",
                "synthetic ext4 content differs",
            )
            return {"verified": True, "synthetic_canary": True}
        if not full:
            return {"verified": False, "reason": "application check not selected"}
        memory(12 * GIB + 4 * GIB)
        command(
            "mount", "-t", "tmpfs", "-o", "size=2G,mode=0700,nodev,nosuid,noexec", "tmpfs", scratch
        )
        try:
            helper = HERE / "apps_verify.py"
            if not helper.is_file():
                return {"verified": False, "reason": "application verifier missing"}
            args = ["/usr/bin/python3", "-E", "-s", "-B", str(helper), claim, str(fs), str(scratch)]
            # Never relay stderr, source filenames or raw application output to the controller.
            proc = subprocess.run(
                args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=300
            )
            try:
                report = json.loads(proc.stdout)
            except (ValueError, UnicodeError):
                report = {}
            verified = (
                proc.returncode == 0
                and report.get("verified") is True
                and report.get("claim") == claim
            )
            # Only aggregate counts, booleans and cryptographic digests cross the host boundary.
            safe = {
                k: v
                for k, v in report.items()
                if re.fullmatch("[a-z_]{1,48}", k)
                and (
                    type(v) in (bool, int) or isinstance(v, str) and re.fullmatch("[a-f0-9]{64}", v)
                )
            }
            return {**safe, "verified": verified}
        finally:
            command("umount", "--", scratch)


def record_result(run, claim, scope, point, info, result):
    directory = Path("/var/lib/soyspray-mirror-proof-receipts")
    directory.mkdir(mode=0o700, exist_ok=True)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with contextlib.ExitStack() as stack:
        dfd = os.open(directory, flags)
        stack.callback(os.close, dfd)
        meta = os.fstat(dfd)
        require(
            meta.st_uid == 0 and stat.S_IMODE(meta.st_mode) == 0o700, "unsafe receipt directory"
        )
        record = dict(
            run=run,
            claim=claim,
            scope=scope,
            point=point.backup,
            namespace_uid=info["namespace_uid"],
            pod_uid=info["pod_uid"],
            native_raw=info["verified"],
            result=result,
            completed_unix=int(time.time()),
        )
        data = json.dumps(record, sort_keys=True).encode()
        require(len(data) <= 8192, "oversized aggregate receipt")
        fd = os.open(
            run + ".json", os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=dfd
        )
        with os.fdopen(fd, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.fsync(dfd)


def main(run, claim, scope):
    require(
        socket.gethostname().split(".")[0] == "node-1"
        and os.geteuid() == 0
        and re.fullmatch("[a-f0-9]{16}", run)
        and scope in ("raw", "application"),
        "node-1 proof scope",
    )
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    # Keep the same host lock as the existing real recovery drills until the raw check finishes.
    with Path("/run/lock/soyspray-cnpg-home-pilot.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        initial = memory(12 * GIB + 7 * GIB)
        print(json.dumps({"ready": True, "available_bytes": initial}), flush=True)
        signal.alarm(600)
        data = sys.stdin.buffer.readline(8193)
        signal.alarm(0)
        require(0 < len(data) <= 8192, "missing node-0 bounded receipt")
        info = json.loads(data)
        point = admit(run, claim, info)
        memory(12 * GIB + 4 * GIB)
        # Only two empty mountpoints are created on /run. All payload bytes stay in bounded tmpfs.
        directory = Path(tempfile.mkdtemp(prefix="lh-detached-", dir="/run"))
        result = {"ext4_readonly_check": False, "application": {"verified": False}}
        try:
            result["application"] = inspect_app(
                directory, claim, point, info, scope == "application", result
            )
        except (ValueError, TimeoutError, OSError, subprocess.SubprocessError) as exc:
            result["failure_type"] = type(exc).__name__
        finally:
            # Nonrecursive cleanup. Keep an unexpectedly busy or populated mount for inspection.
            for path in (directory / "scratch", directory / "source"):
                if path.exists():
                    path.rmdir()
            directory.rmdir()
        with raw_fd(info["pod_uid"], point, info["verified"]) as fd:
            # detach uses the kernel's lazy loop destruction; wait briefly for udev references.
            for _ in range(25):
                if not command("losetup", "-j", "/proc/self/fd/" + str(fd), passed=(fd,)).strip():
                    break
                time.sleep(0.2)
            else:
                raise ValueError("proof loop release uncertain")
            result["allocated_bytes_after_readonly_probe"] = after_check(fd, point, info)
        final = memory(12 * GIB)
        report = {**result, "released": True, "available_bytes_after": final}
        record_result(run, claim, scope, point, info, report)
        print(json.dumps(report), flush=True)


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except Exception as exc:
        lines = [
            str(frame.lineno)
            for frame in traceback.extract_tb(exc.__traceback__)
            if frame.filename == __file__
        ]
        sys.exit("Detached node-1 check stopped: " + type(exc).__name__ + " at " + "/".join(lines))
