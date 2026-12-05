"""Stage only a paused sibling's missing WAL, in a separate local Barman catalog."""

import base64
import gzip
import hashlib
import io
import re
import struct
import subprocess
from concurrent.futures import ThreadPoolExecutor

from pilot import (
    BARMAN,
    GIB,
    PLUGIN,
    get,
    lsn_number,
    require,
    signed_request,
    sql,
    valid_history,
    wal_bounds,
    write_state,
)
from steady import ROOT, load

SIZE = 16 * 1024**2
ORIGINS = {
    "authentik": ("authentik/postgresql", "authentik-postgresql"),
    "immich": ("immich/db", "immich-db-a-post-ssd-20260506"),
}
BUCKET = "immich-offsite-archive-au2"


def source_reader(p, source):
    prefix, server = ORIGINS[p.db]
    store = get("objectstores.barmancloud.cnpg.io", p.ns, p.db + "-offsite")
    config = store["spec"]["configuration"]
    archivers = [item for item in source["spec"]["plugins"] if item.get("isWALArchiver")]
    require(
        len(archivers) == 1
        and archivers[0]["name"] == PLUGIN
        and archivers[0]["parameters"]
        == {"barmanObjectName": p.db + "-offsite", "serverName": server}
        and config["destinationPath"] == f"s3://{BUCKET}/{prefix}/"
        and not config.get("endpointURL")
        and not config.get("wal", {}).get("compression"),
        "Unexpected production archive format or destination",
    )
    secret = p.db + "-offsite-writer"
    names = {
        "accessKeyId": "AWS_ACCESS_KEY_ID",
        "secretAccessKey": "AWS_SECRET_ACCESS_KEY",
        "region": "AWS_REGION",
    }
    require(
        config["s3Credentials"] == {k: {"name": secret, "key": v} for k, v in names.items()},
        "Unrecognized source archive identity",
    )
    values = get("secret", p.ns, secret)["data"]
    access, key, region = [
        base64.b64decode(values[name], validate=True).decode() for name in names.values()
    ]
    require(
        region == "ap-southeast-2"
        and all(re.fullmatch(r"[A-Za-z0-9/+=]+", s) for s in (access, key)),
        "Invalid production archive configuration",
    )

    def fetch(path):
        # Authentication goes over stdin to the pinned regional S3 hostname.
        result = subprocess.run(
            [
                "curl",
                "--silent",
                "--fail",
                "--proto",
                "=https",
                "--max-time",
                "75",
                "--retry",
                "2",
                "--max-filesize",
                str(SIZE),
                "--header",
                "x-amz-content-sha256: " + hashlib.sha256(b"").hexdigest(),
                "--aws-sigv4",
                f"aws:amz:{region}:s3",
                "--config",
                "-",
                f"https://{BUCKET}.s3.{region}.amazonaws.com/{prefix}/{server}/wals/{path}",
            ],
            input=f'user = "{access}:{key}"\n'.encode(),
            capture_output=True,
            timeout=240,
        )
        require(
            result.returncode == 0,
            f"Source archive read failed for {path} (curl {result.returncode})",
        )
        return result.stdout

    return fetch


def prepare(p, source, saved, token):
    primary = source["status"]["currentPrimary"]
    last, size = sql(
        p.ns,
        primary,
        "postgres",
        "SELECT last_archived_wal, pg_size_bytes(current_setting('wal_segment_size')) FROM pg_stat_archiver",
    ).split("|")
    require(int(size) == SIZE, "Unexpected WAL segment size")
    newest = wal_bounds(last, SIZE)[0] // SIZE
    oldest = lsn_number(saved["state"]["source_flush_lsn"]) // SIZE - 1
    parent = int(saved["state"]["timeline"], 16)
    child = int(last[:8], 16)
    require(
        child == parent + 1 and 0 < newest - oldest < 512, "Unbounded span or unexpected promotion"
    )
    require(
        p.capacity() > (newest - oldest + 5) * SIZE + max(6, saved["state"]["scratch"] + 2) * GIB,
        "Insufficient receiver reserve for immutable maintenance objects",
    )
    read_source = source_reader(p, source)
    reader, ca = p.archive_signing("reader")
    writer, _ = p.archive_signing("writer")
    scratch = f"archive/{p.server}/maintenance/{token}/"
    server = "wal-rescue"
    target = f"{p.bucket}/{scratch}{server}/wals/"

    receipt = ROOT / f"{p.db}-{token}-maintenance-wal.json"
    identity = {
        "source": source["metadata"]["uid"],
        "system": p.system,
        "catalog": scratch + server,
    }
    previous = load(receipt) if receipt.exists() else {}
    require(
        not previous or all(previous.get(k) == v for k, v in identity.items()),
        "Maintenance receipt belongs to a different source or catalog",
    )
    verified = previous.get("sha256", {})

    def put(path, data):
        packed = gzip.compress(data, compresslevel=1, mtime=0)
        _, status = signed_request(writer, ca, p.endpoint, target + path + ".gz", payload=packed)
        require(status in ("200", "201", "412"), "Maintenance archive write failed for " + path)
        stored, status = signed_request(reader, ca, p.endpoint, target + path + ".gz", binary=True)
        require(
            status == "200" and stored == packed, "Independent archive read mismatch for " + path
        )
        return hashlib.sha256(data).hexdigest()

    history_name = f"{child:08X}.history"
    history = read_source(history_name)
    expected = sql(p.ns, primary, "postgres", f"SELECT pg_read_file('pg_wal/{history_name}')")
    require(
        history.decode().strip() == expected.strip(), "Offsite and live timeline histories differ"
    )
    valid_history(gzip.compress(history), child, (newest + 1) * SIZE)
    last_row = [
        line.split()
        for line in history.decode().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ][-1]
    fork = lsn_number(last_row[1]) // SIZE
    require(
        int(last_row[0]) == parent and oldest <= fork <= newest,
        "Captured timeline is not the parent of this fork",
    )
    hashes = {history_name: put(history_name, history)}

    def copy(index):
        timeline = parent if index < fork else child
        name = f"{timeline:08X}{index // 256:08X}{index % 256:08X}"
        path = name[:16] + "/" + name
        if name in verified:
            compressed, status = signed_request(
                reader, ca, p.endpoint, target + path + ".gz", binary=True
            )
            require(status == "200", "Missing previously verified maintenance WAL " + name)
            with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as stream:
                data = stream.read(SIZE + 1)
            require(
                len(data) == SIZE and hashlib.sha256(data).hexdigest() == verified[name],
                "Previously verified maintenance WAL checksum changed: " + name,
            )
            return name, verified[name]
        data = read_source(path)
        require(len(data) == SIZE, "Truncated native WAL " + name)
        _, flags, page_tli, address, _, system, segment_size, block = struct.unpack_from(
            "<HHIQI4xQII", data
        )
        require(
            flags & 2
            and (page_tli == timeline or (index == fork and page_tli == parent))
            and (address, system, segment_size, block) == (index * SIZE, int(p.system), SIZE, 8192),
            "WAL does not match the captured PostgreSQL system and address: " + name,
        )
        return name, put(path, data)

    with ThreadPoolExecutor(max_workers=3) as workers:
        hashes.update(workers.map(copy, range(oldest, newest + 1)))
    write_state(receipt, {**identity, "sha256": hashes})
    existing = get("objectstores.barmancloud.cnpg.io", p.ns, p.replica)["spec"]["configuration"]
    require(
        existing["endpointURL"] == p.endpoint
        and existing["destinationPath"] == f"s3://{p.bucket}/archive/"
        and existing["endpointCA"] == {"name": "cnpg-home-ca", "key": "ca.crt"}
        and all(v["name"] == "cnpg-home-writer" for v in existing["s3Credentials"].values()),
        "Unexpected local backup store",
    )
    name = p.replica + "-" + token + "-wal"
    p.create(
        BARMAN,
        "ObjectStore",
        p.ns,
        name,
        {"configuration": {**existing, "destinationPath": f"s3://{p.bucket}/{scratch}"}},
    )
    # Include the CNPG v1 admission defaults so the compare-and-swap cleanup
    # matches the object actually stored by the API, including after a retry.
    return {
        "name": PLUGIN,
        "enabled": True,
        "isWALArchiver": False,
        "parameters": {"barmanObjectName": name, "serverName": server},
    }
