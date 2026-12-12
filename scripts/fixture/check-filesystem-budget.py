#!/usr/bin/env python3
"""Check measured free space on each actual filesystem before fixture delivery.

Run on the host whose filesystems are being checked. Requirements on the same
filesystem are summed, so an archive and unpack reserve cannot double-count free
space. This check does not reserve space or measure the eventual unpack peak.
"""

import argparse
import os
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--archive", type=Path, help="existing runner archive to measure")
parser.add_argument(
    "--require",
    nargs=3,
    action="append",
    metavar=("LABEL", "DIRECTORY", "ADDITIONAL_BYTES"),
    required=True,
    help="additional bytes required on an existing directory's filesystem",
)
args = parser.parse_args()
if args.archive:
    if not args.archive.is_file() or args.archive.stat().st_size <= 0:
        raise SystemExit("missing or empty archive")
    print(f"archive_bytes={args.archive.stat().st_size}")

filesystems = {}
for label, directory, raw in args.require:
    try:
        required = int(raw)
        if required <= 0:
            raise ValueError
        path = Path(directory)
        if not path.is_dir():
            raise ValueError
        stat = os.stat(path)
        fs = os.statvfs(path)
    except (ValueError, OSError):
        raise SystemExit(f"invalid capacity evidence: {label}") from None
    free = fs.f_bavail * fs.f_frsize
    item = filesystems.setdefault(stat.st_dev, {"free": free, "required": 0, "labels": []})
    item["free"] = min(item["free"], free)
    item["required"] += required
    item["labels"].append(label)

for item in filesystems.values():
    labels = ",".join(item["labels"])
    print(f"filesystem={labels} free={item['free']} required={item['required']}")
    if item["free"] < item["required"]:
        raise SystemExit("insufficient capacity; do not transfer")
print("fixture_filesystem_budget=verified")
