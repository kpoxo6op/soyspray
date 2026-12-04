"""One isolated Authentik recovery from the registered December archive without the source DB."""

import argparse
import fcntl
import gzip
import hashlib
import io
import json
import os
import re
import resource
import socket
import stat
import struct
import subprocess
from contextlib import ExitStack
from pathlib import Path
from urllib.parse import quote
from xml.etree import ElementTree

import pilot as p

ROOT = Path("/var/lib/soyspray-cnpg-home")
SOURCE = "authentik"
SERVER = "home-authentik-continuous"
HOME_UID = "016f538f-d759-4734-a204-3f06cf91f433"
NS_UID = "17d4cc8d-3985-4061-8204-8a3a04f53235"
SCHEDULE_UID = "a752a34d-f18b-4fd8-911a-0874d72e9a48"
PG_IMAGE = "ghcr.io/cloudnative-pg/postgresql"
DIGEST = "b1deeed2aa998b2f381e39c5cadb9ec06127708c8bd62965743af19abf21628f"
BASE = "20261203T040912"
WITNESS = "20261203T091700"
CR_UID = {
    BASE: "b01102ba-ec86-4066-978d-23d746db5f1d",
    WITNESS: "019513d9-3f8d-4534-a91c-8a74ff8d376f",
}
PREFIX = "0000001C00000076000000"
WAL = PREFIX + "E3"
TLI = 28
SEG = 16 * 1024**2
STOP = "76/E30B19A0"
NATIVE = ["nerdctl", "--namespace", "k8s.io"]
EMPTY = (
    "pods",
    "services",
    "jobs",
    "pvc",
    "rolebindings",
    "networkpolicies",
    "clusters.postgresql.cnpg.io",
    "backups.postgresql.cnpg.io",
    "objectstores.barmancloud.cnpg.io",
    "deployments",
    "statefulsets",
    "daemonsets",
    "cronjobs",
)


def registry(name):
    st = ROOT.lstat()
    p.require(
        stat.S_ISDIR(st.st_mode) and st.st_uid == 0 and not st.st_mode & 0o077,
        "Unsafe local CNPG registry",
    )
    fd = os.open(ROOT / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        st = os.fstat(fd)
        p.require(
            stat.S_ISREG(st.st_mode)
            and st.st_uid == 0
            and not st.st_mode & 0o077
            and st.st_nlink == 1
            and 0 < st.st_size <= 1048576,
            "Unsafe registry receipt",
        )
        return json.loads(stream.read(st.st_size))


def namespace(x):
    ns = p.get("namespace", "default", x.drill)["metadata"]
    p.require(
        ns["uid"] == NS_UID
        and not ns.get("deletionTimestamp")
        and ns["labels"].get("soyspray.vip/cnpg-home-lane") == SOURCE,
        "Wrong isolated namespace",
    )


def empty(x):
    namespace(x)
    p.require(
        not p.kube("get", ",".join(EMPTY), "-n", x.drill, "-o", "name"), "Occupied drill namespace"
    )


class Offline(p.Pilot):
    def __init__(self, token):
        p.require(re.fullmatch("[0-9a-f]{32}", token), "Invalid RAM token")
        super().__init__(SOURCE, "off" + token[:9])
        self.server = SERVER
        self.ram_token = token
        self.labels["soyspray.vip/offline-proof"] = token
        self.scratch_node, self.scratch = "node-1", 3
        self.spec = {"imageName": PG_IMAGE + ":17.5@sha256:" + DIGEST, "postgresql": {}}
        self.owned = {}

    def create(self, api, kind, ns, name, spec):
        p.require(
            ns == self.drill
            and name == self.restored
            and (api, kind)
            in {
                (p.PG, "Cluster"),
                (p.BARMAN, "ObjectStore"),
                ("networking.k8s.io/v1", "NetworkPolicy"),
            },
            "Outside isolated restore",
        )
        namespace(self)
        body = {
            "apiVersion": api,
            "kind": kind,
            "metadata": {"name": name, "namespace": ns, "labels": self.labels},
            "spec": spec,
        }
        uid = p.kube("create", "-f", "-", "-o", "jsonpath={.metadata.uid}", body=json.dumps(body))
        p.require(re.fullmatch("[0-9a-f-]{36}", uid), "Missing created resource identity")
        self.owned[kind.lower() + "." + api.split("/")[0]] = uid

    def cleanup_owned(self):
        namespace(self)
        for kind in (
            "cluster.postgresql.cnpg.io",
            "backup.postgresql.cnpg.io",
            "objectstore.barmancloud.cnpg.io",
            "networkpolicy.networking.k8s.io",
        ):
            obj = p.get(kind, self.drill, self.restored)
            if obj:
                p.require(
                    self.owned.get(kind) == obj["metadata"]["uid"]
                    and p.contains(obj["metadata"]["labels"], self.labels),
                    "Scratch identity changed",
                )
        self.teardown(self.drill, self.restored)
        if hasattr(self, "ram_uid"):
            self.ram_remove_pv()
        self.ram_released()
        empty(self)


def control(x):
    cl = p.get("cluster.postgresql.cnpg.io", x.ns, x.src)
    sc = p.get("scheduledbackup.postgresql.cnpg.io", x.ns, x.schedule)
    p.require(
        cl["metadata"]["uid"] == x.uid
        and cl["status"]["systemID"] == x.system
        and not cl["metadata"].get("deletionTimestamp")
        and cl["spec"]["imageName"] == PG_IMAGE + ":17.5"
        and not cl["spec"]["postgresql"].get("shared_preload_libraries")
        and sc["metadata"]["uid"] == SCHEDULE_UID
        and not sc["metadata"].get("deletionTimestamp")
        and sc["spec"]["cluster"]["name"] == x.src,
        "Original source/schedule identity changed",
    )
    steady = registry("authentik-continuous.json")
    proof = registry("authentik-proof.json")
    p.require(
        steady["proof"] == proof
        and proof["source"] == x.uid
        and proof["system_id"] == x.system
        and proof["bucket"] == x.bucket
        and proof["endpoint"] == x.endpoint
        and proof["timeline"] == TLI
        and steady["cluster_uid"] == HOME_UID
        and steady["timeline"] == "0000001C"
        and proof["postgres_stop"]["application_row_exists"] is True
        and steady["covered_bases_with_history"].get(BASE) == [PREFIX + "C0", PREFIX + "C1"],
        "Unregistered local source/base",
    )
    return proof, steady["base_object_sizes"][BASE]


def native_base_inventory(x, reader, expected):
    prefix = f"archive/{SERVER}/base/{BASE}/"
    body, code = p.signed_request(
        *reader, x.endpoint, x.bucket + "?list-type=2&max-keys=3&prefix=" + quote(prefix, safe="")
    )
    p.require(code == "200", "Missing local base inventory")
    xml = ElementTree.fromstring(body)
    rows = xml.findall("{*}Contents")
    keys = {row.findtext("{*}Key") for row in rows}
    p.require(
        xml.tag.rsplit("}", 1)[-1] == "ListBucketResult"
        and xml.findtext("{*}IsTruncated") == "false"
        and keys == {prefix + "backup.info", prefix + "data.tar.gz"}
        and len(rows) == expected["objects"] == 2
        and all(
            row.findtext("{*}Size", "").isdecimal() and int(row.findtext("{*}Size")) > 0
            for row in rows
        )
        and sum(int(row.findtext("{*}Size")) for row in rows) == expected["bytes"],
        "Registered base inventory differs",
    )


def metadata(x, reader, bid, directory):
    body, code = p.signed_request(*reader, x.endpoint, directory + f"base/{bid}/backup.info")
    p.require(code == "200", "Registered Barman metadata unavailable")
    rows = [line.split("=", 1) for line in body.splitlines() if "=" in line]
    values = dict(rows)
    obj = p.get("backup.postgresql.cnpg.io", x.ns, SERVER + "-daily-" + bid.replace("T", ""))
    b, m = obj["status"], obj["metadata"]
    p.require(
        len(values) == len(rows)
        and m["uid"] == CR_UID[bid]
        and not m.get("deletionTimestamp")
        and obj["spec"]["cluster"]["name"] == SERVER
        and b["backupId"] == bid
        and b["phase"] == "completed"
        and b["pluginMetadata"]["clusterUID"] == HOME_UID
        and b["pluginMetadata"]["name"] == p.PLUGIN
        and b["pluginMetadata"]["timeline"] == str(TLI)
        and values["status"] == "DONE"
        and values["systemid"] == x.system
        and values["timeline"] == str(TLI)
        and values["version"] == "170005"
        and values.get("parent_backup_id") in (None, "", "None")
        and values.get("tablespaces") in (None, "", "None", "[]")
        and values["backup_name"] == "backup-" + bid.replace("T", "")
        and all(
            values[a] == b[c]
            for a, c in (
                ("begin_wal", "beginWal"),
                ("end_wal", "endWal"),
                ("begin_xlog", "beginLSN"),
                ("end_xlog", "endLSN"),
            )
        ),
        "Source registry and Barman catalog disagree",
    )
    return values


def segment_range(base, witness):
    p.require(
        [base["begin_wal"], base["end_wal"]] == [PREFIX + "C0", PREFIX + "C1"]
        and witness["begin_wal"] == WAL
        and witness["end_wal"] == PREFIX + "E4"
        and p.lsn_number(base["begin_xlog"])
        <= p.lsn_number(base["end_xlog"])
        < p.lsn_number(witness["begin_xlog"])
        < p.lsn_number(STOP)
        < p.lsn_number(witness["end_xlog"]),
        "Outside registered WAL bounds",
    )
    for row in (base, witness):
        for side in ("begin", "end"):
            lo, hi = p.wal_bounds(row[side + "_wal"], SEG)
            p.require(lo <= p.lsn_number(row[side + "_xlog"]) <= hi, "Catalog LSN outside segment")
    return [PREFIX + f"{i:02X}" for i in range(0xC0, 0xE4)]


def crc32c(data):
    crc = 0xFFFFFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ (0x82F63B78 if crc & 1 else 0)
    return crc ^ 0xFFFFFFFF


def sealed_switch(packed, system):
    p.require(0 < len(packed) <= 17 * 1024**2, "Oversized WAL")
    with gzip.GzipFile(fileobj=io.BytesIO(packed)) as reader:
        raw = reader.read(SEG + 1)
    p.require(len(raw) == SEG, "Incomplete WAL")
    start, _ = p.wal_bounds(WAL, SEG)
    magic, flags, tli, address, _, identity, size, block = struct.unpack_from("<HHIQI4xQII", raw)
    p.require(
        magic == 0xD116
        and flags & 2
        and (tli, address, identity, size, block) == (TLI, start, int(system), SEG, 8192),
        "Wrong PostgreSQL 17 WAL geometry/source",
    )
    # A SWITCH record has only a 24-byte header, ending on an 8-byte boundary. Its CRC
    # might itself end in zero octets, so align the last nonzero byte to discover its end.
    end = (len(raw.rstrip(b"\0")) + 7) // 8 * 8
    offset = end - 24
    p.require(
        40 <= offset <= SEG - 24 and offset % 8192 <= 8192 - 24, "Invalid terminal record location"
    )
    header = raw[offset:end]
    length, xid, prev, info, rmid, crc = struct.unpack("<IIQBB2xI", header)
    lsn = p.lsn_text(start + offset)
    p.require(
        (length, xid, info, rmid) == (24, 0, 0x40, 0)
        and 0 < prev < start + offset
        and crc32c(header[:20]) == crc
        and lsn == STOP,
        "Unexpected terminal SWITCH or CRC",
    )
    return raw, lsn


def archive(x):
    proof, expected = control(x)
    reader = x.archive_signing("reader")
    directory = f"{x.bucket}/archive/{SERVER}/"
    native_base_inventory(x, reader, expected)
    base = metadata(x, reader, BASE, directory)
    witness = metadata(x, reader, WITNESS, directory)
    for name in segment_range(base, witness):
        _, code = p.signed_request(
            *reader, x.endpoint, directory + f"wals/{name[:16]}/{name}.gz", "--head"
        )
        p.require(code == "200", "Missing closed WAL in registered local interval")
    h, code = p.signed_request(
        *reader, x.endpoint, directory + "wals/0000001C.history.gz", binary=True, limit=65536
    )
    p.require(code == "200", "Missing timeline history")
    p.valid_history(h, TLI, p.lsn_number(base["begin_xlog"]))

    def terminal():
        buf, code = p.signed_request(
            *reader, x.endpoint, directory + f"wals/{WAL[:16]}/{WAL}.gz", binary=True
        )
        p.require(code == "200", "Registered terminal WAL unavailable")
        raw, stop = sealed_switch(buf, x.system)
        return raw, stop, hashlib.sha256(buf).digest()

    raw, stop, digest = terminal()
    p.require(
        p.existing_scratch(base, proof["restore_bytes"], stop, SEG, 4) == 3,
        "Base exceeds 3 GiB restore capacity",
    )
    return raw, stop, digest, terminal


def native_decode(raw, token):
    tag = PG_IMAGE + "@sha256:" + DIGEST
    local = subprocess.run(
        [*NATIVE, "image", "inspect", "--format", "{{json .RepoDigests}}", DIGEST],
        capture_output=True,
        timeout=15,
    )
    p.require(
        local.returncode == 0 and tag in json.loads(local.stdout),
        "Pinned PostgreSQL 17 decoder unavailable",
    )
    name = "soyspray-offline-wal-" + token
    parser = r"""set -euo pipefail
umask 077
cat >"/wal/$1"
test "$(wc -c <"/wal/$1")" -eq 16777216
"$(pg_config --bindir)/pg_waldump" -p /wal -t 28 -s 76/E3000000 -e 76/E4000000 "$1" "$1" |
awk '/^rmgr:/ { n++; switchrec=($2=="XLOG" && $0 ~ /desc: SWITCH([ ,]|$)/); row=$0; sub(/^.*lsn: /,"",row); sub(/,.*/,"",row) }
END { if (n<1 || !switchrec || row!="76/E30B19A0") exit 1; print n, row }' """

    def cli(*args):
        return subprocess.run(
            [*NATIVE, *args], stdin=subprocess.DEVNULL, capture_output=True, timeout=20
        )

    try:
        run = subprocess.run(
            [
                *NATIVE,
                "run",
                "--rm",
                "--name",
                name,
                "--label",
                "soyspray.offline-wal=" + token,
                "--pull=never",
                "--read-only",
                "--network=none",
                "--user",
                "26:26",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--memory=256m",
                "--memory-swap=256m",
                "--cpus=0.5",
                "--pids-limit=48",
                "--log-driver=none",
                "--ulimit",
                "core=0:0",
                "--tmpfs",
                "/wal:rw,nosuid,nodev,noexec,size=20m,mode=0700,uid=26,gid=26",
                "-i",
                "--entrypoint",
                "/bin/bash",
                DIGEST,
                "-c",
                parser,
                "wal",
                WAL,
            ],
            input=raw,
            capture_output=True,
            timeout=90,
        )
        fields = run.stdout.split()
        p.require(
            run.returncode == 0
            and len(fields) == 2
            and fields[0].isdigit()
            and fields[1] == STOP.encode()
            and int(fields[0]) > 0,
            "Native WAL CRC/stop proof failed",
        )
        return int(fields[0])
    finally:
        # Verify the exact identity on an uncertain run, including a remaining short-lived parser.
        listed = cli(
            "ps", "-a", "--no-trunc", "--filter", "name=" + name, "--format", "{{.ID}} {{.Names}}"
        )
        p.require(listed.returncode == 0, "Cannot verify decoder cleanup")
        for row in listed.stdout.decode().splitlines():
            ident, actual = row.split()
            p.require(
                actual == name and re.fullmatch("[0-9a-f]{64}", ident), "Ambiguous parser identity"
            )
            found = cli(
                "inspect", "--format", '{{index .Config.Labels "soyspray.offline-wal"}}', ident
            )
            p.require(
                found.returncode == 0 and found.stdout.strip() == token.encode(), "Foreign parser"
            )
            p.require(cli("rm", "-f", ident).returncode == 0, "Parser cleanup failed")
        after = cli("ps", "-a", "--filter", "name=" + name, "--format", "{{.Names}}")
        p.require(after.returncode == 0 and not after.stdout.strip(), "Parser still exists")


def preflight(x):
    empty(x)
    p.require(
        not p.kube(
            "get",
            "clusters.postgresql.cnpg.io",
            "-A",
            "-l",
            "soyspray.vip/cnpg-home-source",
            "-o",
            "name",
        ),
        "An earlier CNPG pilot still exists",
    )
    sc = p.get("storageclass", "default", p.RAM)
    p.require(
        sc.get("provisioner") == "kubernetes.io/no-provisioner"
        and sc.get("reclaimPolicy") == "Retain"
        and sc.get("volumeBindingMode") == "WaitForFirstConsumer"
        and sc["metadata"]["labels"].get("soyspray.vip/cnpg-home-scratch") == "true",
        "Existing bounded scratch class required",
    )
    x.ram_capacity()
    p.require(
        not p.get("pv", "default", x.ram_manifest()["metadata"]["name"]), "RAM PV already present"
    )
    return archive(x)


def locks(stack):
    for path in (ROOT / "historical-drill.lock", Path("/run/lock/soyspray-cnpg-home-pilot.lock")):
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        stack.callback(os.close, fd)
        st = os.fstat(fd)
        p.require(
            stat.S_ISREG(st.st_mode)
            and st.st_uid == 0
            and not st.st_mode & 0o022
            and st.st_nlink == 1,
            "Unsafe drill lock",
        )
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def publish(path, value):
    # Link a fully durable receipt; an interrupted rerun never replaces existing evidence.
    import tempfile

    with tempfile.NamedTemporaryFile(dir=ROOT, mode="w") as f:
        json.dump(value, f, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
        os.link(f.name, path)
        fd = os.open(ROOT, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("inspect", "prove", "released", "commit"))
    parser.add_argument("token")
    args = parser.parse_args()
    p.require(
        os.geteuid() == 0 and socket.gethostname().split(".")[0] == "node-0", "Wrong operator host"
    )
    x = Offline(args.token)
    name = "authentik-offline-" + args.token
    if args.action == "released":
        x.ram_released()
        empty(x)
        return
    if args.action == "inspect":
        preflight(x)
        print(
            "Local base 20261203T040912, 36 archived WAL segments, timeline 28 and sealed SWITCH admitted"
        )
        return
    with ExitStack() as stack:
        locks(stack)
        if args.action == "commit":
            x.ram_released()
            empty(x)
            proof = registry(name + ".pending")
            p.require(
                proof.get("token") == args.token
                and proof.get("source") == x.uid
                and proof.get("base") == BASE
                and proof.get("target_lsn") == STOP
                and proof["postgres_stop"]["application_row_exists"] is True,
                "Wrong isolated receipt",
            )
            publish(ROOT / (name + ".json"), {**proof, "scratch_released": True})
            print("Isolated source-offline PITR passed; RAM workspace released")
            return
        p.require(
            not os.path.lexists(ROOT / (name + ".pending"))
            and not os.path.lexists(ROOT / (name + ".json")),
            "Offline attempt already recorded",
        )
        raw, stop, digest, terminal = preflight(x)
        count = native_decode(raw, args.token)
        # Fetch the same immutable local object anew after native CRC decoding, before any PG resource.
        again, again_stop, again_digest = terminal()
        p.require(
            stop == again_stop and digest == again_digest and raw == again, "Terminal WAL changed"
        )
        del raw, again
        try:
            x.ram_create()
            x.workspace(x.drill, x.restored, False)
            receipt = x.restore_proof({"backupId": BASE}, stop, TLI)
        finally:
            x.cleanup_owned()
        receipt.update(
            token=args.token,
            source_offline=True,
            native_decoded_records=count,
            wal=WAL,
            base_witness=WITNESS,
            archive_server=SERVER,
        )
        publish(ROOT / (name + ".pending"), receipt)
        print("Replayed exact registered base and terminal WAL on isolated node-1")


if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    main()
