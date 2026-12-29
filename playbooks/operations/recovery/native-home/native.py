"""Bounded native Seagate receivers. Root runs this helper only on node-0."""

import argparse
import fcntl
import hashlib
import hmac
import http.client
import importlib.util
import json
import os
import secrets
import ssl
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlencode
from xml.etree import ElementTree

from preflight import disk_budget

GIB = 1024**3
HERE = Path(__file__).resolve().parent
PROFILES = json.loads((HERE / "profiles.json").read_text())
BASE = Path("/etc/soyspray-seagate")
ROOT = Path("/run/soyspray-seagate-control")
ADDRESS = "192.168.20.10"
COMMON = HERE / "receiver_common.py"


def need(ok, error):
    if not ok:
        raise RuntimeError(error)


def load_common():
    # Ansible installs a reviewed snapshot of the SAME helper without replacing the Immich service.
    spec = importlib.util.spec_from_file_location("receiver_common", COMMON)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def configure(shared, lane):
    p = PROFILES[lane]
    name = f"soyspray-seagate-{lane}"
    shared.ETC = Path("/etc") / name
    shared.SEED = shared.ETC / "seed"
    shared.MAP = name
    shared.DM = Path("/dev/mapper") / name
    shared.DATA = Path("/run") / name / "data"
    shared.OWNED = Path(f".{name}-v1")
    shared.IMAGE = Path("native.luks")
    shared.SIZE = p["gib"] * GIB
    # FS_ID remains pinned to the verified Seagate from stage one.


def bucket_policy(lane, readonly):
    p = PROFILES[lane]
    bucket = "arn:aws:s3:::" + p["bucket"]
    # Dedicated service exposes precisely one source bucket. Bucket HEAD/List has no prefix
    # for some native SDKs; the underlying object scope is still constrained to the pilot.
    if lane == "obsidian":
        # Couch's insert-only uploader uses one PutObject; reader uses only GetObject.
        return {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Action": ["s3:GetObject" if readonly else "s3:PutObject"],
                    "Resource": [bucket + "/pilot/*/obsidian-main.json"],
                }
            ],
        }
    scope = p["object_prefix"] + ("*" if lane in ("longhorn", "node") else "*/*")
    bucket_actions = ["s3:GetBucketLocation", "s3:ListBucket"]
    actions = ["s3:GetObject"]
    if not readonly:
        bucket_actions.append("s3:ListBucketMultipartUploads")
        actions += ["s3:PutObject", "s3:ListMultipartUploadParts", "s3:AbortMultipartUpload"]
        if lane == "longhorn":
            actions.append("s3:DeleteObject")  # Backupstore releases its own lock objects.
    statements = [
        {"Effect": "Allow", "Action": bucket_actions, "Resource": [bucket]},
        {"Effect": "Allow", "Action": actions, "Resource": [bucket + "/" + scope]},
    ]
    if lane == "node" and not readonly:
        statements.append(
            {
                "Effect": "Allow",
                "Action": ["s3:DeleteObject"],
                "Resource": [bucket + "/node/locks/*"],
            }
        )
    return {"Version": "2012-10-17", "Statement": statements}


def identity(shared, seed, role):
    return {
        "AWS_ACCESS_KEY_ID": shared.derive(seed, role + "-id").hex()[:20],
        "AWS_SECRET_ACCESS_KEY": shared.derive(seed, role + "-secret").hex(),
        "AWS_REGION": "us-east-1",
        "ca.crt": (BASE / "tls/ca.pem").read_text(),
    }


def reserve(shared, growth):
    shared.select_media()
    print(json.dumps(disk_budget(Path("."), PROFILES, growth)))


def prepare(shared, lane, growth, root_seed):
    reserve(shared, growth)
    shared.exact_dir(shared.ETC)
    seed = shared.derive(root_seed, "native/" + lane)
    shared.match_or_write(shared.SEED, seed)
    # The operator envelope carries the original escrow seed; derive the lane key after unwrapping.
    for name in ("operator.oaep", "operator.fingerprint"):
        shared.match_or_write(shared.ETC / name, (BASE / name).read_bytes())
    config = {"identities": [], "policies": []}
    for role in ("writer", "reader"):
        creds = identity(shared, seed, role)
        family = "cnpg" if lane in ("authentik", "immich-cnpg") else lane
        shared.match_or_write(
            shared.ETC / f"{family}-{role}.json", json.dumps(creds, sort_keys=True).encode()
        )
        name = f"native-{lane}-{role}"
        config["identities"].append(
            {
                "name": name,
                "credentials": [
                    {
                        "accessKey": creds["AWS_ACCESS_KEY_ID"],
                        "secretKey": creds["AWS_SECRET_ACCESS_KEY"],
                    }
                ],
                "policyNames": [name],
            }
        )
        config["policies"].append(
            {"name": name, "content": json.dumps(bucket_policy(lane, role == "reader"))}
        )
    shared.match_or_write(shared.ETC / "s3.json", json.dumps(config).encode())
    shared.storage(initialize=True, service_account="soyspray-n-" + lane)


def request(shared, endpoint, local, method, key, role, data=None, headers=()):
    # No persistent curl config, private CA validation, and no credentials in argv or logs.
    args = [
        "curl",
        "--max-time",
        "12",
        "--max-filesize",
        "131072",
        "--silent",
        "--show-error",
        "--noproxy",
        "*",
        "--cacert",
        BASE / "tls/ca.pem",
        "-w",
        "\n%{http_code}",
    ]
    args += ["--head"] if method == "HEAD" else ["--request", method]
    # Node-0 curl 7.81 signs a Host without the port. Preserve the verified TLS IP
    # and signed authority, then connect to the real private or LAN port.
    target = "127.0.0.1:9443" if local else f"{ADDRESS}:{endpoint}"
    args += ["--connect-to", f"{ADDRESS}:443:{target}"]
    if data is not None:
        args += ["--data-binary", data]
    for header in headers:
        args += ["--header", header]
    config = b""
    if role:
        args += [
            "--aws-sigv4",
            "aws:amz:us-east-1:s3",
            "--config",
            "-",
            "--header",
            "x-amz-content-sha256:" + hashlib.sha256((data or "").encode()).hexdigest(),
        ]
        config = f'user = "{role["AWS_ACCESS_KEY_ID"]}:{role["AWS_SECRET_ACCESS_KEY"]}"\n'.encode()
    body, status = shared.run(*args, f"https://{ADDRESS}/{key}", input=config).rsplit(b"\n", 1)
    return int(status), body


def presign(authority, key, reader, date):
    """Produce a 60-second GET for a non-secret probe, signing the real Host including its port."""
    scope = date[:8] + "/us-east-1/s3/aws4_request"
    fields = {
        "X-Amz-Algorithm": "AWS4-HMAC-SHA256",
        "X-Amz-Credential": reader["AWS_ACCESS_KEY_ID"] + "/" + scope,
        "X-Amz-Date": date,
        "X-Amz-Expires": "60",
        "X-Amz-SignedHeaders": "host",
    }
    path = "/" + quote(key, safe="/-._~")
    query = urlencode(sorted(fields.items()), quote_via=quote)
    request = "\n".join(
        ["GET", path, query, "host:" + authority + "\n", "host", "UNSIGNED-PAYLOAD"]
    )
    to_sign = "\n".join(
        ["AWS4-HMAC-SHA256", date, scope, hashlib.sha256(request.encode()).hexdigest()]
    )
    signing_key = ("AWS4" + reader["AWS_SECRET_ACCESS_KEY"]).encode()
    for field in scope.split("/"):
        signing_key = hmac.digest(signing_key, field.encode(), "sha256")
    signature = hmac.new(signing_key, to_sign.encode(), "sha256").hexdigest()
    return path + "?" + query + "&X-Amz-Signature=" + signature


def advertised_get(port, key, reader, marker):
    target = presign(
        f"{ADDRESS}:{port}", key, reader, datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    )
    context = ssl.create_default_context(cadata=reader["ca.crt"])
    altered = target[:-1] + ("1" if target[-1] == "0" else "0")
    for path, expected in ((target, 200), (altered, 403)):
        conn = http.client.HTTPSConnection(ADDRESS, port, context=context, timeout=12)
        try:
            conn.request("GET", path)
            response = conn.getresponse()
            body = response.read(32768)
            need(response.status == expected, "Advertised authority presigned GET check failed")
            if expected == 200:
                need(body == marker.encode(), "Advertised authority returned a different marker")
            else:
                need(
                    ElementTree.fromstring(body).findtext("{*}Code") == "SignatureDoesNotMatch",
                    "Tampered signature was not rejected as a signature mismatch",
                )
        finally:
            conn.close()


def check_foreign_endpoints(shared, lane, reader, writer, offline_immich):
    # The separate active endpoints must reject both credentials of this lane.
    others = [
        (
            9443,
            "soyspray-home-pilot/?list-type=2&prefix=immich%2F",
            "soyspray-seagate-proxy.socket",
        )
    ]
    others.extend(
        (q["port"], q["bucket"] + "?list-type=2", f"soyspray-native-{other}-proxy.socket")
        for other, q in PROFILES.items()
        if other != lane
    )
    for port, foreign_path, unit in others:
        active = subprocess.run(["systemctl", "is-active", "--quiet", unit]).returncode == 0
        if port == 9443 and not offline_immich:
            need(active, "Original Immich receiver must remain active")
        if active:
            for creds in (reader, writer):
                code, body = request(shared, port, False, "GET", foreign_path, creds)
                reason = ElementTree.fromstring(body).findtext("{*}Code")
                need(
                    code == 403 and reason in {"AccessDenied", "InvalidAccessKeyId"},
                    "Foreign receiver accepted the identity or returned an unexpected error",
                )


def probe(shared, lane, local, offline_immich=False):
    p = PROFILES[lane]
    bucket = p["bucket"]
    prefix = p["object_prefix"] + (
        ".soyspray-native-probe/"
        if lane in ("longhorn", "node", "obsidian")
        else "receiver-verification/"
    )
    seed = shared.seed()
    writer = identity(shared, seed, "writer")
    reader = identity(shared, seed, "reader")

    def ask(method, path, credentials, expected, **options):
        status, body = request(shared, p["port"], local, method, path, credentials, **options)
        need(
            status in expected, f"{lane} {method} receiver probe expected {expected}, got {status}"
        )
        if status == 403:
            reason = ElementTree.fromstring(body).findtext("{*}Code")
            need(reason == "AccessDenied", f"{lane} IAM probe returned a different S3 denial")
        return status, body

    listing = bucket + "?list-type=2&max-keys=1&prefix=" + quote(prefix, safe="")
    key = bucket + "/" + prefix + "marker-v1"
    marker = "soyspray-native-verify-v1-" + lane
    couch = lane == "obsidian"
    if couch:
        key = bucket + "/" + prefix + "obsidian-main.json"
        # Prefix starts with a dot and cannot collide with an application run ID.
        ask("PUT", key, writer, {200, 412}, data=marker, headers=["If-None-Match: *"])
        ask("PUT", key, writer, {412}, data=marker, headers=["If-None-Match: *"])
        ask("GET", key, writer, {403})
        for creds in (reader, writer):
            ask("GET", listing, creds, {403})
    else:
        for creds in (reader, writer):
            ask("HEAD", bucket, creds, {200})
            ask("GET", bucket + "?location=", creds, {200})
            ask("GET", listing, creds, {200})
            ask("GET", bucket + "/outside-prefix", creds, {403})
        code, _ = ask("GET", key, reader, {200, 404})
        if code == 404:
            ask("PUT", key, writer, {200, 412}, data=marker, headers=["If-None-Match: *"])
    ask("GET", listing, None, {403})
    _, content = ask("GET", key, reader, {200})
    need(content == marker.encode(), "Owned marker content mismatch")
    _, part = ask("GET", key, reader, {206}, headers=["Range: bytes=0-3"])
    need(part == b"soys", "Range read mismatch")
    # Reader cannot create, delete, or start multipart. Tests touch only receiver-owned controls.
    negative = bucket + "/" + prefix + "permission-check-" + secrets.token_hex(16)
    if couch:
        negative += "/obsidian-main.json"
    else:
        ask("GET", negative, writer, {404})
    ask("PUT", negative, reader, {403}, data="permission-check", headers=["If-None-Match: *"])
    ask("DELETE", negative, reader, {403})
    ask("POST", negative + "?uploads=", reader, {403})
    if lane != "longhorn":
        ask("DELETE", negative, writer, {403})
    if not couch:
        # Create and abort only this invocation's incomplete synthetic multipart upload.
        _, xml = ask("POST", key + "?uploads=", writer, {200})
        upload_id = ElementTree.fromstring(xml).findtext("{*}UploadId")
        need(upload_id, "No multipart upload identifier returned")
        upload = key + "?uploadId=" + quote(upload_id, safe="")
        try:
            ask("GET", upload, writer, {200})
        finally:
            ask("DELETE", upload, writer, {204, 200})
    if not local:
        advertised_get(p["port"], key, reader, marker)
        check_foreign_endpoints(shared, lane, reader, writer, offline_immich)
    print(f"{lane} private_tls={local} role-bound checks passed")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action", choices=["inspect", "prepare", "mount", "private", "lan", "client"]
    )
    parser.add_argument("lane", choices=PROFILES)
    parser.add_argument("--growth-gib", type=int, default=0)
    parser.add_argument("--offline-immich", action="store_true")
    args = parser.parse_args()
    need(
        not args.offline_immich or (args.action == "lan" and args.lane == "obsidian"),
        "Offline Immich scope is only valid for the Obsidian LAN probe",
    )
    shared = load_common()
    os.umask(0o077)
    if args.action == "inspect":
        reserve(shared, args.growth_gib)
        return
    shared.exact_dir(ROOT)
    with (ROOT / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        root_seed = shared.seed() if args.action == "prepare" else None
        configure(shared, args.lane)
        if args.action == "prepare":
            prepare(shared, args.lane, args.growth_gib, root_seed)
        elif args.action == "mount":
            shared.storage(service_account="soyspray-n-" + args.lane)
        elif args.action == "private":
            for attempt in range(24):
                try:
                    probe(shared, args.lane, True)
                    break
                except (RuntimeError, subprocess.CalledProcessError):
                    if attempt == 23:
                        raise
                    time.sleep(4)
        elif args.action == "lan":
            probe(shared, args.lane, False, offline_immich=args.offline_immich)
        else:
            import secondary

            need(args.lane == "node", "Only the node profile initializes Restic")
            seed = shared.seed()
            writer = identity(shared, seed, "writer")
            uid = secondary.node_secret(shared, seed, writer)
            secondary.initialize_repo(shared, writer, request, uid)


if __name__ == "__main__":
    main()
