"""Controlled restart of the already verified Immich pilot only. Run on node-0 as root."""

import fcntl
import hashlib
import importlib.util
import json
import os
import re
import signal
import socket
import ssl
import stat
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from pathlib import Path

BASE = "soyspray-seagate-"
SOCKET = BASE + "proxy.socket"
PROXY = BASE + "proxy.service"
UNITS = [SOCKET, PROXY, BASE + "verify.service", BASE + "s3.service", BASE + "storage.service"]
CONTROL = Path("/run/soyspray-seagate-control")
RECEIPT = CONTROL / "restart-pending.json"
HOST = "192.168.20.10"
BUCKET = "soyspray-home-pilot"
OLD = "immich-paired-backup"
HOME = OLD + "-home"


def need(ok, message):
    if not ok:
        raise RuntimeError(message)


def run(*args, data=None, timeout=180):
    return subprocess.run(
        [str(x) for x in args], input=data, check=True, timeout=timeout, stdout=subprocess.PIPE
    ).stdout


def helper():
    spec = importlib.util.spec_from_file_location(
        "receiver", "/usr/local/sbin/soyspray-seagate-receiver.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@contextmanager
def locked(path):
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+b") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def kube(route):
    return json.loads(
        run(
            "kubectl",
            "--kubeconfig=/etc/kubernetes/admin.conf",
            "--request-timeout=8s",
            "get",
            "--raw=" + route,
            timeout=15,
        )
    )


def terminal(job):
    return any(
        c["type"] in ("Complete", "Failed") and c["status"] == "True"
        for c in job.get("status", {}).get("conditions", [])
    )


def cluster():
    batch = "/apis/batch/v1/namespaces/immich/"
    crons = {name: kube(batch + "cronjobs/" + name) for name in (OLD, HOME)}
    need(
        crons[HOME]["spec"].get("suspend") is True
        and not crons[HOME].get("status", {}).get("active"),
        "Home schedule must already be suspended and idle",
    )
    need(crons[OLD]["spec"].get("suspend", False) is False, "Existing AWS schedule is not enabled")
    expected = f"s3:https://{HOST}:9443/{BUCKET}/immich"
    encoded = json.dumps(crons[HOME]["spec"])
    need(
        expected in encoded and expected not in json.dumps(crons[OLD]["spec"]),
        "Unexpected repository binding",
    )
    for job in kube(batch + "jobs")["items"]:
        meta = job["metadata"]
        pilot = (
            meta["name"].startswith(("immich-home-", HOME + "-"))
            or meta.get("labels", {}).get("soyspray.vip/purpose") == "immich-home-pilot"
            or any(o["name"] == HOME for o in meta.get("ownerReferences", []))
            or expected in json.dumps(job["spec"])
        )
        need(not pilot or terminal(job), "A pilot Job is pending or running")
    for pod in kube("/api/v1/namespaces/immich/pods")["items"]:
        spec = json.dumps(pod["spec"])
        if (
            expected in spec
            or "immich-home-pilot" in spec
            or pod["metadata"]["name"].startswith(("immich-home-", HOME + "-"))
        ):
            need(
                pod.get("status", {}).get("phase") in ("Succeeded", "Failed"),
                "A pilot Pod is active",
            )
    # The restore input Secret is private. The restore workflow creates and cleans a dedicated
    # namespace. Defer during that workflow, including the interval before its first Job appears.
    restore_namespaces = kube(
        "/api/v1/namespaces?labelSelector=soyspray.vip%2Fpurpose%3Dimmich-restore-check"
    )
    need(
        not any(
            ns["metadata"]["name"].startswith("immich-recovery-")
            for ns in restore_namespaces["items"]
        ),
        "An isolated Immich restore namespace still exists",
    )
    return {
        n: [
            obj["metadata"]["uid"],
            obj["metadata"]["generation"],
            hashlib.sha256(json.dumps(obj["spec"], sort_keys=True).encode()).hexdigest(),
        ]
        for n, obj in crons.items()
    }


def device(r, mounted):
    r.select_media()
    base = Path(".").stat().st_dev
    info = r.OWNED.lstat()
    need(
        stat.S_ISDIR(info.st_mode) and info.st_uid == 0 and stat.S_IMODE(info.st_mode) == 0o700,
        "Unsafe receiver directory",
    )
    os.chdir(r.OWNED)
    need(
        r.derive(r.seed(), "owner").hex().encode() == Path(".owner").read_bytes(),
        "Wrong pilot owner",
    )
    r.check_image_file(r.IMAGE)
    luks = r.expected_uuid()
    need(
        (r.ETC / "image-ready").read_text() == luks
        and run("cryptsetup", "luksUUID", r.IMAGE).decode().strip() == luks,
        "Stored image and escrow identity differ",
    )
    if r.DM.exists():
        r.device_matches(r.IMAGE)
        need(r.inspect_staged_fs() == "reuse", "Unexpected inner filesystem")
    if mounted:
        need(
            r.DM.exists()
            and not r.DATA.is_symlink()
            and os.path.ismount(r.DATA)
            and r.DATA.stat().st_dev == r.DM.stat().st_rdev,
            "Inner pilot mount is not its verified mapper",
        )
    return [r.number(base), r.IMAGE.stat().st_ino, luks, r.expected_ext4_uuid()]


def signed_read(r, path):
    ca = r.ETC / "tls/ca.pem"
    auth = r.client_config(r.seed(), ca.read_text(), readonly=True)
    config = f'user = "{auth["access_key"]}:{auth["secret_key"]}"\n'.encode()
    raw = run(
        "curl",
        "--silent",
        "--show-error",
        "--max-time",
        "12",
        "--max-filesize",
        "4194304",
        "--noproxy",
        "*",
        "--cacert",
        ca,
        "--connect-to",
        f"{HOST}:443:{HOST}:9443",
        "--aws-sigv4",
        "aws:amz:us-east-1:s3",
        "--config",
        "-",
        "-H",
        "x-amz-content-sha256:" + hashlib.sha256(b"").hexdigest(),
        "-w",
        "\n%{http_code}",
        f"https://{HOST}/{BUCKET}" + path,
        data=config,
    )
    body, status = raw.rsplit(b"\n", 1)
    need(status == b"200", "Read-only pilot evidence request failed")
    return body


def idle_repository(r):
    root = ET.fromstring(signed_read(r, "?list-type=2&max-keys=1&prefix=immich%2Flocks%2F"))
    need(
        root.tag.rsplit("}", 1)[-1] == "ListBucketResult"
        and root.find("{*}Contents") is None
        and root.findtext("{*}IsTruncated") == "false",
        "Restic lock exists or listing is ambiguous",
    )


def endpoint(r, selected):
    ctx = ssl.create_default_context(cafile=r.ETC / "tls/ca.pem")
    with (
        socket.create_connection((HOST, 9443), timeout=8) as raw,
        ctx.wrap_socket(raw, server_hostname=HOST) as tls,
    ):
        leaf = hashlib.sha256(tls.getpeercert(binary_form=True)).hexdigest()
    snapshot = hashlib.sha256(signed_read(r, "/immich/snapshots/" + selected)).hexdigest()
    need(
        snapshot == selected,
        "Stored encrypted Restic snapshot does not match the requested full ID",
    )
    return [leaf, snapshot]


def idle_connections():
    need(
        not run("ss", "-Htn", "state", "established", "( sport = :9443 )").strip(),
        "The pilot has an active LAN connection",
    )


def evidence(r, selected):
    control = cluster()
    identity = device(r, mounted=True)
    service = endpoint(r, selected)
    idle_repository(r)
    idle_connections()
    return {"cron": control, "image": identity, "certificate_and_snapshot": service}


def stop_scope():
    props = "Id,BoundBy,RequiredBy,ConsistsOf,PropagatesStopTo"
    units, dependents = set(), set()
    for line in run("systemctl", "show", "--property=" + props, *UNITS).decode().splitlines():
        if line:
            field, value = line.split("=", 1)
            if field == "Id":
                units.add(value)
            else:
                dependents.update(value.split())
    need(
        units == set(UNITS) and dependents <= set(UNITS),
        "Stopping pilot would affect an unknown unit",
    )


def stop_inner(r, baseline):
    need(device(r, mounted=True) == baseline["image"], "Receiver identity changed before unmount")
    stop_scope()
    run("systemctl", "stop", *UNITS)
    for unit in UNITS:
        need(
            run("systemctl", "show", "-p", "ActiveState", "--value", unit).strip() == b"inactive",
            "A pilot unit has not stopped",
        )
    need(device(r, mounted=True) == baseline["image"], "Changed receiver before unmount")
    run("umount", "--", r.DATA)
    need(not os.path.ismount(r.DATA), "Pilot inner mount stayed online")
    need(device(r, mounted=False) == baseline["image"], "Changed receiver before close")
    need(
        run("dmsetup", "info", "-c", "--noheadings", "-o", "open", r.MAP).strip() == b"0",
        "Mapper still in use",
    )
    run("cryptsetup", "close", r.MAP)
    need(not r.DM.exists() and not os.path.ismount(r.DATA), "Pilot did not fully close")
    need(device(r, mounted=False) == baseline["image"], "Seagate changed while closed")


def reopen(r, baseline):
    need(
        device(r, mounted=False) == baseline["image"], "Refusing to start on an unexpected receiver"
    )
    run("systemctl", "start", SOCKET, timeout=300)
    need(device(r, mounted=True) == baseline["image"], "Reopened image differs")


def mark_closed(document):
    # Replace our own pending receipt only after proving the inner filesystem and mapper are gone.
    with tempfile.NamedTemporaryFile(dir=CONTROL, mode="w", delete=False) as tmp:
        json.dump({"phase": "closed", "before": document}, tmp, sort_keys=True)
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, RECEIPT)


def main(selected):
    need(re.fullmatch("[a-f0-9]{64}", selected), "Use the full immutable snapshot ID")
    r = helper()
    r.exact_dir(CONTROL)
    with locked(CONTROL / "restart-drill.lock"):
        # A rerun after an interrupted operation restores availability first. It must never
        # invent a baseline from a changed disk, certificate, repository or cluster configuration.
        if RECEIPT.exists():
            document = json.loads(RECEIPT.read_text())
            baseline = document["before"]
            need(
                baseline["certificate_and_snapshot"][1] == selected,
                "Previous drill has a different snapshot",
            )
            complete = document["phase"] == "closed" or (
                not r.DM.exists() and not os.path.ismount(r.DATA)
            )
            reopen(r, baseline)
            need(
                evidence(r, selected) == baseline,
                "Recovered baseline differs; retain the drill receipt",
            )
            RECEIPT.unlink()
            if complete:
                print(
                    "Verified previously completed close and recovered the identical snapshot and TLS endpoint"
                )
                return
        baseline = evidence(r, selected)
        # Share the storage helper lock only during shutdown. Startup and its independent
        # authorization gate acquire the same lock in separate services.
        started = False
        try:
            with locked(CONTROL / "lock"):
                need(cluster() == baseline["cron"], "CronJob configuration changed")
                idle_repository(r)
                idle_connections()
                r.atomic_new(
                    RECEIPT,
                    json.dumps({"phase": "stopping", "before": baseline}, sort_keys=True).encode(),
                )
                started = True
                stop_inner(r, baseline)
                mark_closed(baseline)
        finally:
            if started:
                reopen(r, baseline)
        need(
            evidence(r, selected) == baseline,
            "Post-restart TLS, snapshot, disk or schedules differ",
        )
        RECEIPT.unlink()
        print(
            "Verified encrypted image closed and reopened, pinned TLS, identical Restic snapshot and unchanged schedules"
        )


if __name__ == "__main__":
    os.umask(0o077)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    main(sys.argv[1])
