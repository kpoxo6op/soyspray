"""Read-only check for staging a single named service on the approved receiver node."""

import hmac
import json
import os
import re
import socket
import stat
import subprocess
import sys
import uuid
from pathlib import Path

IP = "192.168.20.10"
GIB = 1024**3
PORTS = {"longhorn": 9444, "authentik": 9445, "immich-cnpg": 9446, "node": 9447, "obsidian": 9448}


def show(*args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE, text=True).stdout.strip()


def need(ok, message):
    if not ok:
        sys.exit(message)


def allocated(media, lane, size, original_seed):
    """Credit only an owned, physically allocated image with the expected LUKS identity."""
    directory = media / f".soyspray-seagate-{lane}-v1"
    try:
        meta = directory.lstat()
    except FileNotFoundError:
        return False
    if not (
        stat.S_ISDIR(meta.st_mode)
        and stat.S_IMODE(meta.st_mode) == 0o700
        and meta.st_uid == 0
        and meta.st_dev == media.stat().st_dev
    ):
        return False
    # A finalized and staged filename cannot both be counted.
    paths = [p for p in (directory / "native.luks", directory / ".building") if os.path.lexists(p)]
    if len(paths) != 1:
        return False
    path = paths[0]
    meta = path.lstat()
    if not (
        stat.S_ISREG(meta.st_mode)
        and stat.S_IMODE(meta.st_mode) == 0o600
        and meta.st_uid == 0
        and meta.st_nlink == 1
        and meta.st_size == size
        and meta.st_blocks * 512 >= size
        and meta.st_dev == media.stat().st_dev
    ):
        return False

    def key(seed, label):
        return hmac.digest(seed, ("soyspray-seagate-v1/" + label).encode(), "sha256")

    seed = key(original_seed, "native/" + lane)
    marker = directory / ".owner"
    if (
        marker.is_symlink()
        or not marker.is_file()
        or marker.read_bytes() != key(seed, "owner").hex().encode()
    ):
        return False
    crypto_uid = str(uuid.UUID(bytes=key(seed, "luks-uuid")[:16], version=4))
    luks = subprocess.run(["cryptsetup", "luksUUID", path], capture_output=True, text=True)
    return luks.returncode == 0 and luks.stdout.strip() == crypto_uid


def disk_budget(media, profiles, growth):
    # Only preallocated data on this verified filesystem can be credited against remaining demand.
    seedpath = Path("/etc/soyspray-seagate/seed")
    seed = None
    reserved, installed = 0, []
    for name, profile in profiles.items():
        size = profile["gib"] * GIB
        if (media / f".soyspray-seagate-{name}-v1").exists():
            if seed is None:
                meta = seedpath.lstat()
                need(
                    stat.S_ISREG(meta.st_mode)
                    and stat.S_IMODE(meta.st_mode) == 0o600
                    and meta.st_uid == 0
                    and meta.st_nlink == 1
                    and meta.st_size == 32,
                    "Cannot authenticate preallocated native volumes",
                )
                seed = seedpath.read_bytes()
            if allocated(media, name, size, seed):
                installed.append(name)
                continue
        reserved += size
    usage = os.statvfs(media)
    free, total = usage.f_bavail * usage.f_frsize, usage.f_blocks * usage.f_frsize
    floor = (total + 4) // 5
    if growth <= 0 or free < floor + reserved + growth * GIB:
        raise RuntimeError("Capacity and forecast do not fit")
    return {
        "disk_free_bytes": free,
        "disk_floor_bytes": floor,
        "growth_gib": growth,
        "remaining_staging_bytes": reserved,
        "verified_allocations": installed,
    }


def main(lane, port, growth):
    need(lane in PORTS and PORTS[lane] == int(port) and int(growth) > 0, "Unknown staging lane")
    need(socket.gethostname().split(".")[0] == "node-0", "Native receiver must be node-0")
    base = Path("/etc/soyspray-seagate")
    need((base / "image-ready").is_file(), "Stage-one storage has not been prepared")
    need(
        show("systemctl", "is-active", "soyspray-seagate-verify.service") == "active",
        "Stage-one IAM probe missing",
    )
    expected = (base / "expected-fs.uuid").read_text().strip()
    source, fs, identity, root = show(
        "findmnt", "-rnM", "/srv/media", "-o", "SOURCE,FSTYPE,UUID,FSROOT"
    ).split()
    need(fs == "ext4" and root == "/" and identity == expected, "Seagate binding mismatch")
    parent = show("lsblk", "-ndo", "PKNAME", source)
    need(re.fullmatch(r"[a-zA-Z0-9_-]+", parent), "Unknown disk parent")
    need(
        show("lsblk", "-ndo", "MODEL", "/dev/" + parent) == "One Touch w/PW"
        and show("lsblk", "-ndo", "TRAN", "/dev/" + parent) == "usb",
        "Unexpected disk",
    )
    profiles = json.load(sys.stdin)
    budget = disk_budget(Path("/srv/media"), profiles, int(growth))
    current_socket = f"soyspray-native-{lane}-proxy.socket"
    if show("ss", "-Hltn", f"sport = :{port}"):
        expected_bind = f"{IP}:{port} (Stream)"
        need(
            show("systemctl", "show", current_socket, "-p", "ActiveState", "--value") == "active"
            and expected_bind
            == show("systemctl", "show", current_socket, "-p", "Listen", "--value"),
            "An unexpected listener owns the selected port",
        )
    mem = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith(("MemAvailable:", "MemTotal:")):
            key, value, _ = line.split()
            mem[key.rstrip(":")] = int(value) * 1024
    service_bytes = {}
    remaining = 0
    for service in ["soyspray-seagate-s3", *("soyspray-native-" + key + "-s3" for key in PORTS)]:
        props = dict(
            line.split("=", 1)
            for line in show(
                "systemctl",
                "show",
                service + ".service",
                "-p",
                "ActiveState",
                "-p",
                "MemoryCurrent",
                "-p",
                "MemoryMax",
            ).splitlines()
        )
        if props["ActiveState"] == "active":
            need(
                props["MemoryCurrent"].isdigit() and props["MemoryMax"].isdigit(),
                "Receiver accounting unavailable",
            )
            current, limit = int(props["MemoryCurrent"]), int(props["MemoryMax"])
            service_bytes[service] = current
            remaining += max(0, limit - current)
    if f"soyspray-native-{lane}-s3" not in service_bytes:
        remaining += GIB
    need(
        mem["MemAvailable"] >= remaining + (mem["MemTotal"] + 4) // 5,
        "Insufficient tested receiver memory headroom",
    )
    print(
        json.dumps(
            {
                **budget,
                **mem,
                "active_receiver_bytes": service_bytes,
                "future_memory_room_bytes": remaining,
            }
        )
    )


if __name__ == "__main__":
    main(*sys.argv[1:])
