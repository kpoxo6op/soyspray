"""Read aggregate-only mounted status. Exit nonzero for stale or missing evidence."""

import json
import sys
import time
from pathlib import Path


def health(directory, epoch):
    for name, key, maximum in (
        ("capacity", "time", 600),
        ("proof", "point", 26 * 3600),
        ("audit", "checked", 30 * 3600),
    ):
        report = json.loads((directory / name / "report").read_bytes())
        if name == "capacity" and report.get("admitted") is not True:
            raise ValueError("receiver reserve")
        if name != "capacity" and report.get("status") != "passed":
            raise ValueError(name)
        if not 0 <= epoch - report[key] <= maximum:
            raise ValueError(name)


if __name__ == "__main__":
    try:
        health(Path("/evidence"), int(time.time()))
    except (OSError, ValueError, KeyError, TypeError):
        sys.exit(
            "Secondary receiver, verified recovery point or historical check is missing, failed or stale."
        )
    print("Secondary verified point, independent check and receiver evidence current.")
