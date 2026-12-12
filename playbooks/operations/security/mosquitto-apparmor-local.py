#!/usr/bin/env python3
"""Preserve Ubuntu's enforced Mosquitto profile with one observed read rule."""

import glob
import hashlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path

BASE = Path("/etc/apparmor.d/mosquitto")
LOCAL = Path("/etc/apparmor.d/local/mosquitto")
BASE_SHA = "e3f0cbc5bdfbf23180ddd51a340e338f7ce1021f7a6039a479429bf055768eab"
OLD_RULE = b"  /etc/ssl/libressl.cnf r,\n"
CONFIG_RULE = OLD_RULE + b"  /mosquitto/config/..*/mosquitto.conf r,\n"
RULE = CONFIG_RULE + (
    b"  /mosquitto/data/mosquitto.db rwk,\n"
    b"  /mosquitto/data/mosquitto.db.new rwk,\n"
    b"  /mosquitto/log/mosquitto.log w,\n"
)


def need(ok, why):
    if not ok:
        raise RuntimeError(why)


def command(*args, input_bytes=None):
    return subprocess.check_output(args, input=input_bytes, timeout=30)


def compiled():
    blob = command("apparmor_parser", "-S", "-K", str(BASE))
    need(blob[8:12] == bytes.fromhex("28b52ffd"), "Unexpected compiled profile format")
    return command("zstd", "-dc", input_bytes=blob[8:])


def loaded():
    entries = [
        line
        for line in Path("/sys/kernel/security/apparmor/profiles").read_text().splitlines()
        if line.startswith("mosquitto ")
    ]
    need(entries == ["mosquitto (enforce)"], "Mosquitto profile is not uniquely enforced")
    paths = glob.glob("/sys/kernel/security/apparmor/policy/profiles/mosquitto.*/raw_data")
    need(len(paths) == 1, "Cannot identify loaded Mosquitto policy")
    return Path(paths[0]).read_bytes()


def main():
    mode, target = sys.argv[1:3]
    need(os.geteuid() == 0 and mode in ("inspect", "apply"), "Root and supported action required")
    need(
        target in ("node-0", "node-1", "node-2") and os.uname().nodename == target,
        "Unexpected target host",
    )
    release = Path("/etc/os-release").read_text()
    need('VERSION_ID="26.04"' in release or "VERSION_ID=26.04" in release, "Ubuntu 26.04 required")
    need(
        BASE.is_file()
        and BASE.stat().st_uid == 0
        and hashlib.sha256(BASE.read_bytes()).hexdigest() == BASE_SHA,
        "Distro Mosquitto profile differs from the verified baseline",
    )
    need(
        LOCAL.parent.is_dir()
        and LOCAL.parent.stat().st_uid == 0
        and not LOCAL.parent.stat().st_mode & 0o022,
        "Local profile directory is unsafe",
    )
    if LOCAL.exists():
        need(
            LOCAL.is_file()
            and LOCAL.stat().st_uid == 0
            and LOCAL.read_bytes() in (OLD_RULE, CONFIG_RULE, RULE),
            "Existing local Mosquitto policy differs",
        )
    before = compiled()
    need(loaded() == before, "Loaded policy differs from the exact on-disk profile")
    if LOCAL.exists() and LOCAL.read_bytes() == RULE:
        print(f"{target}: enforced Mosquitto local read rules already verified")
        return
    if mode == "inspect":
        print(f"{target}: enforced distro baseline verified; exact read rule pending")
        return
    need(loaded() == before, "Policy changed during inspection")
    fd, temporary = tempfile.mkstemp(prefix=".mosquitto-", dir=LOCAL.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            os.fchmod(f.fileno(), 0o644)
            f.write(RULE)
            f.flush()
            os.fsync(f.fileno())
        if LOCAL.exists():
            need(
                LOCAL.read_bytes() in (OLD_RULE, CONFIG_RULE),
                "Local policy changed during inspection",
            )
        os.replace(temporary, LOCAL)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    directory = os.open(LOCAL.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    after = compiled()
    command("apparmor_parser", "-r", "-K", str(BASE))
    need(loaded() == after, "Reloaded enforced Mosquitto policy differs from compilation")
    print(f"{target}: exact Mosquitto read rule installed; profile remains enforced")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc)) from exc
