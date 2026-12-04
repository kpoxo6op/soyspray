"""Registered source receipts and acknowledgements. The payload contains identifiers and counts only."""

import hashlib
import json
import os
import re
import stat
import subprocess
from pathlib import Path

NS = "monitoring"
PURPOSE = "soyspray.vip/local-retention"


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True).encode()


def k(*args, input=None):
    x = subprocess.run(
        ["kubectl", "--kubeconfig=/etc/kubernetes/admin.conf", "-n", NS, *args],
        input=input,
        capture_output=True,
        timeout=15,
    )
    need(x.returncode == 0, "Metadata operation failed")
    return json.loads(x.stdout) if x.stdout.strip() else None


def record(lane, kind, new=None):
    need(
        lane in ("node", "obsidian") and kind in ("offer", "receipt"), "Unknown handoff"
    )
    name = "seagate-retention-" + lane + "-" + kind
    old = k("get", "configmap", name, "--ignore-not-found", "-o", "json")
    label = {PURPOSE: lane}
    if old:
        need(
            old["metadata"].get("labels", {}).get(PURPOSE) == lane,
            "Foreign handoff record",
        )
    if new is None:
        return json.loads(old["data"]["report"]) if old else {}
    data = encode(new)
    need(len(data) < 700 * 1024, "Metadata budget exceeded")
    m = {"name": name, "namespace": NS, "labels": label}
    if old:
        m.update({i: old["metadata"][i] for i in ("uid", "resourceVersion")})
    k(
        "replace" if old else "create",
        "-f",
        "-",
        "-o",
        "json",
        input=encode(
            {
                "apiVersion": "v1",
                "kind": "ConfigMap",
                "metadata": m,
                "data": {"report": data.decode()},
            }
        ),
    )


def private(p):
    st = p.lstat()
    need(
        st.st_uid == 0
        and stat.S_ISREG(st.st_mode)
        and st.st_nlink == 1
        and st.st_size <= 65536
        and not st.st_mode & 0o022,
        "Unsafe receipt input",
    )
    return p.read_bytes()


def remove(p, sha):
    if p.exists():
        need(digest(private(p)) == sha, "Expired source receipt changed")
        p.unlink()
        fd = os.open(p.parent, os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def atomic(p, obj):
    tmp = p.with_name("." + p.name + "." + str(os.getpid()))
    try:
        with tmp.open("xb") as f:
            f.write(encode(obj))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
        fd = os.open(p.parent, os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        tmp.unlink(missing_ok=True)


def path_for(lane, key):
    base = Path("/var/lib/soyspray-secondary-steady/records") / lane
    if re.fullmatch("daily-" + lane + r"-[0-9]{8}", key):
        return base / ("receipt-" + key[-8:] + ".json")
    need(
        lane == "obsidian" and re.fullmatch(r"half-[0-9]{12}", key),
        "Foreign retirement receipt",
    )
    return Path("/var/lib/soyspray-obsidian-points") / ("point-" + key[5:] + ".json")


def offer_id(offer):
    return digest(encode({k: v for k, v in offer.items() if k != "id"}))


def receipt_times(rows):
    import policy

    return [policy.Point(k, v["at"], v["checked"]) for k, v in rows.items()]
