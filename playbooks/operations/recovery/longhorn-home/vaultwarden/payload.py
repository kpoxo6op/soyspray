"""Hash a frozen scratch filesystem without disclosing file names or individual hashes."""

import hashlib
import json
import os
import stat
from pathlib import Path


def tree(root):
    digest = hashlib.sha256()
    count = total = 0

    def fail(error):
        raise ValueError("Unreadable directory") from error

    for base, dirs, names in os.walk(root, onerror=fail):
        dirs.sort()
        if Path(base) == root and "lost+found" in dirs:
            dirs.remove("lost+found")
        for name in dirs + sorted(names):
            path = Path(base) / name
            relative = os.fsencode(path.relative_to(root))
            info = path.lstat()
            if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
                raise ValueError("Unsupported file type")
            digest.update(len(relative).to_bytes(4, "big") + relative)
            for value in (info.st_mode, info.st_uid, info.st_gid):
                digest.update(value.to_bytes(8, "big"))
            if stat.S_ISREG(info.st_mode):
                total += info.st_size
                count += 1
                if total > 1024**3 or count > 100000:
                    raise ValueError("Scratch proof bound exceeded")
                digest.update(info.st_size.to_bytes(8, "big"))
                with path.open("rb") as stream:
                    file_hash = hashlib.sha256()
                    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                        file_hash.update(chunk)
                    digest.update(file_hash.digest())
    if count == 0 or total == 0:
        raise ValueError("Empty source tree")
    return {"tree": digest.hexdigest(), "files": str(count), "bytes": str(total)}


if __name__ == "__main__":
    print(json.dumps(tree(Path("/data"))))
