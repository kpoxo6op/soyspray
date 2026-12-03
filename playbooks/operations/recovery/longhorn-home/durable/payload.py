"""Digest the entire mounted scratch tree. Emit aggregate evidence only."""

import hashlib
import json
import os
import stat
import sys
from pathlib import Path


def tree(root, limit, qbit_ipc=False):
    digest = hashlib.sha256(b"soyspray-durable-tree-v1\x00")
    canonical = hashlib.sha256(b"soyspray-longhorn-v110-csi-root-mtime-v1\x00")
    links = {}
    entries = files = total = 0
    rootdev = root.lstat().st_dev

    def field(value, canonical_value=None):
        for result, part in (
            (digest, value),
            (canonical, value if canonical_value is None else canonical_value),
        ):
            result.update(len(part).to_bytes(8, "big"))
            result.update(part)

    def visit(path, relative):
        nonlocal entries, files, total
        st = path.lstat()
        entries += 1
        if entries > 250000 or st.st_dev != rootdev:
            raise ValueError("Tree exceeds bounded scope")
        field(relative)
        identity = f"{st.st_mode}/{st.st_uid}/{st.st_gid}/"
        field(
            (identity + str(st.st_mtime_ns)).encode(),
            (identity + "csi-managed-root-mtime").encode() if relative == b"" else None,
        )
        attrs = sorted(os.fsencode(a) for a in os.listxattr(path, follow_symlinks=False))
        field(str(len(attrs)).encode())
        for key in attrs:
            field(key)
            field(os.getxattr(path, key, follow_symlinks=False))
        if stat.S_ISDIR(st.st_mode):
            for name in sorted(os.listdir(path), key=os.fsencode):
                child = os.fsencode(name)
                visit(path / name, relative + b"/" + child)
        elif stat.S_ISLNK(st.st_mode):
            field(os.fsencode(os.readlink(path)))
        elif stat.S_ISREG(st.st_mode):
            files += 1
            if st.st_nlink > 1 and st.st_ino in links:
                field(b"hardlink")
                field(links[st.st_ino])
                return
            if st.st_nlink > 1:
                links[st.st_ino] = relative
            total += st.st_size
            if total > limit:
                raise ValueError("Logical file bytes exceed scratch budget")
            field(b"regular")
            field(str(st.st_size).encode())
            with path.open("rb") as stream:
                field(hashlib.file_digest(stream, "sha256").digest())
        elif (
            qbit_ipc
            and relative == b"/qBittorrent/ipc-socket"
            and stat.S_ISSOCK(st.st_mode)
            and st.st_nlink == 1
        ):
            # Unix sockets have no persistent message payload. Hash a distinct inode
            # type after all path, mode, owner, timestamp and xattr evidence.
            field(b"single-link-qbittorrent-unix-socket")
        else:
            raise ValueError("Special entry requires separate recovery contract")

    visit(root, b"")
    return {
        "sha256": digest.hexdigest(),
        "csi-sha256": canonical.hexdigest(),
        "entries": str(entries),
        "files": str(files),
        "bytes": str(total),
    }


if __name__ == "__main__":
    try:
        evidence = tree(Path("/data"), int(sys.argv[1]), sys.argv[2:] == ["qbit-ipc"])
        Path("/dev/termination-log").write_text(json.dumps(evidence))
    except Exception:
        sys.exit(1)
