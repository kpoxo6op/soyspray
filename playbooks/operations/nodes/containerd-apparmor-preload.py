#!/usr/bin/env python3
"""Preload the pinned containerd policy before runtime and kubelet start."""

import glob
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

NAME = "cri-containerd.apparmor.d"
BASE_SHA = "ef42c05dd6c5fde5a28c5746f3babb4539efcc02379de35e4cdb0a41b1862092"
CONTAINERD_SHA = "e30cea4b309dbfa7c312227b4f251f7f06001494e96762aedb8b4942edd806ba"
NERDCTL_SHA = "8ff969c88915a650d88d9dd59fba179fab786d86828a349d45ad1d060b6262c0"
ROOT = Path("/var/lib/soyspray-apparmor-compat")
INSTALLED = Path("/usr/local/libexec/soyspray-containerd-apparmor-preload.py")
UNIT = Path("/etc/systemd/system/soyspray-containerd-apparmor-preload.service")
OLD_DROPIN = Path("/etc/systemd/system/containerd.service.d/30-soyspray-apparmor-compat.conf")
OLD_HOOK = b"[Service]\nExecStartPost=/usr/bin/python3 /usr/local/libexec/soyspray-containerd-apparmor-compat.py boot\n"
UNIT_TEXT = b"""[Unit]
Description=Preload the pinned containerd AppArmor stacked-peer compatibility policy
DefaultDependencies=no
After=local-fs.target apparmor.service
Before=containerd.service kubelet.service

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /usr/local/libexec/soyspray-containerd-apparmor-preload.py boot
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
"""


def need(ok, why):
    if not ok:
        raise RuntimeError(why)


def cmd(*args, input_bytes=None):
    return subprocess.check_output(args, input=input_bytes, timeout=30)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def compile_policy(source):
    blob = cmd("apparmor_parser", "-S", "-K", input_bytes=source)
    need(blob[8:12] == bytes.fromhex("28b52ffd"), "Unexpected AppArmor binary format")
    return cmd("zstd", "-dc", input_bytes=blob[8:])


def policies():
    source = (ROOT / "baseline.profile").read_bytes()
    need(digest(source) == BASE_SHA, "Pinned upstream policy source changed")
    signal = b"  signal (send,receive) peer=cri-containerd.apparmor.d,"
    ptrace = b"  ptrace (trace,tracedby,read,readby) peer=cri-containerd.apparmor.d,"
    need(source.count(signal) == source.count(ptrace) == 1, "Unexpected baseline rules")
    patched = source.replace(
        signal, signal + b"\n  signal (send,receive) peer=cri-containerd.apparmor.d//&unconfined,"
    )
    patched = patched.replace(
        ptrace,
        ptrace
        + b"\n  ptrace (trace,tracedby,read,readby) peer=cri-containerd.apparmor.d//&unconfined,",
    )
    return compile_policy(source), compile_policy(patched), patched


def loaded():
    entries = [
        line
        for line in Path("/sys/kernel/security/apparmor/profiles").read_text().splitlines()
        if line.startswith(NAME + " ")
    ]
    need(len(entries) <= 1, "Multiple containerd profiles")
    if not entries:
        return None
    need(entries == [NAME + " (enforce)"], "Containerd profile is not enforced")
    paths = glob.glob("/sys/kernel/security/apparmor/policy/profiles/" + NAME + ".*/raw_data")
    need(len(paths) == 1, "Cannot identify loaded containerd policy")
    return Path(paths[0]).read_bytes()


def write_owned(path, contents, mode):
    path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    need(
        path.parent.stat().st_uid == 0 and not path.parent.stat().st_mode & 0o022,
        "Unsafe installation directory",
    )
    if path.exists():
        need(
            path.is_file() and path.stat().st_uid == 0 and path.read_bytes() == contents,
            f"Existing {path.name} differs",
        )
        return
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(fd, "wb") as f:
        f.write(contents)
        f.flush()
        os.fsync(f.fileno())
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def enforce(before, after, patched):
    current = loaded()
    if current == after:
        return
    need(
        current is None or current == before, "Loaded policy differs from pinned upstream baseline"
    )
    need(loaded() == current, "Policy changed during inspection")
    cmd("apparmor_parser", "-r" if current is not None else "-a", "-K", input_bytes=patched)
    need(loaded() == after, "Patched enforced policy mismatch")


def main():
    mode = sys.argv[1]
    target = os.uname().nodename if mode == "boot" else sys.argv[2]
    absent = "true" if mode == "boot" else sys.argv[3]
    need(
        os.geteuid() == 0
        and target in ("node-0", "node-1", "node-2")
        and os.uname().nodename == target,
        "Unexpected host or privilege",
    )
    need(mode in ("install", "boot", "verify_boot", "verify_runtime"), "Unsupported action")
    rootstat = ROOT.stat()
    need(rootstat.st_uid == 0 and not rootstat.st_mode & 0o077, "Unsafe private policy directory")
    if mode == "install":
        need(target == "node-2" or absent == "true", "Target must be removed before install")
        need(digest((ROOT / "baseline.profile").read_bytes()) == BASE_SHA, "Baseline differs")
        write_owned(INSTALLED, Path(__file__).read_bytes(), 0o700)
        write_owned(UNIT, UNIT_TEXT, 0o644)
        cmd("systemctl", "daemon-reload")
        cmd("systemctl", "enable", UNIT.name)
        need(
            cmd("systemctl", "is-enabled", UNIT.name).strip() == b"enabled",
            "Preload unit not enabled",
        )
        if OLD_DROPIN.exists():
            need(
                OLD_DROPIN.is_file()
                and OLD_DROPIN.stat().st_uid == 0
                and OLD_DROPIN.read_bytes() == OLD_HOOK,
                "Unexpected previous hook",
            )
            OLD_DROPIN.unlink()
            cmd("systemctl", "daemon-reload")
        need(not OLD_DROPIN.exists(), "Previous hook still present")
        print(f"{target}: single early-boot preload unit enabled; runtime not restarted")
        return
    release = Path("/etc/os-release").read_text()
    if mode == "boot" and not ('VERSION_ID="26.04"' in release or "VERSION_ID=26.04" in release):
        print(f"{target}: preload not required on this OS")
        return
    need('VERSION_ID="26.04"' in release or "VERSION_ID=26.04" in release, "Ubuntu 26.04 required")
    need(
        Path("/proc/sys/kernel/apparmor_restrict_unprivileged_unconfined").read_text().strip()
        == "1",
        "Expected AppArmor restriction is not active",
    )
    before, after, patched = policies()
    if mode == "boot":
        enforce(before, after, patched)
        proof = json.dumps(
            {
                "boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                "policy_sha256": digest(after),
            }
        ).encode()
        tmp = ROOT / "preload-boot-proof.tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(proof)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, ROOT / "preload-boot-proof.json")
        directory = os.open(ROOT, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
        print(f"{target}: enforced policy preloaded for this boot")
        return
    need(loaded() == after, "Expected enforced patched profile not loaded")
    need(
        UNIT.read_bytes() == UNIT_TEXT
        and INSTALLED.read_bytes() == Path(__file__).read_bytes()
        and not OLD_DROPIN.exists(),
        "Preload unit differs or previous hook remains",
    )
    need(
        cmd("systemctl", "is-enabled", UNIT.name).strip() == b"enabled", "Preload unit not enabled"
    )
    if mode == "verify_boot":
        proof = json.loads((ROOT / "preload-boot-proof.json").read_text())
        need(
            proof
            == {
                "boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                "policy_sha256": digest(after),
            },
            "Boot-bound proof missing or stale",
        )
        need(
            cmd("systemctl", "is-active", UNIT.name).strip() == b"active",
            "Boot preload unit not active",
        )
    if mode == "verify_runtime":
        need(
            digest(Path("/usr/local/bin/containerd").read_bytes()) == CONTAINERD_SHA
            and digest(Path("/usr/local/bin/nerdctl").read_bytes()) == NERDCTL_SHA,
            "Rejoined runtime binaries differ from pinned release",
        )
        need(
            cmd("systemctl", "is-active", "containerd").strip() == b"active",
            "Containerd is not active",
        )
    print(f"{target}: {mode} verified")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc)) from exc
