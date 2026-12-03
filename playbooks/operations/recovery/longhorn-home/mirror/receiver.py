"""Node-0 receiver for the single approved three-point AWS grant; private SSH stdio only."""

import fcntl
import hashlib
import http.client
import json
import os
import re
import resource
import socket
import ssl
import stat
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from anchor import ANCHORS, admit
from bridge import MAX_PACKED, MIB, mirror

GETS = 645
BYTES = 1_388_249_088
GIB = 1024 * MIB
HOST = "soyspray-recovery-au2-403732031071.s3.ap-southeast-2.amazonaws.com"
LANE = "soyspray-seagate-longhorn"
MOUNT = Path("/run") / LANE / "data"
MEDIA = Path("/srv/media")
LEAF = ".soyspray-aws-longhorn-bridge-v1"
ROOT = MOUNT / LEAF
OUTER_UUID = "07f14649-20b2-4564-846b-eb9940a404f1"
LUKS_UUID = "30e71039-4ca6-4408-a57e-9fded68350ba"
INNER_UUID = "f4bf0266-00d7-4350-9d36-b594ed79da49"
DIR = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
FILE = os.O_NOFOLLOW | os.O_NONBLOCK | os.O_RDONLY


class Refused(ValueError):
    """Only fixed local messages may be sent to the private operator channel."""


def require(condition, message):
    if not condition:
        raise Refused(message)


def show(*args):
    result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
    require(result.returncode == 0, "local identity check failed")
    return result.stdout.decode().strip()


def devno(device):
    return f"{os.major(device)}:{os.minor(device)}"


def media_identity():
    source, fs, uid, root = show(
        "findmnt", "-rnM", MEDIA, "-o", "SOURCE,FSTYPE,UUID,FSROOT"
    ).split()
    require((fs, uid, root) == ("ext4", OUTER_UUID, "/"), "wrong outer filesystem")
    parent = show("lsblk", "-ndo", "PKNAME", source)
    require(re.fullmatch(r"[a-zA-Z0-9_-]+", parent), "unexpected disk parent")
    disk = "/dev/" + parent
    require(
        show("lsblk", "-ndo", "MODEL", disk) == "One Touch w/PW"
        and show("lsblk", "-ndo", "TRAN", disk) == "usb",
        "wrong disk",
    )
    outer = MEDIA.stat().st_dev
    require(outer == os.stat(source).st_rdev, "outer mount changed")
    return outer


def fs_identity():
    require(socket.gethostname().split(".")[0] == "node-0" and os.geteuid() == 0, "wrong receiver")
    outer = media_identity()
    owned = MEDIA / f".{LANE}-v1"
    directory = owned.lstat()
    require(
        stat.S_ISDIR(directory.st_mode)
        and stat.S_IMODE(directory.st_mode) == 0o700
        and directory.st_dev == outer
        and directory.st_uid == 0,
        "untrusted backing directory",
    )
    image = owned / "native.luks"
    img = image.lstat()
    require(
        stat.S_ISREG(img.st_mode)
        and stat.S_IMODE(img.st_mode) == 0o600
        and img.st_dev == outer
        and img.st_uid == 0
        and img.st_nlink == 1
        and img.st_size == 16 * GIB
        and img.st_blocks * 512 >= img.st_size
        and show("cryptsetup", "luksUUID", image) == LUKS_UUID,
        "wrong backing image",
    )
    dm = Path("/dev/mapper") / LANE
    mapper = dm.stat()
    require(stat.S_ISBLK(mapper.st_mode), "invalid mapper")
    sysdev = Path("/sys/dev/block") / devno(mapper.st_rdev)
    expected = "CRYPT-LUKS2-" + LUKS_UUID.replace("-", "") + "-" + LANE
    require((sysdev / "dm/uuid").read_text().strip() == expected, "wrong mapped LUKS device")
    slaves = list((sysdev / "slaves").iterdir())
    loops = json.loads(
        show(
            "losetup",
            "--list",
            "--json",
            "--output",
            "NAME,BACK-INO,BACK-MAJ:MIN,OFFSET,SIZELIMIT",
            "--associated",
            image,
        )
    )["loopdevices"]
    require(len(slaves) == len(loops) == 1, "ambiguous backing chain")
    loop = loops[0]
    require(
        devno(os.stat(loop["name"]).st_rdev) == (slaves[0] / "dev").read_text().strip()
        and int(loop["back-ino"]) == img.st_ino
        and loop["back-maj:min"].strip() == devno(outer)
        and int(loop["offset"]) == int(loop["sizelimit"]) == 0,
        "loop backing changed",
    )
    fs, root, uid, device = show(
        "findmnt", "-rnM", MOUNT, "-o", "FSTYPE,FSROOT,UUID,MAJ:MIN"
    ).split()
    require(
        (fs, root, uid, device) == ("ext4", "/", INNER_UUID, devno(mapper.st_rdev)),
        "wrong destination mount",
    )
    return mapper.st_rdev


@contextmanager
def fd_open(name, flags, parent=None):
    fd = os.open(name, flags, dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)


@contextmanager
def open_root(create=False):
    """Yield a pinned private directory fd. Default is a read-only identity check."""
    device = fs_identity()
    with fd_open("/", DIR) as top, fd_open("run", DIR, top) as run, fd_open(LANE, DIR, run) as lane:
        with fd_open("data", DIR, lane) as mount:
            for fd in (top, run, lane, mount):
                s = os.fstat(fd)
                require(s.st_uid == 0 and not s.st_mode & 0o022, "untrusted mount parent")
            require(os.fstat(mount).st_dev == device, "mount changed")
            if create:
                try:
                    os.mkdir(LEAF, 0o700, dir_fd=mount)
                except FileExistsError:
                    pass
                os.fsync(mount)
            with fd_open(LEAF, DIR, mount) as fd:
                s = os.fstat(fd)
                require(
                    s.st_uid == 0 and stat.S_IMODE(s.st_mode) == 0o700 and s.st_dev == device,
                    "untrusted mirror directory",
                )
                yield fd


def boys_forecast():
    # Consume the same read-only capacity admission as the installed durable Longhorn operator.
    base = Path("/opt/soyspray-durable-home-proof")
    s = base.lstat()
    require(
        stat.S_ISDIR(s.st_mode) and s.st_uid == 0 and not s.st_mode & 0o022,
        "unsafe capacity operator",
    )
    for name, digests in {
        "capacity.py": {
            "316558269bc97719f2782a2f66bdc76b322783dfdea3f8f99d2fd7b1c84a9ddc",
            "9f933b29924ae94cf9913959047f3cc1fd61571bc5abe0d932278ec17b1f9f99",
        },
        "pilot.py": {"20079cac6fb8d8fd256a8b38b4a3f54e1a0f2e4f6376e1b749291df31eee9630"},
    }.items():
        path = base / name
        s = path.lstat()
        require(
            stat.S_ISREG(s.st_mode)
            and s.st_uid == 0
            and not s.st_mode & 0o022
            and 0 < s.st_size < 262144
            and hashlib.sha256(path.read_bytes()).hexdigest() in digests,
            "capacity operator source differs",
        )
    value = show(
        "/usr/bin/python3",
        "-IB",
        "-c",
        "import sys;sys.path.insert(0,'/opt/soyspray-durable-home-proof');import capacity,pilot;"
        "print(capacity.check(pilot.Api())['projected_additional_bytes'])",
    )
    require(value.isascii() and value.isdecimal(), "missing Boys reservation")
    return int(value)


def capacity(fd, remaining, staging, boys):
    inner = os.fstatvfs(fd)
    outer = os.statvfs(MEDIA)

    def room(fs, reserved):
        return fs.f_bavail * fs.f_frsize >= (fs.f_blocks * fs.f_frsize + 4) // 5 + reserved

    # Preserve 32 MQTT points, 1536 Boys captures, Vaultwarden + Boys buffer.
    protected = (32 * 174 + 1280) * MIB + max(boys, 1536 * 2 * MIB)
    require(room(inner, protected + remaining + 64 * MIB), "receiver reserve reached")
    require(room(outer, 64 * GIB + staging), "outer media reserve reached")


def other_staging():
    """Reserve future sibling images unless their exact, already allocated file is in use."""
    remaining = 0
    outer = MEDIA.stat().st_dev
    for lane, gib in (("authentik", 24), ("immich-cnpg", 24), ("node", 8), ("obsidian", 2)):
        base = MEDIA / f".soyspray-seagate-{lane}-v1"
        try:
            s = base.lstat()
            require(
                stat.S_ISDIR(s.st_mode)
                and stat.S_IMODE(s.st_mode) == 0o700
                and s.st_uid == 0
                and s.st_dev == outer,
                "unsafe sibling path",
            )
            image = base / "native.luks"
            s = image.lstat()
            require(
                stat.S_ISREG(s.st_mode)
                and stat.S_IMODE(s.st_mode) == 0o600
                and s.st_uid == 0
                and s.st_dev == outer
                and s.st_nlink == 1
                and s.st_size == gib * GIB
                and s.st_blocks * 512 >= s.st_size,
                "unverified sibling allocation",
            )
            name = "soyspray-seagate-" + lane
            dm = (Path("/dev/mapper") / name).stat()
            slaves = list((Path("/sys/dev/block") / devno(dm.st_rdev) / "slaves").iterdir())
            loop = json.loads(
                show(
                    "losetup",
                    "--list",
                    "--json",
                    "--output",
                    "NAME,BACK-INO,BACK-MAJ:MIN",
                    "--associated",
                    image,
                )
            )["loopdevices"]
            require(
                len(slaves) == len(loop) == 1
                and int(loop[0]["back-ino"]) == s.st_ino
                and loop[0]["back-maj:min"].strip() == devno(outer)
                and devno(os.stat(loop[0]["name"]).st_rdev)
                == (slaves[0] / "dev").read_text().strip()
                and os.stat(Path("/run") / name / "data").st_dev == dm.st_rdev,
                "unverified sibling mount",
            )
        except (FileNotFoundError, ValueError):
            remaining += gib * GIB
    return remaining


@contextmanager
def grant_ledger(rootfd):
    # Lock a stable root inode, including during creation/reopening of the journal.
    fcntl.flock(rootfd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        try:
            os.mkdir("grant-v1", 0o700, dir_fd=rootfd)
        except FileExistsError:
            pass
        os.fsync(rootfd)
        with fd_open("grant-v1", DIR, rootfd) as fd:
            s = os.fstat(fd)
            require(
                s.st_dev == os.fstat(rootfd).st_dev
                and s.st_uid == os.geteuid()
                and stat.S_IMODE(s.st_mode) == 0o700,
                "unsafe grant journal",
            )
            yield Ledger(fd)
    finally:
        fcntl.flock(rootfd, fcntl.LOCK_UN)


class Ledger:
    """An immutable fsynced entry precedes every GET, including failures and retries."""

    def __init__(self, directory):
        self.fd = directory
        self.gets = self.bytes = 0
        self.confirmed_gets = self.confirmed_bytes = 0
        limits = []
        # The budget has at most 645 reservation and 645 success records.
        with os.scandir(directory) as entries:
            names = []
            for entry in entries:
                require(len(names) < 2 * GETS, "oversized grant journal")
                names.append(entry.name)
        for name in sorted(names):
            if name.startswith("ok-"):
                require(re.fullmatch(r"ok-[0-9]{3}", name), "invalid completion record")
                index = int(name[3:]) - 1
                value = self.read(name)
                require(
                    0 <= index < len(limits)
                    and re.fullmatch(rb"[1-9][0-9]{0,6}\n", value)
                    and int(value) <= limits[index],
                    "invalid completed response size",
                )
                self.confirmed_gets += 1
                self.confirmed_bytes += int(value)
                continue
            require(name == f"{self.gets + 1:03d}" and self.gets < GETS, "invalid grant sequence")
            data = self.read(name)
            require(
                re.fullmatch(rb"(1048576|2162688) [0-9a-f]{64}\n", data), "damaged grant record"
            )
            limits.append(int(data.split()[0]))
            self.gets += 1
            self.bytes += limits[-1]
        require(self.bytes <= BYTES, "overspent grant")

    def read(self, name):
        with fd_open(name, FILE, self.fd) as record:
            s = os.fstat(record)
            require(
                stat.S_ISREG(s.st_mode)
                and stat.S_IMODE(s.st_mode) == 0o600
                and s.st_uid == os.geteuid()
                and s.st_dev == os.fstat(self.fd).st_dev
                and s.st_nlink == 1
                and 0 < s.st_size < 96,
                "invalid grant record",
            )
            return os.read(record, 96)

    def totals(self):
        return {
            "reserved_gets": self.gets,
            "reserved_bytes": self.bytes,
            "confirmed_http_200": self.confirmed_gets,
            "confirmed_body_bytes": self.confirmed_bytes,
            "reservations_without_confirmed_response": self.gets - self.confirmed_gets,
        }

    def complete(self, size, limit):
        require(0 < size <= limit, "invalid completion size")
        self.append(f"ok-{self.gets:03d}", f"{size}\n".encode())
        self.confirmed_gets += 1
        self.confirmed_bytes += size

    def reserve(self, key, limit):
        require(
            limit in (MIB, MAX_PACKED) and self.gets < GETS and self.bytes + limit <= BYTES,
            "AWS grant exhausted",
        )
        value = f"{limit} {hashlib.sha256(key.encode('ascii')).hexdigest()}\n".encode()
        self.append(f"{self.gets + 1:03d}", value)
        self.gets += 1
        self.bytes += limit

    def append(self, name, value):
        # If interrupted before fsync, an incomplete record stops the next invocation.
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        fd = os.open(name, flags, 0o600, dir_fd=self.fd)
        try:
            require(os.write(fd, value) == len(value), "short grant reservation")
            os.fsync(fd)
        finally:
            os.close(fd)
        os.fsync(self.fd)


def signed_target(url, key, now):
    require(
        re.fullmatch(r"backupstore/(?:[a-zA-Z0-9_-]+/)+[a-zA-Z0-9_-]+\.(?:cfg|blk)", key)
        and len(key) <= 256,
        "invalid key",
    )
    require(
        url.isascii() and 0 < len(url) <= 4096 and all(32 < ord(c) < 127 for c in url),
        "invalid grant",
    )
    u = urlsplit(url)
    require(
        u.scheme == "https"
        and u.netloc == HOST
        and u.path == "/longhorn/" + key
        and "#" not in url,
        "unexpected AWS grant origin or path",
    )
    items = parse_qsl(u.query, keep_blank_values=True, strict_parsing=True, max_num_fields=6)
    p = dict(items)
    fields = {
        "X-Amz-" + x
        for x in ("Algorithm", "Credential", "Date", "Expires", "SignedHeaders", "Signature")
    }
    require(
        len(items) == len(p) == 6
        and set(p) == fields
        and p["X-Amz-Algorithm"] == "AWS4-HMAC-SHA256"
        and p["X-Amz-SignedHeaders"] == "host"
        and re.fullmatch(r"[0-9a-f]{64}", p["X-Amz-Signature"]),
        "unexpected signature shape",
    )
    date = p["X-Amz-Date"]
    require(
        re.fullmatch(r"[0-9]{8}T[0-9]{6}Z", date)
        and re.fullmatch(
            r"[A-Z0-9]{16,32}/" + date[:8] + r"/ap-southeast-2/s3/aws4_request",
            p["X-Amz-Credential"],
        ),
        "unexpected credential scope",
    )
    start = datetime.strptime(date, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).timestamp()
    require(p["X-Amz-Expires"] == "120" and start <= now < start + 120, "expired or future grant")
    return u.path + "?" + u.query


def read_response(resp, limit):
    require(
        not resp.get_all("Transfer-Encoding")
        and not resp.get_all("Content-Range")
        and resp.get_all("Content-Encoding", []) in ([], ["identity"]),
        "AWS GET rejected",
    )
    lengths = resp.get_all("Content-Length", [])
    require(
        len(lengths) == 1 and re.fullmatch(r"[1-9][0-9]{0,6}", lengths[0]),
        "invalid response length",
    )
    length = int(lengths[0])
    require(length <= limit, "oversized response")
    return length


def fetch(target, limit):
    # A direct TLS connection, OS trust, one request per connection, no proxy/redirect/retry handler.
    conn = http.client.HTTPSConnection(HOST, timeout=20, context=ssl.create_default_context())
    try:
        conn.request("GET", target, headers={"Connection": "close", "Accept-Encoding": "identity"})
        with conn.getresponse() as response:
            # Validate the single HTTP frame before reading any object/error body.
            require(response.status == 200, "AWS GET rejected")
            length = read_response(response.headers, limit)
            data = response.read(length + 1)
            require(len(data) == length, "incomplete AWS object")
            return data
    finally:
        conn.close()


def exchange(message):
    sys.stdout.write(json.dumps(message, separators=(",", ":")) + "\n")
    sys.stdout.flush()
    answer = sys.stdin.buffer.readline(4098)
    require(answer.endswith(b"\n") and len(answer) <= 4097, "invalid private channel response")
    return answer[:-1].decode("ascii")


class Grants:
    def __init__(self, point, ledger, guard):
        self.point = point
        self.ledger = ledger
        self.guard = guard
        self.configs = {
            point.prefix + "volume.cfg",
            point.prefix + "backups/backup_" + point.backup + ".cfg",
        }
        self.blocks = None

    def admit_blocks(self, point, cfg_hash, hashes):
        require(
            self.blocks is None
            and point == self.point
            and re.fullmatch(r"[0-9a-f]{64}", cfg_hash)
            and 0 < len(hashes) <= point.mapped // (2 * MIB)
            and sorted(set(hashes)) == hashes
            and all(re.fullmatch(r"[0-9a-f]{64}", h) for h in hashes),
            "invalid bound block set",
        )
        ack = exchange(
            {"phase": "blocks", "volume": point.volume, "backup_sha256": cfg_hash, "keys": hashes}
        )
        require(ack == "accepted", "issuer rejected mapping")
        self.blocks = {point.prefix + f"blocks/{h[:2]}/{h[2:4]}/{h}.blk" for h in hashes}

    def get(self, key, limit):
        config = self.blocks is None and key in self.configs and limit == MIB
        block = self.blocks is not None and key in self.blocks and limit == MAX_PACKED
        require(config or block, "key outside admitted point")
        self.guard()
        url = exchange(
            {"phase": "config" if config else "block", "volume": self.point.volume, "key": key}
        )
        target = signed_target(url, key, time.time())
        self.ledger.reserve(key, limit)
        data = fetch(target, limit)
        self.ledger.complete(len(data), limit)
        return data


def live_points():
    def resource(kind, name):
        return json.loads(
            show(
                "/usr/local/bin/kubectl",
                "--kubeconfig=/etc/kubernetes/admin.conf",
                "--request-timeout=12s",
                "get",
                kind + ".longhorn.io",
                name,
                "-n",
                "longhorn-system",
                "-o",
                "json",
            )
        )

    return [admit(a, resource("volumes", a[0]), resource("backups", a[3])) for a in ANCHORS]


def main():
    if sys.argv[1:] == ["--accounting"]:
        with open_root() as root, fd_open("grant-v1", DIR, root) as journal:
            fcntl.flock(root, fcntl.LOCK_SH | fcntl.LOCK_NB)
            s = os.fstat(journal)
            require(
                s.st_dev == os.fstat(root).st_dev
                and s.st_uid == 0
                and stat.S_IMODE(s.st_mode) == 0o700,
                "unsafe grant journal",
            )
            print(json.dumps(Ledger(journal).totals(), sort_keys=True))
        return
    require(len(sys.argv) == 1, "unsupported receiver invocation")
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with open_root(create=True) as fd, grant_ledger(fd) as ledger:
        staging = other_staging()
        forecast, refreshed = 0, None

        def guard():
            nonlocal forecast, refreshed
            if refreshed is None or time.monotonic() - refreshed >= 120:
                forecast = boys_forecast()
                refreshed = time.monotonic()
            require(os.path.samestat(os.fstat(fd), ROOT.lstat()), "destination changed")
            capacity(fd, BYTES - ledger.bytes, staging, forecast)

        guard()
        for point in live_points():
            grants = Grants(point, ledger, guard)
            mirror(fd, point, grants.get, grants.admit_blocks)
        print(json.dumps({"phase": "done", "gets": ledger.gets, "bytes": ledger.bytes}), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Refused as error:
        print("Mirror receiver stopped:", error, file=sys.stderr)
        sys.exit(1)
    except (Exception, KeyboardInterrupt):
        # Never serialize exceptions, subprocess output, HTTP targets, or request/response bodies.
        print(
            "Mirror receiver stopped; inspect local grant accounting before resuming.",
            file=sys.stderr,
        )
        sys.exit(1)
