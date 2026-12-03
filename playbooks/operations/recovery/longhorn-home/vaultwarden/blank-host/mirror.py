"""Fetch the exact r2 manifest and its referenced immutable blocks using GET only."""

import base64
import hashlib
import http.client
import json
import re
import socket
import ssl
import stat
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

VOLUME = "pvc-814c6934-efcf-4ae3-94ab-2a5c575c9296"
BACKUP = "backup-lh-home-vw-first-r2"
TREE = "16f964d3667f3ea3f2ad39a1fd60055693011c307cb4a544a3c3f63076cb35b3"
IMAGE = "ghcr.io/dani-garcia/vaultwarden@sha256:93a29083d81bab3b29a34252662cd50d8191eeb248e2d9f9573ba455b4367934"
LABELS = {
    "source": "pvc-036959a8-7e3d-4cad-bf8c-104441df722d",
    "source-uid": "d2c3c8e5-b64e-4a10-9e44-a97395782db3",
    "point": "critical-52e1b44b-2a50-43c6-ae9a-d976169f0e31",
    "point-uid": "132dbf51-cf49-413f-95b5-66b80717de37",
    "captured": "2026-12-03T02:30:32Z",
    "image": IMAGE,
    "clone": VOLUME,
    "tree": TREE,
    "files": "64",
    "bytes": "5652801",
}
CHECKSUM = hashlib.sha512(VOLUME.encode()).hexdigest()
PREFIX = f"backupstore/volumes/{CHECKSUM[:2]}/{CHECKSUM[2:4]}/{VOLUME}/"
CA = "15568396a14c6a991cbfe0487d2b1343dfbb013c222fa91a218647f495179202"
MIB = 1024**2
BLOCK = 2 * MIB
MAPPED = 115343360
ESCROW = Path("/etc/soyspray-seagate-escrow")


def need(condition, message):
    if not condition:
        raise ValueError(message)


def references(volume, backup):
    need(
        volume["Name"] == VOLUME
        and int(volume["Size"]) == 1024 * MIB
        and volume.get("BackingImageName") in (None, "", '""'),
        "Unexpected source volume",
    )
    need(
        backup["Name"] == backup["SnapshotName"] == BACKUP
        and backup["VolumeName"] == VOLUME
        and backup["CreatedTime"] == "2026-12-03T03:01:39Z"
        and int(backup["Size"]) == MAPPED
        and backup["CompressionMethod"] == "lz4",
        "Different native backup",
    )
    need(
        all(backup["Labels"].get("soyspray-" + k) == v for k, v in LABELS.items()),
        "Source capture receipts differ",
    )
    block_size = (backup.get("Parameters") or {}).get("backup-block-size", "")
    need(block_size in ("", "0", "2Mi", "2097152"), "Non-default native block size")
    mappings = backup["Blocks"]
    need(len(mappings) == MAPPED // BLOCK, "Unexpected map count")
    offsets = set()
    hashes = set()
    for mapping in mappings:
        offset, key = mapping["Offset"], mapping["BlockChecksum"]
        need(
            type(offset) is int
            and 0 <= offset <= 1024 * MIB - BLOCK
            and offset % BLOCK == 0
            and offset not in offsets,
            "Invalid block extent",
        )
        need(
            isinstance(key, str) and re.fullmatch("[0-9a-f]{64}", key),
            "Invalid block hash",
        )
        offsets.add(offset)
        hashes.add(key)
    return [
        "blocks/" + key[:2] + "/" + key[2:4] + "/" + key + ".blk"
        for key in sorted(hashes)
    ]


def private(path):
    info = path.lstat()
    need(
        stat.S_ISREG(info.st_mode) and info.st_uid == 0 and not (info.st_mode & 0o077),
        "Escrow ownership or permissions differ",
    )


def reader():
    sys.path.insert(0, "/opt/soyspray-native-home")
    import native
    import receiver_common as shared

    private(ESCROW / "recipient.key")
    private(ESCROW / "seed.oaep.b64")
    root_seed = subprocess.run(
        [
            "openssl",
            "pkeyutl",
            "-decrypt",
            "-inkey",
            ESCROW / "recipient.key",
            "-pkeyopt",
            "rsa_padding_mode:oaep",
            "-pkeyopt",
            "rsa_oaep_md:sha256",
        ],
        input=base64.b64decode(
            (ESCROW / "seed.oaep.b64").read_bytes().strip(), validate=True
        ),
        capture_output=True,
        check=True,
        timeout=10,
    ).stdout
    need(len(root_seed) == 32, "Escrow seed not recovered")
    seed = shared.derive(root_seed, "native/longhorn")
    role = {
        "AWS_ACCESS_KEY_ID": shared.derive(seed, "reader-id").hex()[:20],
        "AWS_SECRET_ACCESS_KEY": shared.derive(seed, "reader-secret").hex(),
    }
    ca = (ESCROW / "ca.pem").read_text()
    need(
        hashlib.sha256(ssl.PEM_cert_to_DER_cert(ca.strip())).hexdigest() == CA,
        "Wrong CA",
    )
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    tls.load_verify_locations(cadata=ca)

    def fetch(suffix, limit):
        authority = "192.168.20.10:9444"
        key = "longhorn-home/longhorn/" + PREFIX + suffix
        date = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        request = native.presign(authority, key, role, date)
        conn = http.client.HTTPSConnection(
            "192.168.20.10", 9444, context=tls, timeout=12
        )
        try:
            conn.request("GET", request)
            response = conn.getresponse()
            need(
                response.status == 200,
                "Exact object GET failed (HTTP %d)" % response.status,
            )
            length = int(response.getheader("Content-Length", "-1"))
            need(0 < length <= limit, "Object exceeds bound or length missing")
            data = response.read(length + 1)
            need(len(data) == length, "Truncated object")
            return data
        finally:
            conn.close()

    return fetch


def mirror(directory, fetch):
    root = directory / PREFIX
    root.mkdir(parents=True)
    used = requests = 0

    def save(key, limit):
        nonlocal used, requests
        need(requests < 57, "GET bound exceeded")
        data = fetch(key, min(limit, 128 * MIB - used))
        need(
            0 < len(data) <= limit and used + len(data) <= 128 * MIB,
            "Transfer bound exceeded",
        )
        path = root / key
        path.parent.mkdir(exist_ok=True, parents=True)
        with path.open("xb") as output:
            output.write(data)
        requests += 1
        used += len(data)
        return data

    volume = json.loads(save("volume.cfg", MIB))
    backup = json.loads(save("backups/backup_" + BACKUP + ".cfg", MIB))
    for key in references(volume, backup):
        save(key, BLOCK + 65536)
    print(f"Mirrored {requests} exact object GETs, {used} bytes")


if __name__ == "__main__":
    try:
        target = Path(sys.argv[1])
        need(
            socket.gethostname().split(".")[0] == "node-1"
            and re.fullmatch(
                r"/run/soyspray-vw-r2\.[A-Za-z0-9]{10}/native/store", str(target)
            ),
            "Wrong scratch host or path",
        )
        mount = subprocess.check_output(
            ["findmnt", "-n", "-o", "FSTYPE,TARGET", "-T", target.parent], text=True
        ).split()
        need(
            mount == ["tmpfs", str(target.parent.parent)] and not target.exists(),
            "Wrong scratch mount",
        )
        mirror(target, reader())
    except Exception as error:
        # HTTP and JSON exceptions can carry object content or signed URLs.
        print(
            "GET-only mirror failed:",
            (
                str(error)
                if type(error) is ValueError
                and str(error).startswith("Exact object GET")
                else type(error).__name__
            ),
            file=sys.stderr,
        )
        raise SystemExit(1) from None
