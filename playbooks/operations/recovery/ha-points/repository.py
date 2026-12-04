"""A separate standard encrypted Restic repository on the identified Seagate, with recovery access inside LUKS."""

import json
import os
import re
import secrets
import sqlite3
import stat
import subprocess
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path

import bridge
import check_durable_data
import receiver

GIB = 1024**3
LEAF = ".soyspray-home-assistant-restic-v1"
KEYLEAF = ".soyspray-home-assistant-registration-v1"
IMAGE = "docker.io/restic/restic@sha256:39d9072fb5651c80d75c7a811612eb60b4c06b32ffe87c2e9f3c7222e1797e76"


@contextmanager
def area(c):
    with (
        receiver.open_root() as guard,
        receiver.fd_open("..", receiver.DIR, guard) as sealed,
        receiver.fd_open(receiver.MEDIA, receiver.DIR) as outer,
    ):
        receiver.require(os.fstat(outer).st_dev == receiver.media_identity(), "Wrong outer mount")
        for fd, name in ((sealed, KEYLEAF), (outer, LEAF)):
            try:
                os.mkdir(name, 0o700, dir_fd=fd)
                os.fsync(fd)
            except FileExistsError:
                pass
        with (
            receiver.fd_open(KEYLEAF, receiver.DIR, sealed) as control,
            receiver.fd_open(LEAF, receiver.DIR, outer) as dest,
        ):
            receiver.require(
                os.fstat(control).st_dev == os.fstat(sealed).st_dev
                and os.fstat(dest).st_dev == os.fstat(outer).st_dev,
                "Guard changed",
            )
            ctrl = bridge.PrivateTree(control)
            store = bridge.PrivateTree(dest)
            mark = json.dumps(
                {"volume": c["source"], "uid": c["volume_uid"]}, sort_keys=True
            ).encode()
            for t in (ctrl, store):
                if t.read("registered.json", 1024) is None:
                    receiver.require(
                        not os.listdir(t.fd), "Unregistered destination already exists"
                    )
                    t.publish("registered.json", mark)
                receiver.require(
                    t.read("registered.json", 1024) == mark, "Existing registration differs"
                )
            if not ctrl.read("access", 256):
                receiver.require("repo" not in os.listdir(dest), "Unexpected repo without its key")
                ctrl.publish("access", secrets.token_urlsafe(48).encode())
            try:
                os.mkdir("repo", 0o700, dir_fd=dest)
                os.fsync(dest)
            except FileExistsError:
                pass
            with receiver.fd_open("repo", receiver.DIR, dest) as r:
                store.check(r, True)
                yield ctrl, store


def admit(store):
    fs = os.fstatvfs(store.fd)
    floor = fs.f_blocks * fs.f_frsize // 5 + 64 * GIB + receiver.other_staging() + 2 * GIB
    receiver.require(fs.f_bavail * fs.f_frsize >= floor, "Seagate outer reserve reached")
    size = count = 0
    for _, dirs, files, fd in os.fwalk(".", dir_fd=store.fd, follow_symlinks=False):
        count += len(dirs) + len(files)
        receiver.require(count <= 65000, "Too many objects in guarded repository")
        for name in files:
            s = os.stat(name, dir_fd=fd, follow_symlinks=False)
            receiver.require(
                stat.S_ISREG(s.st_mode) and s.st_dev == os.fstat(store.fd).st_dev,
                "Foreign repository entry",
            )
            size += s.st_blocks * 512
    receiver.require(
        size + 2 * GIB <= 24 * GIB, "Home Assistant reached its dedicated 24 GiB allowance"
    )
    return size


def cli(ctrl, store, args, *, write=False, source=None, destination=None):
    r = receiver.MEDIA / LEAF
    k = receiver.MOUNT / KEYLEAF
    for path, tree in ((r, store), (k, ctrl)):
        s = path.lstat()
        old = os.fstat(tree.fd)
        receiver.require(s.st_dev == old.st_dev and s.st_ino == old.st_ino, "Mount changed")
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
        "--memory=1800m" if destination else "--memory=600m",
        "--memory-swap=1800m" if destination else "--memory-swap=600m",
        "--pids-limit=128",
        "--log-driver=none",
        "--ulimit",
        "core=0:0",
        "--tmpfs",
        "/tmp:rw,size=96m,nosuid,nodev,noexec",
        "-v",
        f"{k}/access:/key:ro",
        "-v",
        f"{r}/repo:/repo:" + ("rw" if write else "ro"),
    ]
    if source:
        cmd.extend(["--cap-add=DAC_OVERRIDE", "-v", f"{source}:/data:ro"])
    if destination:
        cmd.extend(
            [
                "--cap-add=CHOWN",
                "--cap-add=FOWNER",
                "--cap-add=DAC_OVERRIDE",
                "-v",
                f"{destination}:/restore:rw",
            ]
        )
    cmd.extend([IMAGE, "--no-cache", "--password-file", "/key", "--repo", "/repo"])
    if not write:
        cmd.append("--no-lock")
    cp = subprocess.run(cmd + args, capture_output=True, timeout=660)
    if cp.returncode:
        text = (cp.stdout + cp.stderr).lower()
        categories = [
            x
            for x in (
                "no space left",
                "out of memory",
                "permission denied",
                "operation not permitted",
                "read-only file system",
                "setxattr",
                "chmod",
                "chown",
                "timestamp",
                "failed to set",
                "fatal",
                "mount",
                "unable to restore",
                "unable to open",
                "unknown flag",
                "failed to verify",
                "not supported",
                "short write",
                "operation canceled",
                "no such file",
                "lchown",
                "lchmod",
                "cannot allocate memory",
                "kill",
            )
            if x.encode() in text
        ]
        raise receiver.Refused(
            "Local Restic "
            + args[0]
            + " exit "
            + str(cp.returncode)
            + " ["
            + ", ".join(categories)
            + "]"
        )
    receiver.require(len(cp.stdout) < 2 * 1024**2, "Restic output exceeds bound")
    return cp.stdout


def init(ctrl, store):
    with receiver.fd_open("repo", receiver.DIR, store.fd) as fd:
        if not os.listdir(fd):
            cli(ctrl, store, ["init", "--repository-version", "2"], write=True)
        receiver.require("config" in os.listdir(fd), "Repository initialization incomplete")


def snapshot(ctrl, store, tag):
    rows = json.loads(
        cli(ctrl, store, ["snapshots", "--json", "--host", "home-assistant", "--tag", tag])
    )
    receiver.require(len(rows) <= 1, "Multiple points for this source UID")
    if not rows:
        return None
    s = rows[0]
    receiver.require(
        s["paths"] == ["/data"] and s["tags"] == [tag] and re.fullmatch("[0-9a-f]{64}", s["id"]),
        "Foreign snapshot",
    )
    return s["id"]


def check(ctrl, store, sid):
    fs = os.statvfs("/dev/shm")
    mem = re.search(r"(?m)^MemAvailable:\s+(\d+) kB$", Path("/proc/meminfo").read_text())
    receiver.require(
        len(Path("/proc/swaps").read_text().splitlines()) == 1
        and mem
        and int(mem[1]) > 3 * 1024**2
        and receiver.show("findmnt", "-rnT", "/dev/shm", "-o", "FSTYPE") == "tmpfs"
        and fs.f_bavail * fs.f_frsize >= 2 * GIB,
        "Private restore RAM unavailable",
    )
    with tempfile.TemporaryDirectory(dir="/dev/shm", prefix="soyspray-ha-restic-") as tmp:
        cli(
            ctrl,
            store,
            ["restore", sid, "--target", "/restore", "--verify", "--json"],
            destination=tmp,
        )
        root = Path(tmp) / "data"
        state = check_durable_data.home_assistant_state(root)
        db = root / "home-assistant_v2.db"
        receiver.require(
            db.is_file() and not db.is_symlink() and db.stat().st_size <= GIB,
            "Expected restored recorder DB",
        )
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
            receiver.require(
                conn.execute("pragma integrity_check").fetchall() == [("ok",)],
                "Recorder integrity failed",
            )
            states = conn.execute("select count(*) from states").fetchone()[0]
            events = conn.execute("select count(*) from events").fetchone()[0]
        receiver.require(states > 0, "No recovered recorder states")
        result = {key: item["records"] for key, item in state.items()}
        return {
            "recorder_states": states,
            "recorder_events": events,
            "recorder_bytes": db.stat().st_size,
            "registries": result,
        }
