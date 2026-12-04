"""Build a standard PAX tar of one stable registered CSI root, with bounded in-memory staging."""

import io
import json
import os
import stat
import tarfile
from contextlib import contextmanager
from pathlib import PurePosixPath

MIB = 1024**2
FILE_LIMIT = 16 * MIB
TAR_LIMIT = 24 * MIB
SOCKET = "qBittorrent/ipc-socket"


class Refused(ValueError):
    pass


def need(ok, why):
    if not ok:
        raise Refused(why)


DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


@contextmanager
def open_relative(root, rel, flags):
    fd = os.dup(root)
    try:
        parts = PurePosixPath(rel).parts
        for i, part in enumerate(parts):
            need(part not in (".", "..") and "/" not in part, "Invalid relative path")
            child = os.open(part, flags if i == len(parts) - 1 else DIR, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def paths(root, claim):
    rootdev = os.fstat(root).st_dev
    result = {}
    total = 0

    def visit(parent, name, rel):
        nonlocal total
        s = os.stat(name, dir_fd=parent, follow_symlinks=False)
        need(
            s.st_dev == rootdev
            and not os.listxattr(f"/proc/self/fd/{parent}/{name}", follow_symlinks=False)
            and len(result) < 2048,
            "Source contains an unsupported mount, attribute or entry count",
        )
        need(
            stat.S_ISDIR(s.st_mode)
            or (stat.S_ISREG(s.st_mode) and s.st_nlink == 1)
            or (
                claim == "qbittorrent-config"
                and rel == SOCKET
                and stat.S_ISSOCK(s.st_mode)
                and s.st_nlink == 1
            ),
            "Source contains an unsupported inode",
        )
        need(
            rel == "." or (len(rel.encode()) <= 768 and all(ord(c) >= 32 for c in rel)),
            "Unexpected path",
        )
        result[rel] = (
            s.st_ino,
            s.st_mode,
            s.st_uid,
            s.st_gid,
            s.st_size,
            s.st_mtime_ns,
            s.st_ctime_ns,
        )
        if stat.S_ISDIR(s.st_mode):
            with open_relative(parent, name, DIR) as child:
                st = os.fstat(child)
                need((st.st_dev, st.st_ino) == (rootdev, s.st_ino), "Directory changed")
                for item in sorted(os.listdir(child)):
                    if rel == "." and item == "lost+found":
                        continue
                    visit(child, item, item if rel == "." else rel + "/" + item)
        else:
            total += s.st_size
            need(total <= FILE_LIMIT, "Source exceeds profile's byte budget")

    visit(root, ".", ".")
    return result


def capture(root, claim):
    start = paths(root, claim)
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w", format=tarfile.PAX_FORMAT) as tf:
        for rel, entry in start.items():
            inode, mode, uid, gid, length, mtime, ctime = entry
            if stat.S_ISSOCK(mode):
                continue
            info = tarfile.TarInfo(rel)
            info.type = tarfile.DIRTYPE if stat.S_ISDIR(mode) else tarfile.REGTYPE
            info.size = 0 if info.isdir() else length
            info.uid = uid
            info.gid = gid
            info.mode = stat.S_IMODE(mode)
            info.mtime = mtime // 10**9
            info.pax_headers = {"mtime": f"{mtime // 10**9}.{mtime % 10**9:09d}"}
            if rel == "." and SOCKET in start:
                item = start[SOCKET]
                info.pax_headers["SOYSPRAY.transient-socket"] = json.dumps(
                    {
                        "path": SOCKET,
                        "mode": item[1],
                        "uid": item[2],
                        "gid": item[3],
                        "mtime_ns": item[5],
                    },
                    sort_keys=True,
                )
            if info.isdir():
                tf.addfile(info)
            else:
                with (
                    open_relative(root, rel, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK) as fd,
                    os.fdopen(fd, "rb", closefd=False) as stream,
                ):
                    st = os.fstat(fd)
                    need(
                        (st.st_dev, st.st_ino, st.st_mode, st.st_size, st.st_ctime_ns)
                        == (os.fstat(root).st_dev, inode, mode, length, ctime),
                        "Source file changed while opening",
                    )
                    tf.addfile(info, stream)
            need(out.tell() <= TAR_LIMIT, "Archive exceeds size limit")
    need(start == paths(root, claim) and out.tell() <= TAR_LIMIT, "Source changed during capture")
    return out.getvalue()


def extract(data, dest, claim):
    need(
        0 < len(data) <= TAR_LIMIT and not list(dest.iterdir()),
        "Expected bounded archive and empty restore",
    )
    seen = set()
    total = files = 0
    socket_metadata = False
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as tf:
        for obj in tf:
            name = obj.name
            path = PurePosixPath(name)
            need(
                name not in seen
                and len(seen) < 2048
                and name == str(path)
                and not path.is_absolute()
                and ".." not in path.parts
                and all(ord(c) >= 32 for c in name)
                and (obj.isdir() or obj.isfile())
                and not obj.sparse
                and (name != "." or obj.isdir()),
                "Invalid archive entry",
            )
            seen.add(name)
            if "SOYSPRAY.transient-socket" in obj.pax_headers:
                s = json.loads(obj.pax_headers["SOYSPRAY.transient-socket"])
                need(
                    name == "."
                    and claim == "qbittorrent-config"
                    and s["path"] == SOCKET
                    and stat.S_ISSOCK(s["mode"]),
                    "Unexpected runtime socket metadata",
                )
                socket_metadata = True
            target = dest / name
            if obj.isdir():
                target.mkdir(mode=0o700, parents=True, exist_ok=True)
            else:
                total += obj.size
                files += 1
                need(total <= FILE_LIMIT and obj.size >= 0, "Expanded source exceeds limit")
                with tf.extractfile(obj) as src, target.open("xb") as dst:
                    dst.write(src.read(obj.size + 1))
                need(target.stat().st_size == obj.size, "Truncated member")
    need("." in seen, "Source root missing")
    return {
        "files": files,
        "file_bytes": total,
        "entries": len(seen),
        "runtime_socket_metadata": socket_metadata,
    }
