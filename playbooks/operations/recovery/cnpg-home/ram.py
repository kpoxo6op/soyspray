"""Create or release one ephemeral, hard-capped PITR filesystem on node-1."""

import argparse
import os
import re
import socket
import stat
import subprocess
from pathlib import Path

GIB = 2**30
SLOT = Path("/run/soyspray-cnpg-ram-slot")


def need(condition, message):
    if not condition:
        raise RuntimeError(message)


def command(*args):
    return subprocess.check_output(args, text=True).strip()


def check_host():
    need(socket.gethostname().split(".")[0] == "node-1", "Wrong scratch host")
    values = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())

    def kib(name):
        return int(values[name].split()[0])

    need(
        kib("SwapTotal") == 0 and kib("MemAvailable") * 1024 >= 16 * GIB,
        "Unsatisfied no-swap or 12Gi free reserve after 4Gi working set",
    )
    need(command("findmnt", "-rnM", "/run", "-o", "FSTYPE") == "tmpfs", "Unexpected /run")
    print(f"node-1 available_memory_bytes={kib('MemAvailable') * 1024} swap_bytes=0", flush=True)


def mount_fields(path):
    p = subprocess.run(
        ["findmnt", "-rnM", str(path), "-o", "SOURCE,FSTYPE,OPTIONS"],
        capture_output=True,
        text=True,
    )
    need(p.returncode in (0, 1), "Cannot verify mount identity")
    return p.stdout.strip().split()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("check", "prepare", "release"))
    parser.add_argument("token")
    args = parser.parse_args()
    need(re.fullmatch(r"[0-9a-f]{32}", args.token), "Invalid run token")
    need(socket.gethostname().split(".")[0] == "node-1", "Wrong scratch host")
    source = "soyspray-cnpg-" + args.token
    base = SLOT
    data = base / ("data-" + args.token)
    if args.action != "release":
        check_host()
        need(not base.exists(), "Node-1 global RAM slot is occupied; inspect the exact owner")
        if args.action == "check":
            return
        os.mkdir(base, mode=0o700)
        # Only this empty owner-created directory existed before the mount.
        subprocess.run(
            [
                "mount",
                "-t",
                "tmpfs",
                "-o",
                "size=3G,nr_inodes=262144,nodev,nosuid,noexec,mode=0700",
                source,
                str(base),
            ],
            check=True,
        )
    if args.action == "release" and not base.exists():
        return
    fields = mount_fields(base)
    need(
        len(fields) == 3
        and fields[:2] == [source, "tmpfs"]
        and {"nodev", "nosuid", "noexec"} <= set(fields[2].split(",")),
        "Foreign or missing scratch mount",
    )
    fs = os.statvfs(base)
    need(
        fs.f_blocks * fs.f_frsize == 3 * GIB
        and stat.S_ISDIR(base.lstat().st_mode)
        and base.lstat().st_uid == 0,
        "Unexpected mount or capacity",
    )
    if args.action == "prepare":
        os.mkdir(data, mode=0o700)
        os.chown(data, 26, 26)
        print(f"Prepared bounded 3Gi tmpfs {base}", flush=True)
        return
    # A remaining local-PV bind mount is independently visible in host mountinfo
    # even if the source mount itself could otherwise be unmounted.
    dev = base.stat().st_dev
    majmin = f"{os.major(dev)}:{os.minor(dev)}"
    mounts = [
        row
        for row in Path("/proc/self/mountinfo").read_text().splitlines()
        if row.split()[2] == majmin
    ]
    need(len(mounts) == 1, "Kubelet or another process still has a bind mount")
    subprocess.run(["umount", str(base)], check=True)
    need(not mount_fields(base) and not data.exists(), "Unexpected fallback path after unmount")
    base.rmdir()


if __name__ == "__main__":
    main()
