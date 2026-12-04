"""Load a private Redis persistence copy on node-1 and read real keys over its local socket only."""

import argparse
import importlib
import os
import re
import resource
import socket
import stat
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "shared" if HERE.parent == Path("/opt") else HERE.parent / "mirror"))
app = importlib.import_module("apps_verify")

IMAGE = (
    "bitnamilegacy/redis@sha256:25bf63f3caf75af4628c0dfcf39859ad1ac8abe135be85e99699f9637b16dc28"
)
UID = 1001
BASE = "/opt/bitnami/redis/bin/"
MANIFEST = Path("appendonlydir/appendonly.aof.manifest")
LEGACY = Path("appendonly.aof")
SOCKET = ".redis-proof.sock"
SAMPLE = (
    "local k=redis.call('RANDOMKEY'); if not k then return 0 end; "
    "local v=redis.call('DUMP',k); if not v then return 0 end; return #v"
)


def members(root):
    manifest = root / MANIFEST
    if not manifest.exists():
        app.need((root / LEGACY).is_file() and not (root / LEGACY).is_symlink())
        return LEGACY, [LEGACY], LEGACY
    app.need(
        manifest.is_file() and not manifest.is_symlink() and 0 < manifest.stat().st_size <= 65536
    )
    with manifest.open("rb") as stream:
        text = stream.read(65537)
    app.need(len(text) <= 65536)
    parts = []
    active = []
    for line in text.splitlines():
        entry = re.fullmatch(
            rb"file (appendonly\.aof\.[0-9]+\.(?:base\.(?:rdb|aof)|incr\.aof)) seq ([0-9]+) type ([bih])",
            line,
        )
        app.need(entry and len(parts) < 256)
        rel = MANIFEST.parent / entry[1].decode("ascii")
        app.need(rel not in parts)
        # Redis can remove history files after committing a manifest.
        if entry[3] == b"h" and not (root / rel).exists():
            continue
        s = (root / rel).lstat()
        app.need(stat.S_ISREG(s.st_mode) and s.st_dev == root.stat().st_dev)
        parts.append(rel)
        if entry[3] != b"h":
            active.append(rel)
    app.need(active)
    return MANIFEST, [MANIFEST, *parts], active[-1]


def scalar(channel, *args):
    data = [str(x).encode("ascii") for x in args]
    channel.write(
        f"*{len(data)}\r\n".encode()
        + b"".join(f"${len(x)}\r\n".encode() + x + b"\r\n" for x in data)
    )
    # This probe requests only status strings and aggregate integers. No keys enter the transport.
    channel.flush()
    raw = channel.readline(160)
    if raw.startswith(b"-LOADING "):
        raise BlockingIOError("Loading isolated Redis")
    app.need(2 < len(raw) < 160 and raw.endswith(b"\r\n"))
    if raw.startswith(b":") and raw[1:-2].isdigit():
        return int(raw[1:-2])
    app.need(raw in (b"+OK\r\n", b"+PONG\r\n"))
    return raw[1:-2].decode()


def prove_keys(path):
    deadline = time.monotonic() + 90
    while True:
        try:
            with socket.socket(socket.AF_UNIX) as conn:
                conn.settimeout(5)
                conn.connect(str(path))
                with conn.makefile("rwb") as ch:
                    app.need(scalar(ch, "PING") == "PONG")
                    count = sampled = sampled_bytes = 0
                    for db in range(16):
                        app.need(scalar(ch, "SELECT", db) == "OK")
                        n = scalar(ch, "DBSIZE")
                        app.need(type(n) is int)
                        count += n
                        if n:
                            size = scalar(ch, "EVAL_RO", SAMPLE, 0)
                            app.need(type(size) is int)
                            if size:
                                sampled += 1
                                sampled_bytes += size
                    app.need(count > 0 and sampled > 0 and sampled_bytes > 0)
                    return {
                        "restored_keys": count,
                        "sampled_databases": sampled,
                        "read_real_values": True,
                    }
        except (ConnectionRefusedError, FileNotFoundError, TimeoutError, BlockingIOError):
            if time.monotonic() >= deadline:
                raise ValueError("Isolated Redis failed to start") from None
            time.sleep(0.25)


def prove(root, scratch):
    app.mounts(root, scratch)
    dest = scratch / "redis"
    app.copy_tree(root, dest, UID)
    target, objects, last = members(dest)
    original_sizes = {p: (dest / p).stat().st_size for p in objects}
    # Truncation is allowed by Redis only at an incomplete end-of-file on this private copy.
    # Never enable redis-check-aof --fix; malformed middle segments must stop the proof.
    shell = (
        "set -eu; if test -f /w/dump.rdb; then "
        + BASE
        + "redis-check-rdb /w/dump.rdb >/dev/null 2>&1; fi; "
        "exec "
        + BASE
        + 'redis-server --dir /w --appendonly yes --save "" --port 0 --unixsocket /w/'
        + SOCKET
        + " --unixsocketperm 700 --aof-load-truncated yes --auto-aof-rewrite-percentage 0 --logfile /dev/null"
    )
    with app.isolated(IMAGE, UID, dest, [], "/bin/sh", ["-ec", shell]) as name:
        report = prove_keys(dest / SOCKET)
        final_target, _, _ = members(dest)
        app.run(
            app.NERD
            + [
                "exec",
                name,
                "/bin/sh",
                "-ec",
                'exec "$1" "$2" >/dev/null 2>&1',
                "verify",
                BASE + "redis-check-aof",
                "/w/" + str(final_target),
            ],
            timeout=120,
        )
        # Legacy Redis can convert a previous single AOF into a new multipart base when loading.
        if final_target != target:
            app.need(target == LEGACY and final_target == MANIFEST)
            report["legacy_aof_upgraded"] = True
            report["tail_repair_checked"] = False
        else:
            changes = [p for p, size in original_sizes.items() if (dest / p).stat().st_size != size]
            app.need(
                not changes
                or changes == [last]
                and (dest / last).stat().st_size < original_sizes[last]
            )
            report["tail_repair_bytes"] = original_sizes[last] - (dest / last).stat().st_size
            report["tail_repair_checked"] = True
        return {"redis_started": True, "aof_integrity": True, **report}


def main():
    import json

    args = argparse.ArgumentParser()
    args.add_argument("source", type=Path)
    args.add_argument("scratch", type=Path)
    ns = args.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    print(json.dumps(prove(ns.source, ns.scratch), sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit("Detached Redis application verification did not pass.")
