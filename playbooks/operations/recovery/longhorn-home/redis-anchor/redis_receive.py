"""One private bounded grant, with an independent journal. No scheduler."""

import fcntl
import json
import os
import resource
import sys
import time
import traceback
from pathlib import Path

from redis_profile import BYTES, GETS, LEAF, POINT, admit_live, bridge, open_root, transport


class Budget:
    def __init__(self, ledger):
        self.ledger = ledger
        transport.require(
            ledger.gets <= GETS and ledger.bytes <= BYTES, "Invalid Redis grant journal"
        )

    def reserve(self, key, limit):
        transport.require(
            self.ledger.gets < GETS and self.ledger.bytes + limit <= BYTES, "Redis grant exhausted"
        )
        self.ledger.reserve(key, limit)

    def complete(self, size, limit):
        self.ledger.complete(size, limit)


def main():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    if sys.argv[1:] == ["--inspect"]:
        from redis_profile import prior_receipts

        transport.require(admit_live() == POINT, "Wrong Redis anchor")
        with transport.open_root() as fd:
            prior_receipts(fd)
            transport.capacity(fd, BYTES, transport.other_staging(), transport.boys_forecast())
        print(
            json.dumps(
                {
                    "prior_receipts": 3,
                    "reserve_passed": True,
                    "approved_gets": GETS,
                    "approved_bytes": BYTES,
                    "mapped_bytes": POINT.mapped,
                }
            )
        )
        return
    if sys.argv[1:] == ["--accounting"]:
        with open_root() as root, transport.fd_open("grant-v1", transport.DIR, root) as fd:
            fcntl.flock(root, fcntl.LOCK_SH | fcntl.LOCK_NB)
            bridge.PrivateTree(fd)
            transport.require(
                os.fstat(fd).st_dev == os.fstat(root).st_dev, "Unexpected grant filesystem"
            )
            ledger = transport.Ledger(fd)
            Budget(ledger)
            print(json.dumps(ledger.totals(), sort_keys=True))
        return
    transport.require(len(sys.argv) == 1, "Unsupported Redis invocation")
    transport.require(admit_live() == POINT, "Wrong Redis capture")
    with open_root(create=True) as fd, transport.grant_ledger(fd) as ledger:
        budget = Budget(ledger)
        staging = transport.other_staging()
        last, forecast = None, 0

        def guard():
            nonlocal last, forecast
            if last is None or time.monotonic() - last >= 120:
                forecast = transport.boys_forecast()
                last = time.monotonic()
            transport.require(
                os.path.samestat(os.fstat(fd), (transport.MOUNT / LEAF).lstat()),
                "Redis root changed",
            )
            transport.capacity(fd, BYTES - ledger.bytes, staging, forecast)

        guard()
        grants = transport.Grants(POINT, budget, guard)
        bridge.mirror(fd, POINT, grants.get, grants.admit_blocks)
        print(json.dumps({"phase": "done", "gets": ledger.gets, "bytes": ledger.bytes}), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Send source locations from reviewed modules only. Exception messages, locals,
        # request URLs and private object names must never enter the control channel.
        allowed = {"redis_receive.py", "redis_profile.py", "bridge.py", "receiver.py"}
        frames = [
            [Path(filename).name, lineno]
            for filename, lineno, _, _ in traceback.extract_tb(exc.__traceback__)
            if Path(filename).name in allowed
        ]
        print(json.dumps({"phase": "stopped", "locations": frames[-5:]}), flush=True)
        sys.exit("Redis receiver stopped; inspect its private accounting before resuming.")
