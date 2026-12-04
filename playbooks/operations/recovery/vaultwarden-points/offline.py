"""Recover a registered Vaultwarden half-hour from the surviving LUKS filesystem on a blank host."""

import argparse
import json
import os
import socket
import stat
import subprocess
from pathlib import Path

import archive
from bridge import PrivateTree

LEAF = ".soyspray-vaultwarden-logical-v1"
INNER = "f4bf0266-00d7-4350-9d36-b594ed79da49"
IDS = {
    "volume_uid": "d2c3c8e5-b64e-4a10-9e44-a97395782db3",
    "claim_uid": "036959a8-7e3d-4cad-bf8c-104441df722d",
    "image": "ghcr.io/dani-garcia/vaultwarden@sha256:93a29083d81bab3b29a34252662cd50d8191eeb248e2d9f9573ba455b4367934",
}


def run(mount, slot, dest):
    archive.need(
        os.geteuid() == 0 and socket.gethostname().split(".")[0] != "platt",
        "Use a dedicated recovery host",
    )
    archive.need(len(Path("/proc/swaps").read_text().splitlines()) == 1, "Swap must be inactive")
    fmt = (
        subprocess.check_output(["findmnt", "-rnM", str(mount), "-o", "FSTYPE,UUID,FSROOT"])
        .decode()
        .split()
    )
    archive.need(
        fmt == ["ext4", INNER, "/"] and os.statvfs(mount).f_flag & os.ST_RDONLY,
        "Wrong read-only recovery filesystem",
    )
    target = dest.lstat()
    archive.need(
        dest.resolve() == dest
        and dest.is_dir()
        and target.st_uid == 0
        and stat.S_IMODE(target.st_mode) == 0o700
        and not list(dest.iterdir())
        and dest.stat().st_dev == Path("/dev/shm").stat().st_dev
        and subprocess.check_output(["findmnt", "-rnT", str(dest), "-o", "FSTYPE"]).strip()
        == b"tmpfs",
        "Need an empty root-owned private RAM destination",
    )
    os.umask(0o077)
    fd = os.open(mount / LEAF, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        tree = PrivateTree(fd)
        archive.need(
            os.fstat(fd).st_dev == mount.stat().st_dev
            and json.loads(tree.read("registered.json", 2048)) == IDS,
            "Wrong source registration",
        )
        data, _ = archive.assemble(tree, slot, IDS)
        print(json.dumps(archive.unpack(data, dest)))
    finally:
        os.close(fd)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mount", type=Path)
    cli.add_argument("utc_slot")
    cli.add_argument("empty_private_ram_dir", type=Path)
    opts = cli.parse_args()
    run(opts.mount, opts.utc_slot, opts.empty_private_ram_dir)
