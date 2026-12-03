"""One bounded Obsidian logical export or restore on the independent node-1 executor."""

import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import selectors
import signal
import socket
import ssl
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote

import yaml

ROOT = Path(__file__).resolve().parents[3]
PRIVATE = Path.home() / ".config/soyspray/recovery"
ENDPOINT = "https://192.168.20.10:9448"
BUCKET = "obsidian-home-pilot"
SOURCE = "obsidian-main"
LIMIT = 64 * 1024**2


class PilotError(ValueError):
    """An operator-safe reason to stop the isolated pilot."""


def need(ok, message):
    if not ok:
        raise PilotError(message)


def bounded(stream):
    data = stream.read(LIMIT + 1)
    need(len(data) <= LIMIT, "Archive exceeds the pilot size limit.")
    return data


def docs(data):
    need(
        isinstance(data, dict) and "error" not in data and isinstance(data.get("rows"), list),
        "CouchDB did not return a complete result.",
    )
    result = {}
    for row in data["rows"]:
        doc = row.get("doc")
        need(
            isinstance(doc, dict)
            and isinstance(doc.get("_id"), str)
            and doc["_id"] == row.get("id")
            and doc["_id"] not in result
            and doc.get("_rev")
            and not doc.get("_conflicts")
            and not row.get("error"),
            "Incomplete or conflicted document.",
        )
        result[doc["_id"]] = doc
    need(
        data.get("offset") == 0 and data.get("total_rows") == len(result) and result,
        "CouchDB listing is empty or incomplete.",
    )
    return result


def native_data(att):
    need(
        "data" in att and not att.get("stub") and not att.get("follows"),
        "CouchDB returned an attachment without its body.",
    )
    raw = base64.b64decode(att["data"], validate=True)
    if att.get("digest", "").startswith("md5-"):
        expected = base64.b64decode(att["digest"][4:], validate=True)
        need(
            hmac.compare_digest(hashlib.md5(raw, usedforsecurity=False).digest(), expected),
            "CouchDB attachment checksum mismatch.",
        )
    return raw


def binary_data(doc, entries):
    children = doc.get("children")
    eden = doc.get("eden") or {}
    need(
        isinstance(children, list) and isinstance(eden, dict),
        "Unsupported binary chunk representation.",
    )
    digest = hashlib.sha256()
    total = 0
    for key in children:
        chunk = entries.get(key, eden.get(key))
        need(
            isinstance(chunk, dict) and isinstance(chunk.get("data"), str),
            "Binary attachment chunk missing.",
        )
        raw = base64.b64decode(chunk["data"], validate=True)
        total += len(raw)
        need(total <= LIMIT, "Binary attachment exceeds the pilot size limit.")
        digest.update(raw)
    need(doc.get("size") == total, "Restored binary attachment has the wrong size.")
    return total, digest.digest()


def verify(expected, restored, read_attachment):
    need(expected.keys() == restored.keys(), "Restored document inventory differs.")
    native = binary = total = 0

    def core(record):
        return {k: v for k, v in record.items() if k != "_attachments"}

    for key, doc in expected.items():
        other = restored[key]
        need(core(doc) == core(other), "Restored document or revision differs.")
        listed = doc.get("_attachments", {})
        actual = other.get("_attachments", {})
        need(listed.keys() == actual.keys(), "Restored attachment inventory differs.")
        for name, saved in listed.items():
            data = native_data(saved)
            need(
                saved.get("content_type") == actual[name].get("content_type")
                and hmac.compare_digest(data, read_attachment(key, name)),
                "CouchDB did not serve identical attachment bytes.",
            )
            native += 1
            total += len(data)
        if doc.get("type") == "newnote" and not doc.get("deleted"):
            size, digest = binary_data(doc, expected)
            size2, digest2 = binary_data(other, restored)
            need(
                size == size2 and hmac.compare_digest(digest, digest2),
                "Restored LiveSync binary differs.",
            )
            binary += 1
            total += size
    return {
        "documents": len(expected),
        "native_attachments": native,
        "livesync_binaries": binary,
        "verified_attachment_bytes": total,
        "attachment_verified": total > 0,
    }


def kube(*args, data=None, timeout=30):
    return engine(
        [
            "kubectl",
            "--kubeconfig",
            os.environ["SOYSPRAY_RECOVERY_KUBECONFIG"],
            "-n",
            "obsidian",
            *args,
        ],
        data=data,
        timeout=timeout,
    )


def stable_export(get):
    # CouchDB exposes opaque, endpoint-specific clustered sequence tokens.
    # Compare database metadata with the same endpoint on both sides of a
    # fresh primary-index read. Its row count must cover every live document.
    def state():
        info = json.loads(get(""))
        need(
            info.get("update_seq") is not None
            and info.get("purge_seq") is not None
            and type(info.get("doc_count")) is int
            and info["doc_count"] >= 0
            and type(info.get("doc_del_count")) is int
            and info["doc_del_count"] >= 0,
            "Incomplete CouchDB source metadata.",
        )
        return {key: info[key] for key in ("update_seq", "purge_seq", "doc_count", "doc_del_count")}

    start = state()
    data = get("/_all_docs?include_docs=true&attachments=true&conflicts=true&update=true")
    listing = json.loads(data)
    need(start == state(), "CouchDB changed during the export.")
    need(listing.get("total_rows") == start["doc_count"], "CouchDB document count changed.")
    return data


def source_endpoint():
    endpoint = json.loads(kube("get", "endpoints", "obsidian-livesync-svc-couchdb", "-o", "json"))
    peers = [
        address["targetRef"]
        for group in endpoint.get("subsets", [])
        if any(port["port"] == 5984 for port in group.get("ports", []))
        for address in group.get("addresses", [])
    ]
    need(
        len(peers) == 1 and peers[0]["kind"] == "Pod" and peers[0]["namespace"] == "obsidian",
        "Expected one Ready CouchDB source endpoint.",
    )
    return peers[0]["name"], peers[0]["uid"]


def source_get(pod, suffix):
    query = "http://127.0.0.1:5984/obsidian-main" + suffix
    shell = r"""set -eu
header=$(printf '%s:%s' "$COUCHDB_USER" "$COUCHDB_PASSWORD" | base64 | tr -d '\n')
printf 'header = "Authorization: Basic %s"\n' "$header" |
  curl -q --silent --fail --noproxy '*' --max-time 40 --max-filesize 67108864 --config - "$1"
"""
    cmd = [
        "kubectl",
        "--kubeconfig",
        os.environ["SOYSPRAY_RECOVERY_KUBECONFIG"],
        "--request-timeout=45s",
        "-n",
        "obsidian",
        "exec",
        pod,
        "-c",
        "couchdb",
        "--",
        "sh",
        "-ec",
        shell,
        "read",
        query,
    ]
    data = bytearray()
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        try:
            deadline = time.monotonic() + 50
            with selectors.DefaultSelector() as events:
                events.register(proc.stdout, selectors.EVENT_READ)
                while events.select(max(0, deadline - time.monotonic())):
                    chunk = os.read(proc.stdout.fileno(), 65536)
                    if not chunk:
                        need(proc.wait(timeout=2) == 0, "Source GET failed.")
                        return data
                    data.extend(chunk)
                    need(len(data) <= LIMIT, "Source exceeds the archive size limit.")
                    need(time.monotonic() < deadline, "Source GET timed out.")
                raise PilotError("Source GET timed out.")
        finally:
            if proc.poll() is None:
                proc.kill()


def export():
    pod, uid = source_endpoint()
    data = stable_export(lambda suffix: source_get(pod, suffix))
    need(source_endpoint() == (pod, uid), "CouchDB source identity changed.")
    items = docs(json.loads(data))
    for doc in items.values():
        for att in doc.get("_attachments", {}).values():
            native_data(att)
        if doc.get("type") == "newnote" and not doc.get("deleted"):
            binary_data(doc, items)
    return data


class EngineError(PilotError):
    """The runtime did not acknowledge a command."""


def engine(cmd, *, data=None, env=None, timeout=60):
    result = subprocess.run(cmd, input=data, capture_output=True, timeout=timeout, env=env)
    if result.returncode:
        raise EngineError("The isolated container operation failed.")
    return result.stdout


def owned_container(cli, name, owner, expected_id=None):
    names = (
        engine(
            [*cli, "ps", "-a", "--no-trunc", "--format", "{{.Names}}", "--filter", "name=" + name]
        )
        .decode()
        .splitlines()
    )
    if name not in (item.strip().lstrip("/") for item in names):
        return None
    entries = json.loads(engine([*cli, "inspect", name]))
    need(len(entries) == 1, "Ambiguous scratch container identity.")
    record = entries[0]
    identity = record.get("Id") or record.get("ID")
    labels = record["Config"].get("Labels") or {}
    need(
        re.fullmatch("[0-9a-f]{64}", identity or "")
        and record["Name"].lstrip("/") == name
        and labels.get("soyspray.vip/restore-owner") == owner
        and labels.get("soyspray.vip/purpose") == "obsidian-home-pilot"
        and (expected_id is None or expected_id == identity),
        "Refusing a foreign scratch container.",
    )
    return identity, record["State"]["Status"]


def remove_scratch(cli, name, owner, identity):
    # Inspect after every action, including a lost stop/remove acknowledgement.
    # Two consecutive name listings verify absence without treating a daemon error as absence.
    absent = 0
    required_absence_checks = 8 if identity is None else 2
    for _ in range(20):
        try:
            current = owned_container(cli, name, owner, identity)
        except (EngineError, subprocess.TimeoutExpired):
            absent = 0
            time.sleep(0.5)
            continue
        if current is None:
            absent += 1
            if absent >= required_absence_checks:
                return
        else:
            absent = 0
            identity, state = current
            try:
                if state in ("running", "restarting", "paused"):
                    engine([*cli, "stop", identity], timeout=20)
                else:
                    engine([*cli, "rm", identity], timeout=15)
            except (PilotError, subprocess.TimeoutExpired):
                pass
        time.sleep(0.5)
    raise PilotError("Scratch teardown remains unverified: " + name)


@contextmanager
def scratch_couch(config, run):
    runtime = config.get("container_runtime", "nerdctl")
    image = config["couch_image"]
    need(
        runtime in ("nerdctl", "podman", "docker")
        and re.fullmatch(r"docker.io/library/couchdb@sha256:[a-f0-9]{64}", image),
        "Supply a locally available digest-pinned official CouchDB image.",
    )
    cli = [runtime, "--namespace", "soyspray-secondary-home"] if runtime == "nerdctl" else [runtime]
    env = dict(os.environ, COUCHDB_USER="pilot", COUCHDB_PASSWORD=secrets.token_hex(32))
    owner = secrets.token_hex(16)
    name = "obs-home-" + run + "-" + owner
    need(owned_container(cli, name, owner) is None, "Scratch name is already occupied.")
    container = None
    try:
        receipt = (
            engine(
                [
                    *cli,
                    "create",
                    "--name",
                    name,
                    "--label",
                    "soyspray.vip/restore-owner=" + owner,
                    "--pull=never",
                    "--network=none",
                    "--label=soyspray.vip/purpose=obsidian-home-pilot",
                    "--log-driver=none",
                    "--memory=512m",
                    "--cpus=1",
                    "--pids-limit=256",
                    "--tmpfs",
                    "/opt/couchdb/data:rw,size=256m,uid=5984,gid=5984",
                    "-e",
                    "COUCHDB_USER",
                    "-e",
                    "COUCHDB_PASSWORD",
                    image,
                ],
                env=env,
            )
            .decode()
            .strip()
        )
        verified = owned_container(cli, name, owner)
        need(
            verified is not None and verified[0] == receipt,
            "Scratch create receipt does not match its immutable identity.",
        )
        container = verified[0]
        engine([*cli, "start", container])
        deadline = time.monotonic() + 1200

        def request(method, path, data=None):
            left = deadline - time.monotonic()
            need(left > 0, "The bounded CouchDB restore expired.")
            command = r"""set -eu
method=$1
path=$2
shift 2
auth=$(printf '%s:%s' "$COUCHDB_USER" "$COUCHDB_PASSWORD" | base64 | tr -d '\n')
exec curl -q --silent --fail --noproxy '*' --max-time 45 --max-filesize 67108864 \
  --config /dev/fd/3 -H 'Content-Type: application/json' -X "$method" \
  "http://127.0.0.1:5984$path" "$@" 3<<CONF
header = "Authorization: Basic $auth"
CONF
"""
            return engine(
                [
                    *cli,
                    "exec",
                    "-i",
                    container,
                    "sh",
                    "-ec",
                    command,
                    "probe",
                    method,
                    path,
                    *(["--data-binary", "@-"] if data is not None else []),
                ],
                data=data,
                timeout=min(60, left),
            )

        for _ in range(30):
            try:
                if json.loads(request("GET", "/_up")).get("status") == "ok":
                    break
            except (ValueError, subprocess.TimeoutExpired):
                pass
            time.sleep(1)
        else:
            raise PilotError("The isolated CouchDB did not start.")
        yield request
    finally:
        remove_scratch(cli, name, owner, container)


def restore(data, config, run):
    expected = docs(json.loads(data))
    database = "/secondary-home-pilot"
    with scratch_couch(config, run) as request:
        need(
            json.loads(request("PUT", database + "?n=1&q=1")).get("ok"),
            "Scratch database creation failed.",
        )
        batch = []
        for doc in expected.values():
            batch.append(doc)
            if len(batch) == 256:
                import_batch(request, database, batch)
                batch.clear()
        if batch:
            import_batch(request, database, batch)
        actual = docs(json.loads(request("GET", database + "/_all_docs?include_docs=true")))
        return verify(
            expected,
            actual,
            lambda key, name: request(
                "GET", database + "/" + quote(key, safe="") + "/" + quote(name, safe="")
            ),
        )


def import_batch(request, database, batch):
    answer = json.loads(
        request(
            "POST",
            database + "/_bulk_docs",
            json.dumps({"new_edits": False, "docs": batch}, separators=(",", ":")).encode(),
        )
    )
    need(
        isinstance(answer, list) and all(not row.get("error") for row in answer),
        "CouchDB rejected restored documents.",
    )


def store(config):
    import boto3
    from botocore.config import Config

    ca = Path(config["ca_file"])
    pem = ca.read_text().strip()
    need(pem.count("-----BEGIN CERTIFICATE-----") == 1, "Supply a single pinned home CA.")
    der = ssl.PEM_cert_to_DER_cert(pem)
    need(hashlib.sha256(der).hexdigest() == config["ca_sha256"], "Unexpected home CA.")
    return boto3.client(
        "s3",
        endpoint_url=ENDPOINT,
        region_name="us-east-1",
        verify=str(ca),
        aws_access_key_id=config["access_key"],
        aws_secret_access_key=config["secret_key"],
        config=Config(
            proxies={},
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            retries={"total_max_attempts": 2},
            connect_timeout=5,
            read_timeout=60,
        ),
    )


def credentials(role):
    if os.environ.get("SOYSPRAY_SECONDARY_ESCROW") == "1":
        sys.path.insert(0, str(ROOT / "playbooks/operations/recovery/secondary-home"))
        from secondary_escrow import read

        return read("obsidian-home-" + role)
    raw = engine(
        [
            str(ROOT / "soyspray-venv/bin/ansible-vault"),
            "view",
            "--vault-password-file",
            str(PRIVATE / "vault-password"),
            str(PRIVATE / f"obsidian-home-{role}.vault.yml"),
        ]
    )
    return yaml.safe_load(raw)


def previous(reader, key):
    # This identity can read one known key but has no ListBucket permission.
    try:
        response = reader.get_object(Bucket=BUCKET, Key=key, Range="bytes=0-0")
    except Exception as error:
        detail = getattr(error, "response", {})
        if (
            detail.get("ResponseMetadata", {}).get("HTTPStatusCode") == 404
            and detail.get("Error", {}).get("Code") == "NoSuchKey"
        ):
            return False
        raise
    response["Body"].close()
    need(response["ResponseMetadata"]["HTTPStatusCode"] == 206, "Unexpected exact-key probe.")
    return True


def saved(reader, key, run):
    response = reader.get_object(Bucket=BUCKET, Key=key)
    with response["Body"] as body:
        need(0 < response["ContentLength"] <= LIMIT, "Archive exceeds the pilot size limit.")
        data = bounded(body)
    manifest = response["Metadata"]
    need(
        response["ContentLength"] == len(data)
        and manifest.get("schema") == "obsidian-home-v1"
        and manifest.get("run") == run
        and manifest.get("source") == SOURCE
        and hmac.compare_digest(manifest.get("sha256", ""), hashlib.sha256(data).hexdigest()),
        "Stored run manifest or body digest differs.",
    )
    return data


def publish(writer, reader, key, run, data, reader_config):
    digest = hashlib.sha256(data).hexdigest()
    if not previous(reader, key):
        try:
            writer.put_object(
                Bucket=BUCKET,
                Key=key,
                Body=bytes(data),
                IfNoneMatch="*",
                ContentType="application/json",
                Metadata={
                    "schema": "obsidian-home-v1",
                    "run": run,
                    "source": SOURCE,
                    "sha256": digest,
                },
            )
            return {"status": "completed", "archive_bytes": len(data)}
        except Exception as error:
            code = getattr(error, "response", {}).get("ResponseMetadata", {}).get("HTTPStatusCode")
            # Reconcile a precondition failure or a lost response. Never issue a second PUT.
            if code != 412 and not previous(reader, key):
                raise
    stored = saved(reader, key, run)
    need(
        hmac.compare_digest(stored, data),
        "Run already exists with different content. Use its original restore ID.",
    )
    proof = restore(stored, reader_config, run)
    return {
        **proof,
        "archive_bytes": len(stored),
        "reused": True,
        "status": "completed" if proof["attachment_verified"] else "unverified",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("backup", "restore"))
    parser.add_argument("--run", required=True)
    args = parser.parse_args()
    need(
        socket.gethostname().split(".")[0] == "node-1",
        "Run the pilot on the independent node-1 executor.",
    )
    need(re.fullmatch("[a-z0-9][a-z0-9-]{0,31}", args.run), "Invalid pilot run ID.")
    reader_config = credentials("reader")
    reader = store(reader_config)
    key = f"pilot/{args.run}/obsidian-main.json"
    if args.action == "backup":
        report = publish(
            store(credentials("writer")), reader, key, args.run, export(), reader_config
        )
    else:
        report = restore(saved(reader, key, args.run), reader_config, args.run)
        report["status"] = "passed" if report["attachment_verified"] else "unverified"
    print(json.dumps(report))
    return 0 if report["status"] in ("completed", "passed") else 2


def interrupted(signum, frame):
    raise PilotError("The pilot was interrupted.")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupted)
    try:
        sys.exit(main())
    except Exception as error:
        # Backend errors can include private filenames, usernames, URLs and document IDs.
        print(
            json.dumps(
                {
                    "status": "failed",
                    "cause": str(error) if isinstance(error, PilotError) else type(error).__name__,
                }
            )
        )
        sys.exit(2)
