"""Node-1 application checks on one signed, independently restored ext4 image."""

import argparse
import json
import os
import re
import resource
import shutil
import signal
import socket
import stat
import subprocess
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path

import apps_books
import apps_databases

MIB = 2**20
GIB = 2**30
CLAIMS = (
    "obsidian-livesync-couchdb-rescue-longhorn",
    "dispatcharr-data",
    "lazylibrarian-books",
    "redis-data-redis-master-0",
)
NERD = ["nerdctl", "--namespace", "k8s.io"]


def need(ok):
    if not ok:
        raise ValueError("Detached proof invariant failed")


def run(args, *, data=None, timeout=15, check=True):
    r = subprocess.run(
        args,
        input=data,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=timeout,
        check=False,
    )
    if check:
        need(r.returncode == 0)
    return r


def bounded_stdout(args, data, limit):
    with subprocess.Popen(
        args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    ) as proc:
        try:
            proc.stdin.write(data)
            proc.stdin.close()
            response = proc.stdout.read(limit + 1)
            need(len(response) <= limit)
            need(proc.wait(timeout=25) == 0)
            return response
        finally:
            if proc.poll() is None:
                proc.kill()


def mounts(root, scratch):
    need(
        os.geteuid() == 0
        and socket.gethostname().split(".")[0] == "node-1"
        and root.resolve() == root
        and scratch.resolve() == scratch
        and root.is_relative_to("/run")
        and scratch.is_relative_to("/run")
        and not root.is_relative_to(scratch)
        and not scratch.is_relative_to(root)
        and not list(scratch.iterdir())
    )
    for directory, fstype, required in [
        (root, "ext4", {"ro", "nosuid", "nodev", "noexec"}),
        (scratch, "tmpfs", {"rw", "nosuid", "nodev", "noexec"}),
    ]:
        source, actual, options = (
            run(["findmnt", "-rnM", str(directory), "-o", "SOURCE,FSTYPE,OPTIONS"])
            .stdout.decode()
            .split()
        )
        options = set(options.split(","))
        need(actual == fstype and required <= options)
        if directory == root:
            need(
                re.fullmatch(r"/dev/loop[0-9]+", source)
                and options & {"noload", "norecovery"}
                and run(["blockdev", "--getro", source]).stdout.strip() == b"1"
            )
    fs = os.statvfs(scratch)
    meta = scratch.lstat()
    mem = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
    need(
        0 < fs.f_blocks * fs.f_frsize <= 2 * GIB
        and meta.st_uid == 0
        and stat.S_IMODE(meta.st_mode) == 0o700
        and int(mem["SwapTotal"].split()[0]) == 0
        and int(mem["MemAvailable"].split()[0]) * 1024 >= 17 * GIB
    )


def regular_files(root, skip_root=()):
    dev = root.stat().st_dev
    count = 0

    def error(_):
        raise ValueError("Unreadable tree")

    for directory, subdirs, files in os.walk(root, topdown=True, onerror=error, followlinks=False):
        here = Path(directory)
        if here == root:
            subdirs[:] = [n for n in subdirs if n != "lost+found" and n not in skip_root]
            files[:] = [n for n in files if n not in skip_root]
        directories = set(subdirs)
        for name in subdirs + files:
            path = here / name
            meta = path.lstat()
            count += 1
            need(count <= 100000 and meta.st_dev == dev and not path.is_symlink())
            if name in directories:
                need(stat.S_ISDIR(meta.st_mode))
            else:
                need(stat.S_ISREG(meta.st_mode))
                yield path, meta.st_size


def copy_tree(root, dest, uid, excluded=()):
    need(root.resolve() == root and root.is_dir() and not dest.exists())
    dest.mkdir(mode=0o700)
    total = 0
    for f, size in regular_files(root, skip_root=excluded):
        rel = f.relative_to(root)
        if str(rel) in excluded:
            continue
        total += size
        space = os.statvfs(dest)
        need(total <= 1400 * MIB and space.f_bavail * space.f_frsize > size + 256 * MIB)
        out = dest / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        with f.open("rb") as src, out.open("xb") as dst:
            shutil.copyfileobj(src, dst, MIB)
        need(out.stat().st_size == size)
    # PGDATA needs empty directories too. Only create checked non-symlink dirs.
    for here, dirs, _ in os.walk(root):
        if Path(here) == root:
            dirs[:] = [n for n in dirs if n != "lost+found"]
        for n in dirs:
            path = Path(here) / n
            need(not path.is_symlink() and path.lstat().st_dev == root.stat().st_dev)
            (dest / path.relative_to(root)).mkdir(exist_ok=True)
    for here, _dirs, files in os.walk(dest):
        os.chown(here, uid, uid)
        os.chmod(here, 0o700)
        for n in files:
            path = Path(here) / n
            os.chown(path, uid, uid)
            os.chmod(path, 0o600)
    return total


@contextmanager
def isolated(image, uid, work, mount_args, entry, args, environment=()):
    _, digest = image.split("@sha256:")
    raw = run(NERD + ["image", "inspect", "--format", "{{json .RepoDigests}}", digest]).stdout
    need(image in json.loads(raw))
    token = uuid.uuid4().hex
    name = "soyspray-mirror-app-" + token
    flags = [
        "--name",
        name,
        "--label",
        "soyspray.mirror.app=" + token,
        "--pull=never",
        "--network=none",
        "--read-only",
        "--user",
        f"{uid}:{uid}",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--memory=1g",
        "--memory-swap=1g",
        "--cpus=1",
        "--pids-limit=256",
        "--ulimit",
        "core=0:0",
        "--log-driver=none",
        "--tmpfs",
        "/tmp:rw,nosuid,nodev,noexec,size=32m",
        "--workdir",
        "/w",
        "-v",
        str(work) + ":/w:rw",
        *mount_args,
    ]
    for value in environment:
        flags += ["--env", value]
    try:
        run(NERD + ["create", *flags, "--entrypoint", entry, digest, *args], timeout=35)
        run(NERD + ["start", name], timeout=25)
        yield name
    finally:
        inspected = run(
            NERD
            + [
                "container",
                "inspect",
                "--format",
                '{{index .Config.Labels "soyspray.mirror.app"}}',
                name,
            ],
            check=False,
        )
        if inspected.returncode == 0:
            need(inspected.stdout.decode().strip() == token)
            run(NERD + ["rm", "-f", name], timeout=25)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("claim", choices=CLAIMS)
    parser.add_argument("source", type=Path)
    parser.add_argument("scratch", type=Path)
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_AS, (1536 * MIB, 1536 * MIB))

    def expired(*_):
        raise TimeoutError

    signal.signal(signal.SIGALRM, expired)
    signal.signal(signal.SIGTERM, expired)
    signal.alarm(260)
    report = {"claim": args.claim, "verified": False, "failed_stage": 1}
    try:
        mounts(args.source, args.scratch)
        report["failed_stage"] = 2
        if args.claim == "lazylibrarian-books":
            report.update(apps_books.check(args.source, regular_files, report))
        elif args.claim == "redis-data-redis-master-0":
            import redis_verify

            report.update(redis_verify.prove(args.source, args.scratch, report))
            need(report.get("tail_repair_checked") is True and report.get("tail_repair_bytes") == 0)
        else:
            uid = 5984 if args.claim == CLAIMS[0] else 26
            work = args.scratch / "work"
            work.mkdir(mode=0o700)
            os.chown(work, uid, uid)
            program = apps_databases.obsidian if uid == 5984 else apps_databases.dispatcharr
            program(sys.modules[__name__], args.source, work, report)
        report["whole_application_verified"] = False
        report["verified"] = bool(report.get("all_note_data_verified", True))
        report["failed_stage"] = 0 if report["verified"] else 6
    except (
        OSError,
        ValueError,
        RuntimeError,
        LookupError,
        TimeoutError,
        subprocess.SubprocessError,
        ImportError,
    ) as exc:
        # Private exception text may contain identifiers or query results.
        if isinstance(exc, OSError):
            report["os_errno"] = exc.errno or 0
        if isinstance(exc, subprocess.CalledProcessError):
            report["command_exit"] = exc.returncode
        report["timed_out"] = isinstance(exc, (TimeoutError, subprocess.TimeoutExpired))
    except Exception:
        # Never emit traceback, SQL, paths, or document content on the receipt channel.
        pass
    finally:
        signal.alarm(0)
    print(json.dumps(report, separators=(",", ":")))
    return 0 if report["verified"] else 1


if __name__ == "__main__":
    sys.exit(main())
