import fcntl
import hashlib
import hmac
import json
import os
import pwd
import re
import secrets
import stat
import subprocess
import sys
import tempfile
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

ETC = Path("/etc/soyspray-seagate")
MEDIA = Path("/srv/media")
OWNED = Path(".soyspray-seagate-pilot-v1")
FS_ID = ETC / "expected-fs.uuid"
SIZE = 16 * 1024**3
RESERVE_PERCENT = 20
MAP = "soyspray-seagate-pilot"
DM = Path("/dev/mapper") / MAP
DATA = Path("/run/soyspray-seagate/data")
BUCKET = "soyspray-home-pilot"
IP = "192.168.20.10"
IMAGE = Path("pilot.luks")
SEED = ETC / "seed"
CLIENT = ETC / "immich-home-pilot.json"


def run(*args, input=None):
    return subprocess.run(
        [str(a) for a in args], input=input, check=True, stdout=subprocess.PIPE
    ).stdout


def need(condition, message):
    if not condition:
        raise RuntimeError(message)


def exact_dir(path):
    path.mkdir(mode=0o700, exist_ok=True)
    s = path.lstat()
    need(
        stat.S_ISDIR(s.st_mode) and s.st_uid == 0 and stat.S_IMODE(s.st_mode) == 0o700,
        f"Unowned, linked or permissive directory: {path}",
    )


def atomic_new(path, value):
    """Publish without overwriting. Interrupted writes leave the final name untouched."""
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
        tmp.write(value)
        tmp.flush()
        os.fsync(tmp.fileno())
    try:
        os.link(temp, path)
    finally:
        temp.unlink()


def match_or_write(path, value):
    if path.exists():
        s = path.lstat()
        need(
            stat.S_ISREG(s.st_mode)
            and s.st_uid == 0
            and s.st_nlink == 1
            and not (s.st_mode & 0o077)
            and path.read_bytes() == value,
            f"Existing state differs: {path}",
        )
    else:
        atomic_new(path, value)


def select_media():
    need(not MEDIA.is_symlink(), "Media mount is a symlink")
    device, fs, identity, root = (
        run("findmnt", "-rnM", MEDIA, "-o", "SOURCE,FSTYPE,UUID,FSROOT").decode().split()
    )
    expected = FS_ID.read_text().strip()
    need(
        str(uuid.UUID(expected)) == expected
        and fs == "ext4"
        and identity == expected
        and root == "/",
        "Unexpected Seagate filesystem",
    )
    parent = run("lsblk", "-ndo", "PKNAME", device).decode().strip()
    need(re.fullmatch(r"[a-zA-Z0-9_-]+", parent), "Unexpected block parent")
    model = run("lsblk", "-ndo", "MODEL", "/dev/" + parent).decode().strip()
    transport = run("lsblk", "-ndo", "TRAN", "/dev/" + parent).decode().strip()
    need(model == "One Touch w/PW" and transport == "usb", "Not the approved Seagate")
    # Pin the mounted filesystem as the CWD before using any relative data path.
    os.chdir(MEDIA)
    need(
        Path(".").stat().st_dev == Path(device).stat().st_rdev, "Mount changed during verification"
    )


def seed():
    s = SEED.lstat()
    need(
        stat.S_ISREG(s.st_mode) and s.st_uid == 0 and s.st_nlink == 1 and not (s.st_mode & 0o077),
        "Unsafe seed ownership or mode",
    )
    value = SEED.read_bytes()
    need(len(value) == 32, "Invalid seed")
    return value


def derive(material, label):
    return hmac.digest(material, b"soyspray-seagate-v1/" + label.encode(), "sha256")


def policy(readonly=False):
    bucket = "arn:aws:s3:::" + BUCKET
    object_actions = ["s3:GetObject"]
    if not readonly:
        object_actions += [
            "s3:PutObject",
            "s3:DeleteObject",
            "s3:AbortMultipartUpload",
            "s3:ListMultipartUploadParts",
        ]
    return {
        "Version": "2012-10-17",
        "Statement": [
            {"Effect": "Allow", "Action": ["s3:GetBucketLocation"], "Resource": [bucket]},
            {
                "Effect": "Allow",
                "Action": ["s3:ListBucket"],
                "Resource": [bucket],
                "Condition": {"StringLike": {"s3:prefix": ["immich/*"]}},
            },
            {"Effect": "Allow", "Action": object_actions, "Resource": [bucket + "/immich/*"]},
        ],
    }


def prepare():
    select_media()
    exact_dir(ETC)
    if not SEED.exists():
        need(
            not OWNED.exists()
            and not CLIENT.exists()
            and not (ETC / "tls").exists()
            and not any(ETC.glob("*.oaep")),
            "Refusing to regenerate lost pilot identity",
        )
        atomic_new(SEED, secrets.token_bytes(32))
    material = seed()
    for recipient in ("node-1", "node-2", "operator"):
        public = ETC / (recipient + ".pem")
        fingerprint = run("openssl", "pkey", "-pubin", "-in", public, "-outform", "DER")
        match_or_write(
            ETC / (recipient + ".fingerprint"), hashlib.sha256(fingerprint).hexdigest().encode()
        )
        envelope = ETC / (recipient + ".oaep")
        if not envelope.exists():
            wrapped = run(
                "openssl",
                "pkeyutl",
                "-encrypt",
                "-pubin",
                "-inkey",
                public,
                "-pkeyopt",
                "rsa_padding_mode:oaep",
                "-pkeyopt",
                "rsa_oaep_md:sha256",
                input=material,
            )
            atomic_new(envelope, wrapped)
    print(hashlib.sha256(material).hexdigest())


def setup_tls():
    directory = ETC / "tls"
    if directory.exists():
        for name in ("ca.pem", "server.pem", "server.key"):
            need((directory / name).is_file(), "Incomplete TLS identity")
        run(
            "openssl",
            "verify",
            "-CAfile",
            directory / "ca.pem",
            "-verify_ip",
            IP,
            directory / "server.pem",
        )
        return
    with tempfile.TemporaryDirectory(dir=ETC) as tmp:
        t = Path(tmp)
        # The private CA key is ephemeral. Disaster recovery may establish new TLS trust.
        run(
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "ec",
            "-pkeyopt",
            "ec_paramgen_curve:P-256",
            "-nodes",
            "-keyout",
            t / "ca.key",
            "-out",
            t / "ca.pem",
            "-subj",
            "/CN=Soyspray Seagate pilot CA",
            "-days",
            "1825",
            "-addext",
            "basicConstraints=critical,CA:TRUE",
            "-addext",
            "keyUsage=critical,keyCertSign",
        )
        run(
            "openssl",
            "req",
            "-new",
            "-newkey",
            "ec",
            "-pkeyopt",
            "ec_paramgen_curve:P-256",
            "-nodes",
            "-keyout",
            t / "server.key",
            "-out",
            t / "server.csr",
            "-subj",
            "/CN=" + IP,
        )
        (t / "extensions").write_text(
            "basicConstraints=critical,CA:FALSE\nextendedKeyUsage=serverAuth\n"
            "subjectAltName=IP:" + IP + "\n"
        )
        run(
            "openssl",
            "x509",
            "-req",
            "-in",
            t / "server.csr",
            "-CA",
            t / "ca.pem",
            "-CAkey",
            t / "ca.key",
            "-set_serial",
            "0x" + secrets.token_hex(12),
            "-days",
            "825",
            "-extfile",
            t / "extensions",
            "-out",
            t / "server.pem",
        )
        publish = t / "publish"
        publish.mkdir(mode=0o700)
        for name in ("ca.pem", "server.pem", "server.key"):
            (t / name).rename(publish / name)
        publish.rename(directory)


def client_config(material, ca, readonly=False):
    identity = "immich-read" if readonly else "immich"
    return {
        "access_key": derive(material, identity + "-id").hex()[:20],
        "secret_key": derive(material, identity + "-secret").hex(),
        "restic_password": derive(material, "immich-restic").hex(),
        "ca_cert": ca,
    }


def credentials():
    setup_tls()
    material = seed()
    ca = (ETC / "tls/ca.pem").read_text()
    conf = {"identities": [], "policies": []}
    for readonly in (False, True):
        client = client_config(material, ca, readonly)
        if not readonly:
            match_or_write(CLIENT, json.dumps(client, sort_keys=True).encode())
        name = "immich-reader" if readonly else "immich-writer"
        conf["identities"].append(
            {
                "name": name,
                "credentials": [
                    {"accessKey": client["access_key"], "secretKey": client["secret_key"]}
                ],
                "policyNames": [name],
            }
        )
        conf["policies"].append({"name": name, "content": json.dumps(policy(readonly))})
    match_or_write(ETC / "s3.json", json.dumps(conf).encode())


def reader():
    import base64

    directory = Path("/etc/soyspray-seagate-escrow")
    material = run(
        "openssl",
        "pkeyutl",
        "-decrypt",
        "-inkey",
        directory / "recipient.key",
        "-pkeyopt",
        "rsa_padding_mode:oaep",
        "-pkeyopt",
        "rsa_oaep_md:sha256",
        input=base64.b64decode((directory / "seed.oaep.b64").read_text().strip(), validate=True),
    )
    need(len(material) == 32, "Invalid recovery seed")
    client = client_config(material, (directory / "ca.pem").read_text(), readonly=True)
    match_or_write(
        directory / "immich-home-reader.json", json.dumps(client, sort_keys=True).encode()
    )


def expected_uuid():
    return str(uuid.UUID(bytes=derive(seed(), "luks-uuid")[:16], version=4))


def number(device):
    return f"{os.major(device)}:{os.minor(device)}"


def device_matches(image):
    mapper = DM.stat()
    need(stat.S_ISBLK(mapper.st_mode), "Mapper is not a block device")
    sysdev = Path("/sys/dev/block") / number(mapper.st_rdev)
    crypto_id = "CRYPT-LUKS2-" + expected_uuid().replace("-", "") + "-" + MAP
    need((sysdev / "dm/uuid").read_text().strip() == crypto_id, "Different crypt target")
    slaves = list((sysdev / "slaves").iterdir())
    need(len(slaves) == 1, "Ambiguous kernel backing chain")
    entries = json.loads(
        run(
            "losetup",
            "--list",
            "--json",
            "--output",
            "NAME,BACK-INO,BACK-MAJ:MIN,OFFSET,SIZELIMIT",
            "--associated",
            image,
        )
    )
    devices = entries["loopdevices"]
    need(len(devices) == 1, "Expected exactly one loop device for the pilot image")
    loop = devices[0]
    file = image.stat()
    expected_dev = (slaves[0] / "dev").read_text().strip()
    need(
        number(Path(loop["name"]).stat().st_rdev) == expected_dev
        and str(loop["back-maj:min"]).strip() == number(file.st_dev)
        and int(loop["back-ino"]) == file.st_ino
        and int(loop["offset"]) == 0
        and int(loop["sizelimit"]) == 0,
        "Kernel mapping does not refer to the exact complete pilot file",
    )


def open_volume(image):
    need(
        run("cryptsetup", "luksUUID", image).decode().strip() == expected_uuid(),
        "Unexpected LUKS UUID",
    )
    if not DM.exists():
        run(
            "cryptsetup",
            "open",
            "--type",
            "luks",
            "--key-file",
            "-",
            image,
            MAP,
            input=derive(seed(), "disk-key"),
        )
    device_matches(image)


def check_image_file(path):
    info = path.lstat()
    need(
        stat.S_ISREG(info.st_mode)
        and info.st_uid == 0
        and stat.S_IMODE(info.st_mode) == 0o600
        and info.st_nlink == 1
        and info.st_size == SIZE
        and info.st_dev == Path(".").stat().st_dev,
        "Unexpected pilot image type, permissions, filesystem, link count or size",
    )


def expected_ext4_uuid():
    return str(uuid.UUID(bytes=derive(seed(), "ext4-uuid")[:16], version=4))


def staged_fs_action(signatures, blkid_rc, identified, fs_uuid):
    if not signatures and blkid_rc == 2 and not identified:
        return "create"
    if (
        len(signatures) == 1
        and blkid_rc == 0
        and signatures[0] == {"type": "ext4", "label": "soyspray-pilot", "uuid": fs_uuid}
        and identified.get("TYPE") == "ext4"
        and identified.get("UUID") == fs_uuid
        and identified.get("LABEL") == "soyspray-pilot"
        and "PTTYPE" not in identified
    ):
        return "reuse"
    raise RuntimeError("Unrecognized or ambiguous staged filesystem; preserving the image")


def inspect_staged_fs():
    signatures = json.loads(run("wipefs", "--no-act", "--json", "--output", "TYPE,LABEL,UUID", DM))[
        "signatures"
    ]
    probe = subprocess.run(
        ["blkid", "-p", "-o", "export", str(DM)], stdout=subprocess.PIPE, check=False
    )
    fields = dict(line.split("=", 1) for line in probe.stdout.decode().splitlines())
    return staged_fs_action(signatures, probe.returncode, fields, expected_ext4_uuid())


def finish_staging(staging):
    check_image_file(staging)
    # A retained .building never takes the LUKS-format path. Authenticate the retained header,
    # including when a previous attempt left the correct mapper already open.
    need(
        run("cryptsetup", "luksUUID", staging).decode().strip() == expected_uuid(),
        "Different staged LUKS UUID",
    )
    run(
        "cryptsetup",
        "open",
        "--type",
        "luks",
        "--test-passphrase",
        "--key-file",
        "-",
        staging,
        input=derive(seed(), "disk-key"),
    )
    open_volume(staging)
    need(
        run("dmsetup", "info", "-c", "--noheadings", "-o", "open", MAP).strip() == b"0",
        "Pilot mapper has an active opener or mount",
    )
    if inspect_staged_fs() == "create":
        run(
            "mkfs.ext4",
            "-q",
            "-E",
            "nodiscard",
            "-m",
            "1",
            "-U",
            expected_ext4_uuid(),
            "-L",
            "soyspray-pilot",
            DM,
        )
        need(inspect_staged_fs() == "reuse", "New pilot filesystem identity verification failed")
    run("cryptsetup", "close", MAP)
    # Rename publishes the same prepared inode, without replacing or deleting its contents.
    need(not os.path.lexists(IMAGE), "Final pilot image already exists")
    staging.rename(IMAGE)


def storage(initialize=False, *, service_account="soyspray-receiver"):
    select_media()
    marker = derive(seed(), "owner").hex().encode()
    if OWNED.exists():
        need(
            (OWNED / ".owner").is_file() and (OWNED / ".owner").read_bytes() == marker,
            "Unrecognized or missing Seagate state",
        )
    else:
        need(
            initialize and not (ETC / "image-ready").exists(),
            "Pilot directory missing; recovery required",
        )
        exact_dir(OWNED)
        atomic_new(OWNED / ".owner", marker)
    exact_dir(OWNED)
    os.chdir(OWNED)
    match_or_write(Path("operator-seed.oaep"), (ETC / "operator.oaep").read_bytes())
    match_or_write(Path("operator-key.sha256"), (ETC / "operator.fingerprint").read_bytes())
    if not IMAGE.exists():
        need(
            initialize and not (ETC / "image-ready").exists(),
            "Pilot image missing; recovery required",
        )
        staging = Path(".building")
        if not os.path.lexists(staging):
            need(not DM.exists(), "Conflicting mapper; inspect before allocating")
            usage = os.statvfs(".")
            reserve = (usage.f_blocks * usage.f_frsize * RESERVE_PERCENT + 99) // 100
            need(
                usage.f_bavail * usage.f_frsize >= SIZE + reserve,
                "Insufficient 20% free reserve on Seagate",
            )
            with staging.open("xb") as new:
                os.posix_fallocate(new.fileno(), 0, SIZE)
                os.fsync(new.fileno())
            run(
                "cryptsetup",
                "luksFormat",
                "--type",
                "luks2",
                "--batch-mode",
                "--uuid",
                expected_uuid(),
                "--key-file",
                "-",
                staging,
                input=derive(seed(), "disk-key"),
            )
        finish_staging(staging)
    check_image_file(IMAGE)
    open_volume(IMAGE)
    DATA.parent.mkdir(mode=0o755, exist_ok=True)
    need(
        not DATA.parent.is_symlink() and DATA.parent.stat().st_uid == 0,
        "Unsafe runtime mount parent",
    )
    DATA.parent.chmod(0o711)
    DATA.mkdir(mode=0o755, exist_ok=True)
    if not os.path.ismount(DATA):
        need(not DATA.is_symlink() and not any(DATA.iterdir()), "Shadowed data directory")
        run("mount", "-o", "nodev,nosuid,noexec", DM, DATA)
    need(DATA.stat().st_dev == DM.stat().st_rdev, "Data mount mismatch")
    account = pwd.getpwnam(service_account)
    store = DATA / "store"
    store.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(store, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        need(os.fstat(fd).st_dev == DM.stat().st_rdev, "Store is on another filesystem")
        os.fchown(fd, account.pw_uid, account.pw_gid)
        os.fchmod(fd, 0o700)
    finally:
        os.close(fd)
    # The unprivileged service creates any subdirectories of its writable store.
    match_or_write(ETC / "image-ready", expected_uuid().encode())


def verify_s3_response(raw, expected):
    body, status = raw.rsplit(b"\n", 1)
    # A rejected signature also returns 403. It must never count as an IAM denial.
    code = None
    if status != b"200":
        try:
            code = ET.fromstring(body).findtext("Code")
        except ET.ParseError:
            pass
    allowed = {
        "AccessDenied",
        "SignatureDoesNotMatch",
        "InvalidAccessKeyId",
        "NoSuchBucket",
        "NoSuchKey",
    }
    display = code if code in allowed else "other"
    need(
        status == expected.encode() and (expected != "403" or code == "AccessDenied"),
        f"S3 expected {expected}, received {status.decode(errors='replace')} ({display})",
    )


def check_client(private=False, only_get=False):
    writer = json.loads(CLIENT.read_text())
    reader_key = client_config(seed(), writer["ca_cert"], readonly=True)
    # curl 7.81 signs only the hostname in SigV4. Use the default HTTPS authority for the probe,
    # then connect the socket to the real 9443 port. TLS still validates the endpoint IP.
    bucket = f"https://{IP}/{BUCKET}"
    inside = bucket + "?list-type=2&max-keys=1&prefix=immich%2F"
    checks = [
        (writer, "GET", inside, "200"),
        (reader_key, "GET", inside, "200"),
        (writer, "GET", bucket + "?list-type=2&max-keys=1&prefix=outside%2F", "403"),
        (writer, "GET", bucket + "?list-type=2&max-keys=1", "403"),
        (writer, "GET", bucket + "/outside-bounds", "403"),
        (None, "GET", inside, "403"),
    ]
    if not only_get:
        checks.append(
            (reader_key, "PUT", bucket + "/immich/.pilot-boundary-" + secrets.token_hex(12), "403")
        )
    connect = f"{IP}:443:{'127.0.0.1' if private else IP}:9443"
    for auth, method, url, expected in checks:
        signing, config = [], b""
        if auth:
            signing = [
                "--aws-sigv4",
                "aws:amz:us-east-1:s3",
                "--config",
                "-",
                "-H",
                "x-amz-content-sha256:" + hashlib.sha256(b"").hexdigest(),
            ]
            config = f'user = "{auth["access_key"]}:{auth["secret_key"]}"\n'.encode()
        response = run(
            "curl",
            "--connect-to",
            connect,
            "--silent",
            "--show-error",
            "--max-time",
            "8",
            "--max-filesize",
            "65536",
            "--noproxy",
            "*",
            "--cacert",
            ETC / "tls/ca.pem",
            *signing,
            "-X",
            method,
            "-w",
            "\n%{http_code}",
            url,
            input=config,
        )
        verify_s3_response(response, expected)


def await_private():
    for attempt in range(18):
        try:
            check_client(private=True)
            return
        except (RuntimeError, subprocess.CalledProcessError):
            if attempt == 17:
                raise
            time.sleep(3)


if __name__ == "__main__":
    os.umask(0o077)
    actions = {
        "preflight": select_media,
        "prepare": prepare,
        "credentials": credentials,
        "storage": storage,
        "reader": reader,
        "initialize": lambda: storage(initialize=True),
        "await-private": await_private,
        "private-check": lambda: check_client(private=True),
        "check": check_client,
    }
    exact_dir(Path("/run/soyspray-seagate-control"))
    with open("/run/soyspray-seagate-control/lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        actions[sys.argv[1]]()
