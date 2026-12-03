"""Load only a provisioned native secondary credential on the independent host."""

import json
import os
import stat

DIRECTORY = "/etc/soyspray-seagate-escrow"
NAMES = {"node-backup-home-reader", "obsidian-home-writer", "obsidian-home-reader"}


def read(name):
    if name not in NAMES or os.geteuid() != 0:
        raise PermissionError("The native recovery inputs require the root executor.")
    directory = os.open(DIRECTORY, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        parent = os.fstat(directory)
        if parent.st_uid != 0 or parent.st_mode & 0o022:
            raise PermissionError("Unexpected escrow directory ownership or mode.")
        fd = os.open(name + ".json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd) as stream:
            item = os.fstat(stream.fileno())
            if (
                not stat.S_ISREG(item.st_mode)
                or item.st_uid != 0
                or stat.S_IMODE(item.st_mode) != 0o600
            ):
                raise PermissionError("Unexpected escrow file ownership, mode, or type.")
            return json.load(stream)
    finally:
        os.close(directory)
