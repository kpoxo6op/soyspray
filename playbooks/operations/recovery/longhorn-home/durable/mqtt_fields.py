"""Executed after the stock strict filesystem-hash implementation, in a restricted scratch pod."""

import hashlib
import json
import os
import stat
from pathlib import Path


def sample(root, strict_tree):
    entries = {
        "root": root,
        "recovery-directory": root / "lost+found",
        "broker-database": root / "mosquitto.db",
    }
    if set(root.iterdir()) != set(entries.values()) - {root} or list(
        entries["recovery-directory"].iterdir()
    ):
        raise ValueError("Unexpected entry topology")
    both = strict_tree(root, 100 * 1024**2)
    out = {"strict": both["sha256"], "csi-sha256": both["csi-sha256"]}
    for role, path in entries.items():
        info = path.lstat()
        attrs = hashlib.sha256()
        for name in sorted(os.listxattr(path, follow_symlinks=False), key=os.fsencode):
            for piece in (
                os.fsencode(name),
                os.getxattr(path, name, follow_symlinks=False),
            ):
                attrs.update(len(piece).to_bytes(8, "big") + piece)
        fields = {
            "entry_type": stat.S_IFMT(info.st_mode),
            "permissions": stat.S_IMODE(info.st_mode),
            "uid": info.st_uid,
            "gid": info.st_gid,
            "mtime_ns": info.st_mtime_ns,
            "links": info.st_nlink,
            "attributes": attrs.hexdigest(),
        }
        if role == "broker-database":
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 100 * 1024**2:
                raise ValueError("Unsupported broker file")
            with path.open("rb") as stream:
                fields.update(
                    bytes=info.st_size,
                    contents=hashlib.file_digest(stream, "sha256").hexdigest(),
                )
        elif not stat.S_ISDIR(info.st_mode):
            raise ValueError("Unsupported directory")
        out[role] = fields
    return out


if __name__ == "__main__":
    Path("/dev/termination-log").write_text(json.dumps(sample(Path("/data"), globals()["tree"])))
