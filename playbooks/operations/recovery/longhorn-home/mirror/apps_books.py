"""Detached Books PVC: readable files and bounded container/signature checks."""

import struct
import zipfile
from pathlib import PurePosixPath
from xml.etree import ElementTree

MIB = 2**20
FORMATS = {".epub", ".cbz", ".pdf", ".mobi", ".azw", ".azw3", ".fb2"}
IMAGES = {".jpg", ".jpeg", ".png", ".webp", ".gif"}


def require(ok):
    if not ok:
        raise ValueError("Book structure check failed")


def zip_book(path, suffix):
    with zipfile.ZipFile(path) as archive:
        members = archive.infolist()
        names = {m.filename for m in members}
        require(
            0 < len(members) <= 12000
            and len(names) == len(members)
            and sum(m.file_size for m in members) <= 512 * MIB
            and all(m.file_size <= 256 * MIB and not (m.flag_bits & 1) for m in members)
        )
        require(archive.testzip() is None)
        if suffix == ".cbz":
            require(any(PurePosixPath(n).suffix.lower() in IMAGES for n in names))
            return
        require(
            archive.getinfo("mimetype").file_size == 20
            and archive.read("mimetype") == b"application/epub+zip"
        )
        require(archive.getinfo("META-INF/container.xml").file_size <= MIB)
        xml = archive.read("META-INF/container.xml")
        require(b"<!DOCTYPE" not in xml.upper())
        files = ElementTree.fromstring(xml).findall(".//{*}rootfile")
        require(any(f.get("full-path") in names for f in files))


def book_content(path, suffix, size):
    if suffix in (".epub", ".cbz"):
        zip_book(path, suffix)
        return "zip_books"
    with path.open("rb") as f:
        head = f.read(1024)
        if suffix == ".pdf":
            f.seek(max(0, size - 4096))
            require(head.startswith(b"%PDF-") and b"%%EOF" in f.read(4096))
        elif suffix == ".fb2":
            require(size <= 32 * MIB)
            f.seek(0)
            data = f.read(size + 1)
            require(
                b"<!DOCTYPE" not in data.upper()
                and ElementTree.fromstring(data).tag.rsplit("}", 1)[-1] == "FictionBook"
            )
        else:
            require(
                head[60:68] == b"BOOKMOBI"
                and len(head) >= 78
                and struct.unpack(">H", head[76:78])[0] > 0
            )
    return "signature_books"


def check(root, files, progress=None):
    counts = {
        "regular_files": 0,
        "file_bytes_read": 0,
        "zip_books": 0,
        "signature_books": 0,
        "other_files": 0,
        "config_database_verified": False,
        "downloads_verified": False,
    }
    if progress is None:
        progress = {}
    progress.update(counts)
    for path, size in files(root):
        counts["regular_files"] += 1
        counts["file_bytes_read"] += size
        require(counts["file_bytes_read"] <= 3 * 1024 * MIB)
        remaining = size
        with path.open("rb") as f:
            while remaining:
                n = len(f.read(min(MIB, remaining)))
                require(n > 0)
                remaining -= n
            require(not f.read(1))
        progress.update(counts)
        suffix = path.suffix.lower()
        if suffix in FORMATS:
            counts[book_content(path, suffix, size)] += 1
        else:
            counts["other_files"] += 1
        progress.update(counts)
    require(counts["zip_books"] + counts["signature_books"] > 0)
    return counts
