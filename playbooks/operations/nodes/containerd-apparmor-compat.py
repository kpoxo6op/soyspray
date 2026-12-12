#!/usr/bin/env python3
"""Preserve containerd 2.3.5's enforced policy while fixing stacked-peer rules."""

import glob
import hashlib
import os
import subprocess
import sys
from pathlib import Path

CONTAINERD_SHA = "e30cea4b309dbfa7c312227b4f251f7f06001494e96762aedb8b4942edd806ba"
NERDCTL_SHA = "8ff969c88915a650d88d9dd59fba179fab786d86828a349d45ad1d060b6262c0"
BASE_SHA = "ef42c05dd6c5fde5a28c5746f3babb4539efcc02379de35e4cdb0a41b1862092"
NAME = "cri-containerd.apparmor.d"
ROOT = Path("/var/lib/soyspray-apparmor-compat")


def need(ok, message):
    if not ok:
        raise RuntimeError(message)


def cmd(*args, input_bytes=None):
    return subprocess.check_output(args, input=input_bytes, timeout=30)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def compile_policy(source):
    compressed = cmd("apparmor_parser", "-S", "-K", input_bytes=source)
    need(compressed[8:12] == bytes.fromhex("28b52ffd"), "Unexpected compiled policy format")
    return cmd("zstd", "-dc", input_bytes=compressed[8:])


def loaded():
    entries = [
        line
        for line in Path("/sys/kernel/security/apparmor/profiles").read_text().splitlines()
        if line.startswith(NAME + " ")
    ]
    need(len(entries) <= 1, "Multiple containerd AppArmor profiles")
    if not entries:
        return None
    need(entries == [NAME + " (enforce)"], "Containerd AppArmor profile is not enforced")
    paths = glob.glob("/sys/kernel/security/apparmor/policy/profiles/" + NAME + ".*/raw_data")
    need(len(paths) == 1, "Cannot establish the loaded profile identity")
    return Path(paths[0]).read_bytes()


def main():
    mode, target, allow_absent = sys.argv[1:4]
    need(os.geteuid() == 0 and mode in ("inspect", "apply"), "Root and supported action required")
    need(
        target in ("node-0", "node-1", "node-2") and os.uname().nodename == target,
        "Unexpected target host",
    )
    release = Path("/etc/os-release").read_text()
    need(
        'VERSION_ID="26.04"' in release or "VERSION_ID=26.04" in release,
        "This compatibility fix applies only to Ubuntu 26.04",
    )
    need(
        Path("/proc/sys/kernel/apparmor_restrict_unprivileged_unconfined").read_text().strip()
        == "1",
        "Expected AppArmor restriction is not active",
    )
    need(
        digest(Path("/usr/local/bin/containerd").read_bytes()) == CONTAINERD_SHA
        and digest(Path("/usr/local/bin/nerdctl").read_bytes()) == NERDCTL_SHA,
        "Runtime binaries differ from the pinned containerd 2.3.5 release",
    )
    need(
        cmd("systemctl", "is-active", "containerd").strip() == b"active", "containerd is not active"
    )
    pid = int(cmd("systemctl", "show", "-p", "MainPID", "--value", "containerd").strip())
    need(
        pid > 0 and Path(f"/proc/{pid}/attr/current").read_text().strip() == "unconfined",
        "Containerd daemon profile changed",
    )
    generated = cmd("nerdctl", "apparmor", "inspect").replace(b"nerdctl-default", NAME.encode())
    need(digest(generated) == BASE_SHA, "Generated upstream baseline differs from verified source")
    signal = b"  signal (send,receive) peer=cri-containerd.apparmor.d,"
    ptrace = b"  ptrace (trace,tracedby,read,readby) peer=cri-containerd.apparmor.d,"
    need(
        generated.count(signal) == generated.count(ptrace) == 1,
        "Unexpected upstream rule structure",
    )
    modified = generated.replace(
        signal, signal + b"\n  signal (send,receive) peer=cri-containerd.apparmor.d//&unconfined,"
    )
    modified = modified.replace(
        ptrace,
        ptrace
        + b"\n  ptrace (trace,tracedby,read,readby) peer=cri-containerd.apparmor.d//&unconfined,",
    )
    before, after = compile_policy(generated), compile_policy(modified)
    current = loaded()
    if current == after:
        print(f"{target}: enforced stacked-peer policy already verified")
        return
    need(
        current == before
        or (current is None and allow_absent == "true" and target in ("node-0", "node-1")),
        "Loaded containerd policy differs from exact upstream baseline or is unexpectedly absent",
    )
    if mode == "inspect":
        print(f"{target}: exact baseline verified; narrow stacked-peer update is pending")
        return
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    need(
        ROOT.stat().st_uid == 0 and ROOT.stat().st_mode & 0o077 == 0,
        "Private policy directory is unsafe",
    )
    for name, contents in (("baseline.profile", generated), ("stacked-peer.profile", modified)):
        path = ROOT / name
        if path.exists():
            need(
                path.is_file() and path.stat().st_uid == 0 and path.read_bytes() == contents,
                f"Preserved {name} differs",
            )
        else:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(contents)
                f.flush()
                os.fsync(f.fileno())
    directory = os.open(ROOT, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    need(loaded() == current, "Loaded policy changed during inspection; no update issued")
    # Reload only the exact profile; an absent profile can be installed before
    # rejoin once the pinned runtime is running. No runtime restart is involved.
    cmd("apparmor_parser", "-r" if current is not None else "-a", "-K", input_bytes=modified)
    need(loaded() == after, "Enforced patched policy does not match the verified compilation")
    need(
        Path("/proc/sys/kernel/apparmor_restrict_unprivileged_unconfined").read_text().strip()
        == "1",
        "AppArmor restriction unexpectedly changed",
    )
    print(f"{target}: enforced stacked-peer policy installed and verified")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc)) from exc
