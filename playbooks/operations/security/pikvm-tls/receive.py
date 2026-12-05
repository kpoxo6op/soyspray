#!/usr/bin/env python3
"""Restricted SSH command for the two PiKVM nginx TLS files."""

import contextlib
import fcntl
import hashlib
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HOST = "pikvm.soyspray.vip"
TLS = Path("/etc/kvmd/nginx/ssl")
STORE = TLS / "soyspray"
CURRENT = STORE / "current"
FILES = ("server.crt", "server.key")


def call(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


@contextlib.contextmanager
def writable_root():
    options = subprocess.check_output(["findmnt", "-n", "-o", "VFS-OPTIONS", "/"], text=True)
    readonly = "ro" in options.strip().split(",")
    if readonly:
        call("mount", "-o", "remount,rw", "/")
    try:
        yield
    finally:
        os.sync()
        if readonly:
            call("mount", "-o", "remount,ro", "/")


def link(path, target):
    temp = path.with_name("." + path.name + ".next")
    temp.unlink(missing_ok=True)
    temp.symlink_to(target)
    os.replace(temp, path)


def validate(stage):
    cert, key = (stage / name for name in FILES)
    chain = cert.read_bytes()
    end = b"-----END CERTIFICATE-----"
    split = chain.index(end) + len(end)
    leaf, intermediates = stage / "leaf.pem", stage / "chain.pem"
    leaf.write_bytes(chain[:split] + b"\n")
    intermediates.write_bytes(chain[split:])
    call(
        "openssl",
        "verify",
        "-purpose",
        "sslserver",
        "-verify_hostname",
        HOST,
        "-untrusted",
        str(intermediates),
        str(leaf),
        stdout=subprocess.DEVNULL,
    )
    call(
        "openssl",
        "x509",
        "-in",
        str(leaf),
        "-noout",
        "-checkend",
        "864000",
        stdout=subprocess.DEVNULL,
    )
    sans = subprocess.check_output(
        ["openssl", "x509", "-in", str(leaf), "-noout", "-ext", "subjectAltName"], text=True
    ).splitlines()
    if len(sans) != 2 or sans[1].strip() != "DNS:" + HOST:
        raise ValueError("Certificate must be dedicated to the PiKVM hostname")
    ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(cert, key)
    return ssl.PEM_cert_to_DER_cert(leaf.read_text())


def original():
    for name in FILES:
        path = TLS / name
        if path.is_symlink() and os.readlink(path) != "soyspray/current/" + name:
            raise RuntimeError("Unrecognized nginx TLS link")
        if not path.is_file():
            raise RuntimeError("Missing existing nginx TLS file")
    if not CURRENT.is_symlink():
        # Publish the old pair before migrating either public path.
        with tempfile.TemporaryDirectory(dir=STORE) as tmp:
            pair = Path(tmp) / "original"
            pair.mkdir(mode=0o700)
            for name in FILES:
                shutil.copyfile(TLS / name, pair / name)
            if not (STORE / "original").exists():
                pair.rename(STORE / "original")
        link(CURRENT, "original")
    for name in FILES:
        if not (TLS / name).is_symlink():
            link(TLS / name, "soyspray/current/" + name)
    return os.readlink(CURRENT)


def restart_and_verify(expected):
    call("systemctl", "reload-or-restart", "kvmd-nginx.service")
    context = ssl.create_default_context()
    for _ in range(15):
        try:
            with socket.create_connection(("127.0.0.1", 443), timeout=2) as sock:
                with context.wrap_socket(sock, server_hostname=HOST) as stream:
                    if stream.getpeercert(binary_form=True) == expected:
                        return
        except OSError:
            pass
        time.sleep(1)
    raise RuntimeError("Nginx failed to serve the new certificate")


def install(stage, expected):
    generation = hashlib.sha256(expected).hexdigest()
    with writable_root():
        STORE.mkdir(mode=0o700, exist_ok=True)
        previous = original()
        target = STORE / generation
        if not target.exists():
            with tempfile.TemporaryDirectory(dir=STORE) as tmp:
                pair = Path(tmp) / "pair"
                pair.mkdir(mode=0o700)
                for name in FILES:
                    shutil.copyfile(stage / name, pair / name)
                pair.rename(target)
        os.sync()
        link(CURRENT, generation)
        try:
            restart_and_verify(expected)
        except Exception:
            link(CURRENT, previous)
            call("systemctl", "restart", "kvmd-nginx.service")
            raise
        for item in STORE.iterdir():
            if (
                len(item.name) == 64
                and all(c in "0123456789abcdef" for c in item.name)
                and item.name not in (generation, previous)
                and not item.is_symlink()
            ):
                shutil.rmtree(item)


def main():
    if os.geteuid() or not (Path("/etc/kvmd").is_dir() and TLS.is_dir()):
        raise RuntimeError("PiKVM root environment required")
    os.umask(0o077)
    raw = sys.stdin.buffer.read(65537)
    if len(raw) > 65536:
        raise ValueError("TLS payload exceeds limit")
    data = json.loads(raw)
    if set(data) != {"cert", "key"}:
        raise ValueError("Unexpected TLS payload")
    with open("/run/soyspray-pikvm-tls.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with tempfile.TemporaryDirectory(dir="/run") as tmp:
            stage = Path(tmp)
            (stage / "server.crt").write_text(data["cert"])
            (stage / "server.key").write_text(data["key"])
            install(stage, validate(stage))


if __name__ == "__main__":
    main()
