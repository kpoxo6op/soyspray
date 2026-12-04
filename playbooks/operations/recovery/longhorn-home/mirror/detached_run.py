"""Operator entry. SSH carries only program arguments, UIDs, hashes and aggregate results."""

import argparse
import json
import secrets
import selectors
import subprocess

from anchor import ANCHORS
from bridge import require
from redis_point import CLAIM as REDIS_CLAIM

BASE = "/opt/soyspray-mirror-proof/"
SSH = [
    "ssh",
    "-T",
    "-o",
    "BatchMode=yes",
    "-o",
    "ConnectTimeout=5",
    "-o",
    "StrictHostKeyChecking=yes",
    "-o",
    "UpdateHostKeys=no",
    "-o",
    "ForwardAgent=no",
]


def remote(host, program, *args):
    # Every argument is generated here, from the fixed claim set or from a validated UUID.
    import shlex

    command = ["sudo", "-n", "/usr/bin/python3", "-E", "-s", "-B", BASE + program, *args]
    return [*SSH, "ubuntu@192.168.20." + host, shlex.join(command)]


def line(proc, timeout):
    with selectors.DefaultSelector() as selector:
        selector.register(proc.stdout, selectors.EVENT_READ)
        require(selector.select(timeout), "node-1 control timeout")
    data = proc.stdout.readline(8193)
    require(data.endswith(b"\n") and len(data) <= 8192, "invalid node-1 control message")
    return json.loads(data)


def run(claim, scope):
    from uuid import UUID

    attempt = secrets.token_hex(8)
    with subprocess.Popen(
        remote("11", "detached_node1.py", attempt, claim, scope),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as guard:
        info = None
        sent = False
        released = False
        try:
            require(line(guard, 20)["ready"], "node-1 reserve unavailable")
            prep = subprocess.run(
                remote("10", "detached.py", "prepare", attempt, claim),
                stdout=subprocess.PIPE,
                check=True,
                timeout=560,
            )
            require(0 < len(prep.stdout) <= 8192, "invalid node-0 receipt size")
            info = json.loads(prep.stdout)
            require(
                str(UUID(info["namespace_uid"])) == info["namespace_uid"]
                and info["namespace"] == "lh-detached-" + attempt,
                "invalid node-0 receipt",
            )
            print(
                json.dumps(
                    {"stage": "native-raw", "claim": claim, "attempt": attempt, "receipt": info}
                ),
                flush=True,
            )
            sent = True
            guard.stdin.write(prep.stdout)
            guard.stdin.close()
            report = line(guard, 550)
            require(
                guard.wait(timeout=10) == 0 and report["released"],
                "node-1 filesystem check failed",
            )
            released = True
            summary = {"claim": claim, "attempt": attempt, "native_raw": info["verified"], **report}
            print(json.dumps(summary), flush=True)
            return report["ext4_readonly_check"] and (
                scope == "raw" or report["application"]["verified"] is True
            )
        finally:
            if not guard.stdin.closed:
                guard.stdin.close()
            # A running node-1 mount must finish its bounded teardown before the namespace is released.
            try:
                guard.wait(timeout=550)
            except subprocess.TimeoutExpired:
                raise RuntimeError(
                    "Node-1 cleanup uncertain; inspect exact proof attempt " + attempt
                ) from None
            if sent and not released:
                raise RuntimeError(
                    "Node-1 mount release unverified. Retain namespace for inspection: lh-detached-"
                    + attempt
                )
            if info and info["namespace"] == "lh-detached-" + attempt:
                require(
                    str(UUID(info["namespace_uid"])) == info["namespace_uid"],
                    "unexpected namespace UID",
                )
                subprocess.run(
                    remote(
                        "10",
                        "detached.py",
                        "cleanup",
                        attempt,
                        claim,
                        "--namespace-uid",
                        info["namespace_uid"],
                    ),
                    check=True,
                    timeout=115,
                )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument(
        "claim", choices=["synthetic", REDIS_CLAIM, *(r[2].split("/")[1] for r in ANCHORS)]
    )
    p.add_argument("--scope", choices=("application", "raw"), default="application")
    a = p.parse_args()
    if not run(a.claim, a.scope):
        raise SystemExit("Requested proof did not pass; inspect the reported verification stages")
