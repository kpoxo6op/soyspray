"""One-shot operator entry point. Issue GET-only URLs solely for this Redis anchor."""

import hashlib
import importlib
import shlex
import sys

from redis_profile import BYTES, COMMON, GETS, HERE, POINT, bridge

common = importlib.import_module("issuer")


def redis_grant():
    return common.Grant({POINT.volume: POINT}, GETS)


def command():
    files = {p: HERE / p for p in ("redis_profile.py", "redis_receive.py")}
    files.update(
        {
            "shared/" + p: COMMON / p
            for p in ("anchor.py", "bridge.py", "receiver.py", "redis_point.py")
        }
    )
    sums = [
        shlex.quote(hashlib.sha256(path.read_bytes()).hexdigest() + "  " + relative)
        for relative, path in files.items()
    ]
    cmd = (
        "cd /opt/soyspray-redis-anchor && printf '%s\\n' "
        + " ".join(sums)
        + " | /usr/bin/sha256sum --strict --status -c - && exec /usr/bin/python3 -EsB redis_receive.py"
    )
    return "exec sudo -n /bin/sh -c " + shlex.quote(cmd)


def main():
    bridge.require(sys.argv[1:] == ["--run-approved-redis-anchor"], "Wrong one-time operator entry")
    common.run_session(redis_grant(), command(), BYTES)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit("Redis grant stopped. Inspect its separate journal.")
