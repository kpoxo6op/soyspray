"""Opt-in node-1 native rehearsal using newly created synthetic files in tmpfs only."""

import argparse
import fcntl
import json
import os
import re
import socket
import stat
import sys
import tempfile
import zipfile
from pathlib import Path

import apps_databases as db
import apps_verify as h


def checked_exit(name):
    def done():
        raw = h.run(h.NERD + ["container", "inspect", "--format", "{{json .State}}", name]).stdout
        state = json.loads(raw)
        if state["Status"] == "exited":
            h.need(state["ExitCode"] == 0)
            return True
        return False

    db.poll(done)


def generate_pg(root, work):
    data = root / "db"
    data.mkdir(mode=0o700)
    os.chown(data, 26, 26)
    mount = ["-v", str(data) + ":/var/lib/postgresql/data:rw"]
    env = ["HOME=/w", "TMPDIR=/w"]
    with h.isolated(
        db.PG,
        26,
        work,
        mount,
        db.BINDIR + "initdb",
        ["-D", "/var/lib/postgresql/data", "-U", "dispatch", "-A", "trust"],
        env,
    ) as name:
        checked_exit(name)
    with h.isolated(
        db.PG,
        26,
        work,
        mount,
        db.BINDIR + "postgres",
        [
            "-D",
            "/var/lib/postgresql/data",
            "-c",
            "listen_addresses=",
            "-c",
            "unix_socket_directories=/w",
        ],
        env,
    ) as name:

        def sql(database, q, check=True):
            return h.run(
                h.NERD
                + [
                    "exec",
                    name,
                    db.BINDIR + "psql",
                    "-XAtqw",
                    "-v",
                    "ON_ERROR_STOP=1",
                    "-h",
                    "/w",
                    "-U",
                    "dispatch",
                    "-d",
                    database,
                    "-c",
                    q,
                ],
                check=check,
            )

        db.poll(lambda: sql("postgres", "SELECT 1", False).stdout.strip() == b"1")
        sql("postgres", "CREATE DATABASE fixture")
        sql(
            "fixture",
            "CREATE TABLE dispatcharr_channels_channel(id int primary key);CREATE TABLE dispatcharr_channels_stream(id int primary key,url text,m3u_account_id int);"
            "CREATE TABLE m3u_m3uaccount(id int primary key);CREATE TABLE dispatcharr_channels_channelstream(channel_id int,stream_id int);"
            "INSERT INTO dispatcharr_channels_channel VALUES(1);INSERT INTO m3u_m3uaccount VALUES(1);"
            "INSERT INTO dispatcharr_channels_stream VALUES(1,'https://example.invalid/synthetic',1);INSERT INTO dispatcharr_channels_channelstream VALUES(1,1)",
        )
        h.run(h.NERD + ["stop", "--time", "10", name])
    (root / "sample.mp4").write_bytes(b"synthetic media bytes")


def generate_couch(root, work):
    os.chown(root, 5984, 5984)
    os.chmod(root, 0o750)
    cfg = work / "cfg"
    cfg.mkdir()
    os.chown(cfg, 5984, 5984)
    db.ownerfile(
        cfg / "99-proof.ini",
        "[admins]\nproof = synthetic-pass\n[couchdb]\nsingle_node = true\n[chttpd]\nbind_address = 127.0.0.1\n",
        5984,
    )
    db.ownerfile(work / ".erlang.cookie", "syntheticcookie", 5984, 0o400)
    mount = [
        "-v",
        str(root) + ":/opt/couchdb/data:rw",
        "-v",
        str(cfg) + ":/opt/couchdb/etc/local.d:rw",
    ]
    with h.isolated(
        db.COUCH, 5984, work, mount, "/opt/couchdb/bin/couchdb", [], ["HOME=/w", "ERL_FLAGS=+S 2:2"]
    ) as name:

        def api(method, path, payload=None, check=True):
            args = h.NERD + [
                "exec",
                "-i",
                name,
                "curl",
                "--noproxy",
                "*",
                "-fsS",
                "--max-time",
                "4",
                "--user",
                "proof:synthetic-pass",
                "-X",
                method,
            ]
            if payload is not None:
                args += ["-H", "Content-Type: application/json", "--data-binary", "@-"]
            return h.run(
                args + ["http://127.0.0.1:5984/" + path], data=payload, timeout=7, check=check
            )

        db.poll(lambda: api("GET", "_up", check=False).returncode == 0)
        api("PUT", "obsidian-main")
        docs = [
            {"_id": "sample", "type": "plain", "size": 3, "children": ["leaf"], "path": "fixture"},
            {"_id": "leaf", "type": "leaf", "data": "abc"},
        ]
        out = json.loads(
            api("POST", "obsidian-main/_bulk_docs", json.dumps({"docs": docs}).encode()).stdout
        )
        h.need(len(out) == 2 and all(o.get("ok") for o in out))
        api("POST", "obsidian-main/_ensure_full_commit", b"{}")
        h.run(h.NERD + ["stop", "--time", "10", name])


def synthetic(claim, base):
    data = base / "image.ext4"
    root = base / "source"
    scratch = base / "scratch"
    work = base / "seed"
    for d in (root, scratch, work):
        d.mkdir(mode=0o700)
    uid = 5984 if claim == h.CLAIMS[0] else 26
    os.chown(work, uid, uid)
    with data.open("xb") as handle:
        handle.truncate(192 * h.MIB)
    h.need(
        data.lstat().st_nlink == 1
        and stat.S_ISREG(data.lstat().st_mode)
        and h.run(["findmnt", "-rnM", str(base), "-o", "FSTYPE"]).stdout.strip() == b"tmpfs"
    )
    h.run(["mkfs.ext4", "-q", "-F", str(data)], timeout=20)
    loop = None
    source_mounted = False
    scratch_mounted = False

    def attach(readonly):
        flags = ["--read-only"] if readonly else []
        dev = h.run(["losetup", "--find", "--show", *flags, str(data)]).stdout.decode().strip()
        h.need(re.fullmatch(r"/dev/loop[0-9]+", dev))
        return dev

    def detach(dev):
        mapped = (
            h.run(["losetup", "--noheadings", "--output", "BACK-FILE", dev]).stdout.decode().strip()
        )
        h.need(mapped == str(data))
        h.run(["losetup", "-d", dev])

    try:
        loop = attach(False)
        h.run(["mount", "-t", "ext4", "-o", "nodev,nosuid,noexec", loop, str(root)])
        source_mounted = True
        if claim == h.CLAIMS[0]:
            generate_couch(root, work)
        elif claim == h.CLAIMS[1]:
            generate_pg(root, work)
        else:
            with zipfile.ZipFile(root / "sample.epub", "w") as archive:
                archive.writestr("mimetype", b"application/epub+zip")
                archive.writestr(
                    "META-INF/container.xml",
                    b'<container><rootfile full-path="package.opf"/></container>',
                )
                archive.writestr("package.opf", b"<package/>")
        h.run(["umount", str(root)])
        source_mounted = False
        detach(loop)
        loop = None
        loop = attach(True)
        h.run(["mount", "-t", "ext4", "-o", "ro,noload,nosuid,nodev,noexec", loop, str(root)])
        source_mounted = True
        h.run(
            [
                "mount",
                "-t",
                "tmpfs",
                "-o",
                "size=1G,mode=0700,nodev,nosuid,noexec",
                "app-fixture-check",
                str(scratch),
            ]
        )
        scratch_mounted = True
        proc = h.run(
            [
                sys.executable,
                "-E",
                "-s",
                "-B",
                str(Path(__file__).with_name("apps_verify.py")),
                claim,
                str(root),
                str(scratch),
            ],
            timeout=285,
            check=False,
        )
        receipt = json.loads(proc.stdout)
        print(json.dumps(receipt, sort_keys=True), flush=True)
        h.need(proc.returncode == 0 and receipt["verified"] and receipt["claim"] == claim)
    finally:
        if scratch_mounted:
            h.run(["umount", str(scratch)])
        if source_mounted:
            h.run(["umount", str(root)])
        if loop:
            detach(loop)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--node1-synthetic", required=True, choices=h.CLAIMS)
    args = parser.parse_args()
    h.need(
        os.geteuid() == 0
        and socket.gethostname().split(".")[0] == "node-1"
        and len(Path("/proc/swaps").read_text().splitlines()) == 1
    )
    mem = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
    h.need(int(mem["MemAvailable"].split()[0]) * 1024 >= 18 * h.GIB)
    with open("/run/lock/soyspray-cnpg-home-pilot.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        base = Path(tempfile.mkdtemp(prefix="soyspray-app-synthetic-", dir="/run"))
        try:
            h.run(
                [
                    "mount",
                    "-t",
                    "tmpfs",
                    "-o",
                    "size=512m,mode=0700,nodev,nosuid,noexec",
                    "app-fixture-stage",
                    str(base),
                ]
            )
            try:
                synthetic(args.node1_synthetic, base)
            finally:
                h.run(["umount", str(base)])
        finally:
            base.rmdir()
    print("Synthetic filesystem and container resources released", flush=True)


if __name__ == "__main__":
    main()
