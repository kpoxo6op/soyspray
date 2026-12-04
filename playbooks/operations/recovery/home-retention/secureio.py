"""Verified retirement of known point files in a pinned, exclusively owned directory."""

import hashlib
import json
import os
import stat

from policy import need


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def json_bytes(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def item(tree, key, bound):
    raw = tree.read(key, bound)
    need(raw is not None, "Registered file missing before retirement")
    return {"key": key, "sha": digest(raw), "limit": len(raw)}


def drop_file(tree, entry):
    key = entry["key"]
    raw = tree.read(key, entry["limit"])
    if raw is None:
        return
    need(digest(raw) == entry["sha"], "File changed since retirement registration")
    with tree.parent(key) as (fd, name):
        st = os.stat(name, dir_fd=fd, follow_symlinks=False)
        need(
            stat.S_ISREG(st.st_mode)
            and st.st_nlink == 1
            and st.st_uid == os.geteuid()
            and st.st_dev == tree.dev,
            "Refusing foreign retirement target",
        )
        os.unlink(name, dir_fd=fd)
        os.fsync(fd)


def names(tree, directory):
    try:
        with tree.parent(directory + "/entry") as (fd, _):
            result = os.listdir(fd)
    except FileNotFoundError:
        return []
    need(len(result) <= 5000, "Unexpected inventory size")
    return result
