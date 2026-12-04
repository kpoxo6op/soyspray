"""Load a separate root-only maintenance identity for one specifically registered local S3 profile."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import secrets
import socket
import stat
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.append("/opt/soyspray-native-home")
LANES = ("obsidian", "node", "immich-cnpg", "authentik")
URL = "192.168.20.10"
DAY = 86400


def need(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def layout(lane):
    need(lane in LANES, "Unexpected local maintenance lane")
    if lane in ("authentik", "immich-cnpg"):
        source = "authentik" if lane == "authentik" else "immich"
        prefix = f"archive/home-{source}-continuous/"
        return f"cnpg-{source}-home", prefix, [prefix + "base/*", prefix + "wals/*"]
    if lane == "obsidian":
        return (
            "obsidian-home-pilot",
            "pilot/",
            [
                "pilot/half-????????????/obsidian-main.json",
                "pilot/daily-obsidian-????????/obsidian-main.json",
            ],
        )
    return (
        "node-backup-home-pilot",
        "node/",
        ["node/" + x + "/*" for x in ("data", "index", "locks", "snapshots")],
    )


def make_policy(lane):
    name, prefix, archive = layout(lane)
    bucket = "arn:aws:s3:::" + name

    def rule(actions, keys):
        return {
            "Effect": "Allow",
            "Action": actions,
            "Resource": [bucket + "/" + k for k in keys],
        }

    scopes = [prefix + "*"]
    allowed = archive if lane == "obsidian" else scopes
    rows = [
        {"Effect": "Allow", "Action": ["s3:GetBucketLocation"], "Resource": [bucket]},
        {
            "Effect": "Allow",
            "Action": ["s3:ListBucket"],
            "Resource": [bucket],
            "Condition": {"StringLike": {"s3:prefix": scopes}},
        },
        rule(["s3:GetObject"], allowed),
        rule(["s3:DeleteObject"], archive),
    ]
    if lane == "node":
        rows.append(
            rule(
                [
                    "s3:PutObject",
                    "s3:AbortMultipartUpload",
                    "s3:ListMultipartUploadParts",
                ],
                ["node/" + k + "/*" for k in ("index", "locks", "data")],
            )
        )
    return {"Version": "2012-10-17", "Statement": rows}


def run(*args):
    c = subprocess.run(
        args,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=35,
    )
    need(c.returncode == 0, "Local service operation failed: " + str(args[0]))
    return c.stdout.decode().strip()


def clean(path):
    s = path.lstat()
    need(
        stat.S_ISREG(s.st_mode)
        and s.st_uid == 0
        and s.st_nlink == 1
        and not s.st_mode & 0o077,
        "Untrusted local private config",
    )
    return path.read_bytes()


class Lane:
    def __init__(self, lane):
        import native

        self.native = native
        self.lane = lane
        self.shared = native.load_common()
        native.configure(self.shared, lane)
        self.folder = self.shared.ETC
        self.creds = native.identity(self.shared, self.shared.seed(), "maintenance-v1")
        self.bucket, self.prefix, self.objects = layout(lane)
        pr = native.PROFILES[lane]
        need(pr["bucket"] == self.bucket, "Unexpected bucket")
        self.port = pr["port"]
        self.base = "soyspray-native-" + lane
        self.unit = self.base + "-s3.service"
        self.drop = (
            Path("/etc/systemd/system")
            / (self.unit + ".d")
            / "71-seagate-maintenance.conf"
        )
        self.file = self.folder / "s3-maintenance-v1.json"

    def expected(self):
        base = json.loads(clean(self.folder / "s3.json"))
        roles = ["writer", "reader"]
        original = {"identities": [], "policies": []}
        for r in roles:
            name = f"native-{self.lane}-{r}"
            c = self.native.identity(self.shared, self.shared.seed(), r)
            original["identities"].append(
                {
                    "name": name,
                    "credentials": [
                        {
                            "accessKey": c["AWS_ACCESS_KEY_ID"],
                            "secretKey": c["AWS_SECRET_ACCESS_KEY"],
                        }
                    ],
                    "policyNames": [name],
                }
            )
            original["policies"].append(
                {
                    "name": name,
                    "content": json.dumps(
                        self.native.bucket_policy(self.lane, r == "reader")
                    ),
                }
            )
        need(original == base, "Original registered identities or permissions differ")
        name = f"native-{self.lane}-maintenance-v1"
        base["identities"].append(
            {
                "name": name,
                "credentials": [
                    {
                        "accessKey": self.creds["AWS_ACCESS_KEY_ID"],
                        "secretKey": self.creds["AWS_SECRET_ACCESS_KEY"],
                    }
                ],
                "policyNames": [name],
            }
        )
        base["policies"].append(
            {"name": name, "content": json.dumps(make_policy(self.lane))}
        )
        return json.dumps(base).encode()

    def override(self):
        return (
            "[Service]\nLoadCredential=\nLoadCredential=s3.json:"
            + str(self.file)
            + "\nLoadCredential=server.pem:/etc/soyspray-seagate/tls/server.pem\nLoadCredential=server.key:/etc/soyspray-seagate/tls/server.key\n"
        ).encode()

    def ask(self, method, key, role, allowed, **kwargs):
        result = self.native.request(
            self.shared,
            self.port,
            False,
            method,
            self.bucket + "/" + key,
            role,
            **kwargs,
        )
        need(
            result[0] in allowed,
            f"Local {method} permission verification failed ({result[0]})",
        )
        return result

    def access(self):
        # DELETE on a fresh, known-absent nonce. No historical data or marker can match it.
        nonce = secrets.token_hex(16)
        if self.lane == "obsidian":
            suffix = "".join(str(int(c, 16) % 10) for c in nonce[:12])
            pos = "pilot/half-" + suffix + "/obsidian-main.json"
        elif self.lane == "node":
            pos = "node/data/aa/" + nonce
        else:
            pos = self.prefix + "wals/.maintenance-qualification-" + nonce
        self.ask("GET", pos, self.creds, {404})
        self.ask("DELETE", pos, self.creds, {200, 204})
        negative = ".outside-maintenance-" + nonce
        self.ask("DELETE", negative, self.creds, {403})
        self.ask(
            "PUT",
            negative,
            self.creds,
            {403},
            data="permission-probe",
            headers=["If-None-Match: *"],
        )
        if self.lane != "node":
            self.ask(
                "PUT",
                pos,
                self.creds,
                {403},
                data="permission-probe",
                headers=["If-None-Match: *"],
            )
        reader = self.native.identity(self.shared, self.shared.seed(), "reader")
        writer = self.native.identity(self.shared, self.shared.seed(), "writer")
        self.ask("DELETE", pos, reader, {403})
        self.ask("DELETE", pos, writer, {403})
        # Reader's TLS access to the established marker and lack of write access are
        # checked by the normal dedicated verify service during every restart.

    def fixture(self):
        need(
            self.lane == "obsidian",
            "The conditional object fixture is scoped to Obsidian",
        )
        self.live()
        # The production source cannot generate a 19xx UTC slot. Refuse any preexisting object.
        tag = "half-19" + "".join(str(secrets.randbelow(10)) for _ in range(10))
        key = "pilot/" + tag + "/obsidian-main.json"
        body = "seagate-maintenance-fixture-" + secrets.token_hex(16)
        writer = self.native.identity(self.shared, self.shared.seed(), "writer")
        self.ask("GET", key, self.creds, {404})
        self.ask("PUT", key, writer, {200}, data=body, headers=["If-None-Match: *"])
        try:
            _, headers = self.ask("HEAD", key, self.creds, {200})
            etags = re.findall(rb'^etag:\s*("[a-f0-9]+")\s*$', headers, re.I | re.M)
            need(len(etags) == 1, "Missing fixture ETag")
            self.ask(
                "DELETE", key, self.creds, {412}, headers=['If-Match: "wrong-fixture"']
            )
            _, raw = self.ask("GET", key, self.creds, {200})
            need(raw == body.encode(), "Fixture changed")
            self.ask(
                "DELETE",
                key,
                self.creds,
                {200, 204},
                headers=["If-Match: " + etags[0].decode()],
            )
            self.ask("GET", key, self.creds, {404})
        finally:
            code, raw = self.ask("GET", key, self.creds, {200, 404})
            if code == 200:
                need(raw == body.encode(), "Refuse cleanup of a replaced fixture")
                _, headers = self.ask("HEAD", key, self.creds, {200})
                etags = re.findall(rb'^etag:\s*("[a-f0-9]+")\s*$', headers, re.I | re.M)
                need(
                    len(etags) == 1
                    and hashlib.md5(body.encode(), usedforsecurity=False).hexdigest()
                    == etags[0].decode().strip('"'),
                    "Unexpected fixture ETag",
                )
                self.ask(
                    "DELETE",
                    key,
                    self.creds,
                    {200, 204},
                    headers=["If-Match: " + etags[0].decode()],
                )
        return {"checked_conditional_removal": True}

    def state(self, action):
        self.shared.select_media()
        if action == "fixture":
            return self.fixture()
        need(
            run("systemctl", "is-active", self.unit) == "active",
            "Home S3 service inactive",
        )
        self.shared.match_or_write(self.file, self.expected())
        if action == "prepare":
            return {"prepared": True}
        if self.drop.exists():
            need(clean(self.drop) == self.override(), "Foreign service override")
            self.live()
            self.access()
            return {"policy_loaded": True, "permissions_verified": True}
        need(action == "activate", "Maintenance profile not active")
        # New source-specific qualification never restarts Authentik while its source is impaired.
        if self.lane in ("authentik", "immich-cnpg"):
            db = "authentik" if self.lane == "authentik" else "immich"
            data = json.loads(
                (
                    Path("/var/lib/soyspray-cnpg-home") / (db + "-continuous.json")
                ).read_text()
            )
            need(
                data["phase"] == "running"
                and 0 <= time.time() - data["last_ready"] < 150,
                "Standby proof is stale",
            )
        minute = (
            datetime.now(timezone.utc).hour * 60 + datetime.now(timezone.utc).minute
        )
        if self.lane in ("obsidian", "node"):
            due = (
                (
                    [h * 60 + m for h in range(24) for m in (2, 14, 22, 32, 44, 52)]
                    + [217, 397, 577, 877]
                )
                if self.lane == "obsidian"
                else [h * 60 + 13 for h in (2, 5, 8, 13)]
            )
            need(
                min(min((minute - t) % 1440, (t - minute) % 1440) for t in due) >= 3,
                "Reserved native writer window",
            )
        need(
            not run("ss", "-Htn", "state", "established", f"sport = :{self.port}"),
            "Active local archive transfer",
        )
        old = run("systemctl", "show", "-p", "InvocationID", "--value", self.unit)
        need(re.fullmatch("[0-9a-f]{32}", old), "Unknown live instance")
        self.shared.exact_dir(self.drop.parent)
        self.shared.match_or_write(self.drop, self.override())
        try:
            run("systemctl", "daemon-reload")
            self.reopen()
            need(
                old
                != run("systemctl", "show", "-p", "InvocationID", "--value", self.unit),
                "New invocation not observed",
            )
            self.live()
            self.access()
        except Exception:
            need(clean(self.drop) == self.override(), "Unrecognized rollback target")
            self.drop.unlink()
            run("systemctl", "daemon-reload")
            self.reopen()
            raise
        return {
            "policy_loaded": True,
            "original_iam_unchanged": True,
            "permissions_verified": True,
        }

    def reopen(self):
        run("systemctl", "restart", self.unit)
        run("systemctl", "start", self.base + "-proxy.socket")
        run("systemctl", "start", self.base + "-proxy.service")

    def storage(self, working):
        shared = self.shared
        shared.select_media()
        image = shared.OWNED / shared.IMAGE
        shared.check_image_file(image)
        shared.device_matches(image)
        need(
            shared.DATA.is_mount()
            and shared.DATA.stat().st_dev == shared.DM.stat().st_rdev,
            "Wrong mounted receiver",
        )
        outer, inner = os.statvfs("."), os.statvfs(shared.DATA)
        need(
            outer.f_bavail * outer.f_frsize
            >= outer.f_blocks * outer.f_frsize // 5 + 64 * 1024**3
            and inner.f_bavail * inner.f_frsize >= working
            and inner.f_favail >= max(4096, inner.f_files // 10),
            "Insufficient receiver reserve",
        )

    def live(self):
        pid = int(run("systemctl", "show", "-p", "MainPID", "--value", self.unit))
        projected = (
            Path("/proc") / str(pid) / "root/run/credentials" / self.unit / "s3.json"
        )
        need(
            pid > 1
            and hashlib.sha256(projected.read_bytes()).digest()
            == hashlib.sha256(self.expected()).digest(),
            "Process has a different IAM projection",
        )


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("action", choices=("prepare", "activate", "verify", "fixture"))
    a.add_argument("lane", choices=LANES)
    opts = a.parse_args()
    try:
        os.umask(0o077)
        need(
            os.geteuid() == 0 and socket.gethostname().split(".")[0] == "node-0",
            "Use the registered receiver",
        )
        with open("/run/lock/soyspray-maintenance-" + opts.lane + ".lock", "a") as fd:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            print(json.dumps(Lane(opts.lane).state(opts.action)))
    except Exception as err:
        print(
            str(err) if type(err) is RuntimeError else type(err).__name__,
            file=sys.stderr,
        )
        sys.exit(1)
