"""Read capacity only for the identified Seagate filesystem and its mounted pilot image."""

import json
import os
import re
import stat
import subprocess
import sys
import uuid
from pathlib import Path

OUTER = "/srv/media"
INNER = "/run/soyspray-seagate/data"
MAPPER = "/dev/mapper/soyspray-seagate-pilot"
IMAGE = Path(OUTER) / ".soyspray-seagate-pilot-v1/pilot.luks"
OUTER_UUID = "07f14649-20b2-4564-846b-eb9940a404f1"


def cmd(*args):
    return subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL, timeout=4).strip()


def require(value):
    if not value:
        raise ValueError("Receiver filesystem identity differs")


def mount(target):
    (record,) = json.loads(
        cmd(
            "findmnt",
            "--json",
            "--mountpoint",
            target,
            "--output",
            "TARGET,SOURCE,FSTYPE,UUID,FSROOT",
        )
    )["filesystems"]
    require(record["target"] == target and record["fstype"] == "ext4" and record["fsroot"] == "/")
    return record


def capacities(total_blocks, free_blocks, available_blocks, unit):
    require(unit > 0 and 0 <= available_blocks <= free_blocks <= total_blocks and total_blocks > 0)
    return {
        "total_bytes": total_blocks * unit,
        "available_bytes": available_blocks * unit,
        "used_bytes": (total_blocks - free_blocks) * unit,
        "reserve_ok": available_blocks * 5 >= total_blocks,
    }


def volume_size(target, device):
    fd = os.open(target, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        require(
            os.fstat(fd).st_dev == os.stat(device).st_rdev and stat.S_ISBLK(os.stat(device).st_mode)
        )
        v = os.fstatvfs(fd)
        return capacities(v.f_blocks, v.f_bfree, v.f_bavail, v.f_frsize)
    finally:
        os.close(fd)


def inspect():
    outer = mount(OUTER)
    require(outer["uuid"] == OUTER_UUID)
    outer_dev = outer["source"]
    parent = cmd("lsblk", "-ndo", "PKNAME", outer_dev)
    require(re.fullmatch("[a-zA-Z0-9_-]+", parent))
    require(
        cmd("lsblk", "-ndo", "MODEL", "/dev/" + parent) == "One Touch w/PW"
        and cmd("lsblk", "-ndo", "TRAN", "/dev/" + parent) == "usb"
    )
    inner = mount(INNER)
    require(os.path.samefile(inner["source"], MAPPER))
    info = IMAGE.lstat()
    require(
        stat.S_ISREG(info.st_mode)
        and info.st_nlink == 1
        and info.st_uid == 0
        and info.st_size == 16 * 1024**3
        and info.st_dev == os.stat(outer_dev).st_rdev
    )
    mapping = re.fullmatch(
        r"1 dependencies\s*:\s*\((loop[0-9]+)\)", cmd("dmsetup", "deps", "-o", "devname", MAPPER)
    )
    require(
        mapping
        and [line.split(":", 1)[0] for line in cmd("losetup", "-j", str(IMAGE)).splitlines()]
        == ["/dev/" + mapping[1]]
    )
    luks = uuid.UUID(cmd("cryptsetup", "luksUUID", str(IMAGE)))
    require(
        cmd("dmsetup", "info", "-c", "--noheadings", "-o", "uuid", MAPPER)
        == "CRYPT-LUKS2-" + luks.hex + "-soyspray-seagate-pilot"
    )
    values = {"outer": volume_size(OUTER, outer_dev), "inner": volume_size(INNER, MAPPER)}
    require(mount(OUTER) == outer and mount(INNER) == inner)
    return values


if __name__ == "__main__":
    try:
        print(json.dumps(inspect()))
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError):
        print(json.dumps({"verified": False}))
        sys.exit(1)
