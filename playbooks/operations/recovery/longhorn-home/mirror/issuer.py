"""Original operator host. Only fixed key IDs/digests and short-lived URLs cross the SSH pipe."""

import argparse
import hashlib
import hmac
import json
import os
import re
import resource
import shlex
import stat
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlencode

from anchor import OFFLINE_POINTS
from bridge import require

BUCKET = "soyspray-recovery-au2-403732031071"
REGION = "ap-southeast-2"
HOST = f"{BUCKET}.s3.{REGION}.amazonaws.com"
HERE = Path(__file__).resolve().parent
ORIGINAL = Path("/home/boris/code/soyspray")
SSH = [
    "ssh",
    "-T",
    "-o",
    "BatchMode=yes",
    "-o",
    "StrictHostKeyChecking=yes",
    "-o",
    "UpdateHostKeys=no",
    "-o",
    "ForwardAgent=no",
    "-o",
    "ClearAllForwardings=yes",
    "-o",
    "ConnectTimeout=6",
    "-o",
    "ServerAliveInterval=15",
    "-o",
    "ServerAliveCountMax=2",
    "ubuntu@192.168.20.10",
]


def protected_memory():
    # The platt host uses swap. The transient operator scope disables it for this whole process tree.
    membership = Path("/proc/self/cgroup").read_text().strip()
    require(membership.startswith("0::/") and "\n" not in membership, "expected unified cgroup")
    maximum = Path("/sys/fs/cgroup") / membership[3:].lstrip("/") / "memory.swap.max"
    require(maximum.read_text().strip() == "0", "run through the no-swap issuer entry point")


def signer():
    """Use the operator's documented Ansible Vault path; never send this mapping to a child."""
    import yaml

    base = Path("/home/boris/.config/soyspray/recovery")
    vault, password = (base / n for n in ("longhorn.vault.yml", "vault-password"))
    for path in (vault, password):
        st = path.lstat()
        require(
            stat.S_ISREG(st.st_mode)
            and st.st_uid == os.getuid()
            and not st.st_mode & 0o077
            and path.resolve() == path,
            "vault ownership",
        )
    # Existing durable recovery tooling resolves this exact pair using ansible-vault view.
    run = subprocess.run(
        [
            ORIGINAL / "soyspray-venv/bin/ansible-vault",
            "view",
            "--vault-password-file",
            password,
            vault,
        ],
        cwd=ORIGINAL,
        capture_output=True,
        timeout=20,
        env={
            "HOME": "/home/boris",
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "ANSIBLE_NOCOLOR": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        },
    )
    require(run.returncode == 0 and 0 < len(run.stdout) <= 65536, "vault unavailable")
    data = yaml.safe_load(run.stdout)
    require(
        str(data["recovery_account"]) == "403732031071"
        and data["recovery_region"] == REGION
        and data["recovery_bucket"] == BUCKET,
        "wrong vault scope",
    )
    role = data["longhorn_s3_credentials"]
    require(
        set(role) == {"AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"}
        and all(isinstance(v, str) and v for v in role.values()),
        "unexpected credential type",
    )
    return role


def url(key, role, date):
    scope = f"{date[:8]}/{REGION}/s3/aws4_request"
    params = {
        "X-Amz-Algorithm": "AWS4-HMAC-SHA256",
        "X-Amz-Credential": role["AWS_ACCESS_KEY_ID"] + "/" + scope,
        "X-Amz-Date": date,
        "X-Amz-Expires": "120",
        "X-Amz-SignedHeaders": "host",
    }
    query = urlencode(sorted(params.items()), quote_via=quote)
    path = "/longhorn/" + key
    canonical = "\n".join(("GET", path, query, "host:" + HOST + "\n", "host", "UNSIGNED-PAYLOAD"))
    to_sign = "\n".join(
        ("AWS4-HMAC-SHA256", date, scope, hashlib.sha256(canonical.encode()).hexdigest())
    )
    secret = ("AWS4" + role["AWS_SECRET_ACCESS_KEY"]).encode()
    for field in scope.split("/"):
        secret = hmac.digest(secret, field.encode(), "sha256")
    sig = hmac.new(secret, to_sign.encode(), "sha256").hexdigest()
    return f"https://{HOST}{path}?{query}&X-Amz-Signature={sig}"


class Grant:
    def __init__(self, points=OFFLINE_POINTS, max_gets=645):
        self.points = points
        self.max_gets = max_gets
        self.keys = {}
        self.issued = set()

    def request(self, record):
        phase, name = record.get("phase"), record.get("volume")
        require(name in self.points, "unapproved source")
        p = self.points[name]
        if phase == "blocks":
            require(
                set(record) == {"phase", "volume", "backup_sha256", "keys"}
                and name not in self.keys
                and re.fullmatch("[0-9a-f]{64}", record["backup_sha256"]),
                "unexpected manifest attestation",
            )
            keys = record["keys"]
            require(
                isinstance(keys, list)
                and 0 < len(keys) <= p.mapped // (2 * 1024**2)
                and all(isinstance(k, str) and re.fullmatch("[0-9a-f]{64}", k) for k in keys)
                and sorted(set(keys)) == keys,
                "invalid attested native map",
            )
            self.keys[name] = {p.prefix + f"blocks/{k[:2]}/{k[2:4]}/{k}.blk" for k in keys}
            return None
        require(set(record) == {"phase", "volume", "key"}, "unexpected GET request")
        key = record["key"]
        if phase == "config":
            require(
                name not in self.keys
                and key
                in (p.prefix + "volume.cfg", p.prefix + "backups/backup_" + p.backup + ".cfg"),
                "unexpected config GET",
            )
        else:
            require(phase == "block" and key in self.keys.get(name, ()), "unattested block GET")
        require(
            key not in self.issued and len(self.issued) < self.max_gets,
            "duplicate or excessive URL request",
        )
        self.issued.add(key)
        return key


def remote_command():
    # Only source hashes enter argv. The signed URLs enter the authenticated stdin pipe.
    names = ("receiver.py", "bridge.py", "anchor.py")
    lines = [hashlib.sha256((HERE / n).read_bytes()).hexdigest() + "  " + n for n in names]
    entries = " ".join("'" + line + "'" for line in lines)
    command = (
        "cd /opt/soyspray-longhorn-bridge && printf '%s\\n' "
        + entries
        + " | /usr/bin/sha256sum --status --strict -c - && "
        + "exec /usr/bin/python3 -E -s -B /opt/soyspray-longhorn-bridge/receiver.py"
    )
    return "exec sudo -n /bin/sh -c " + shlex.quote(command)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-approved-three-anchors", required=True, action="store_true")
    ap.parse_args()
    run_session(Grant(), remote_command(), 1388249088)


def run_session(grant, command, max_bytes):
    require(os.getuid() != 0 and Path.home() == Path("/home/boris"), "wrong operator context")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    protected_memory()
    role, done = None, None
    with subprocess.Popen(
        [*SSH, command],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as process:
        try:
            while True:
                line = process.stdout.readline(32769)
                require(0 < len(line) <= 32768 and line.endswith(b"\n"), "unexpected peer record")
                record = json.loads(line)
                if record.get("phase") == "stopped":
                    frames = record.get("locations")
                    require(
                        isinstance(frames, list)
                        and len(frames) <= 5
                        and all(
                            isinstance(row, list)
                            and len(row) == 2
                            and row[0]
                            in {"redis_receive.py", "redis_profile.py", "bridge.py", "receiver.py"}
                            and type(row[1]) is int
                            and 0 < row[1] <= 9999
                            for row in frames
                        ),
                        "invalid stopped receipt",
                    )
                    print("Stopped at reviewed source positions:", frames, file=sys.stderr)
                    raise ValueError("receiver stopped")
                if record.get("phase") == "done":
                    require(
                        set(record) == {"phase", "gets", "bytes"}
                        and set(grant.keys) == set(grant.points)
                        and type(record["gets"]) is int
                        and len(grant.issued) <= record["gets"] <= grant.max_gets
                        and type(record["bytes"]) is int
                        and 0 < record["bytes"] <= max_bytes,
                        "invalid peer completion",
                    )
                    done = record
                    break
                key = grant.request(record)
                if key is not None and role is None:
                    role = signer()
                answer = (
                    "accepted"
                    if key is None
                    else url(
                        key,
                        role,
                        # Keep the verifier's strict future-date rejection. Signing two seconds
                        # in the past absorbs observed subsecond skew and shortens actual TTL.
                        (datetime.now(timezone.utc) - timedelta(seconds=2)).strftime(
                            "%Y%m%dT%H%M%SZ"
                        ),
                    )
                )
                process.stdin.write(answer.encode("ascii") + b"\n")
                process.stdin.flush()
            process.stdin.close()
            require(process.wait(timeout=20) == 0, "receiver failure")
        finally:
            if process.poll() is None:
                process.kill()
    print(
        f"Verified receiver completed: {done['gets']} GET attempts, {done['bytes']} accounted bytes, 120s URL TTL."
    )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # Avoid printing URL payloads/credentials from failed conversions or remote output.
        raise SystemExit(
            "Stopped. Inspect the receiver's sanitized counters and release provenance."
        ) from None
