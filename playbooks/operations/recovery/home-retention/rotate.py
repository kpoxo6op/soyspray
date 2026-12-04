"""Native receiver-side plan or apply for the new, explicitly registered local application points."""

import argparse
import fcntl
import importlib
import json
import os
import sys
import time
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path

import file_rotation
import policy
import restic_rotation


def run(mode, role):
    if role in ("vaultwarden", "redis"):
        return file_rotation.run(file_rotation.Archives(role), mode, int(time.time()))
    # HA's source and maintenance share the ordinary source worker mutex.
    guard = (
        Path("/run/lock/soyspray-durable-small-home.lock").open("a")
        if role == "home-assistant"
        else nullcontext()
    )
    with guard as lock:
        if lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        backend = (
            restic_rotation.HomeAssistant()
            if role == "home-assistant"
            else restic_rotation.Small(role)
        )
        return restic_rotation.run(backend, mode, int(time.time()))


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("mode", choices=["plan", "apply"])
    a.add_argument("source")
    opts = a.parse_args()
    os.umask(0o077)
    try:
        report = run(opts.mode, opts.source)
        if opts.mode == "apply":
            policy.need(
                report["status"] not in ("recovery-age-gap", "missing-week"),
                "Unhealthy source history",
            )
            sys.path.append("/opt/soyspray-durable-home-proof")
            api = importlib.import_module("pilot").Api()
            importlib.import_module("watch").lease(
                api, opts.source, "retention", datetime.now(timezone.utc)
            )
        print(json.dumps(report))
    except Exception as exc:
        print(
            "Native retention stopped:",
            str(exc) if isinstance(exc, policy.Refused) else type(exc).__name__,
            file=sys.stderr,
        )
        sys.exit(1)
