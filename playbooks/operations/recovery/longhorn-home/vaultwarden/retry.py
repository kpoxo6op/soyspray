"""Read-only admission for one additional backup of a verified full-copy clone."""

import json
import os
import re
import subprocess
import sys
import time
from urllib.parse import urlencode

from boys_operation import age
from pilot import LH, URL, matches, require

ENGINE = "/var/lib/longhorn/engine-binaries/longhornio-longhorn-engine-v1.10.0/longhorn"


def stable_identity(api, clone):
    vol = api.get("Volume", clone, LH)
    require(
        vol
        and vol["spec"]["numberOfReplicas"] == 1
        and vol["status"].get("robustness") != "faulted",
        "Expected a non-faulted owned clone with one replica",
    )
    if vol["status"].get("robustness") != "healthy" or vol["status"].get("state") != "attached":
        return None
    result = []
    for plural in ("engines", "replicas"):
        objs = api.request(
            "GET",
            "/apis/longhorn.io/v1beta2/namespaces/longhorn-system/"
            + plural
            + "?"
            + urlencode({"labelSelector": "longhornvolume=" + clone}),
        )["items"]
        if len(objs) != 1:
            return None
        obj = objs[0]
        if (
            obj["spec"].get("volumeName") != clone
            or not obj["spec"].get("active")
            or obj["metadata"].get("deletionTimestamp")
            or obj["status"].get("currentState") != "running"
            or not any(
                r["kind"] == "Volume" and r["uid"] == vol["metadata"]["uid"]
                for r in obj["metadata"].get("ownerReferences", [])
            )
        ):
            return None
        result.append(obj)
    engine, replica = result
    r = replica["metadata"]["name"]
    rs = replica["status"]
    es = engine["status"]
    addr = f"{rs.get('storageIP') or rs.get('ip')}:{rs.get('port')}"
    if (
        es.get("replicaModeMap") != {r: "RW"}
        or es.get("currentReplicaAddressMap") != {r: addr}
        or es.get("backupStatus")
        or es.get("rebuildStatus")
        or replica["spec"].get("failedAt")
        or not replica["spec"].get("healthyAt")
        or age(replica["spec"]["healthyAt"]) < 60
    ):
        return None
    return (vol["metadata"]["uid"], engine["metadata"]["uid"], replica["metadata"]["uid"], addr)


def settle(api, clone):
    deadline = time.monotonic() + 180
    prior = None
    while time.monotonic() < deadline:
        try:
            current = stable_identity(api, clone)
        except KeyError:
            current = None
        if current is not None and current == prior:
            return current
        prior = current
        time.sleep(5)
    require(False, "No stable healthy clone engine and replica")


def failed_attempt(backup, labels, name, clone, current):
    state = backup["status"]
    address = re.search(
        r"status on unknown replica tcp://([0-9.]+:[0-9]+)\s*$", state.get("error", "")
    )
    require(
        matches(
            {**labels, "backup-target": "seagate-home", "backup-volume": clone},
            backup["metadata"].get("labels", {}),
        )
        and backup["spec"]["snapshotName"] == name
        and not backup["metadata"].get("deletionTimestamp")
        and state.get("state") == "Error"
        and state.get("progress") == 0
        and not state.get("url")
        and not state.get("backupCreatedAt")
        and address
        and address.group(1) != current[3]
        and age(backup["metadata"]["creationTimestamp"]) >= 120,
        "Old attempt is not the terminal unknown-replica failure",
    )


def catalog_empty_entry(volume, clone, name):
    require(set(volume) == {clone}, "Receiver volume inventory ambiguous")
    v = volume[clone]
    entries = v.get("Backups") or {}
    require(
        (
            (v.get("Name") == clone and str(v.get("Size")) == str(1024**3))
            or (v.get("Name") == "" and str(v.get("Size")) == "0")
        )
        and not v.get("Messages")
        and not v.get("LastBackupName")
        and not v.get("LastBackupAt")
        and set(entries) == {name},
        "Receiver contains other or completed archives",
    )
    b = entries[name]
    require(
        all(
            not b.get(k)
            for k in (
                "URL",
                "Name",
                "Created",
                "SnapshotCreated",
                "SnapshotName",
                "Messages",
                "Labels",
            )
        )
        and all(
            str(b.get(k)) == "0" for k in ("Size", "NewlyUploadedDataSize", "ReUploadedDataSize")
        ),
        "First archive has evidence of completed or ambiguous data",
    )


def verify_partial(clone, name):
    # Use the exact shipped backupstore client and dedicated read-only identity.
    # Never expose CLI output (it can contain endpoints or labels).
    sys.path.insert(0, "/opt/soyspray-native-home")
    import native

    shared = native.load_common()
    native.configure(shared, "longhorn")
    identity = native.identity(shared, shared.seed(), "reader")
    env = dict(
        PATH=os.defpath,
        AWS_REGION="us-east-1",
        AWS_ENDPOINTS="https://192.168.20.10:9444",
        AWS_CERT=identity["ca.crt"],
        VIRTUAL_HOSTED_STYLE="false",
        AWS_EC2_METADATA_DISABLED="true",
        NO_PROXY="192.168.20.10",
        AWS_ACCESS_KEY_ID=identity["AWS_ACCESS_KEY_ID"],
        AWS_SECRET_ACCESS_KEY=identity["AWS_SECRET_ACCESS_KEY"],
    )

    def read(*args):
        return subprocess.run([ENGINE, "backup", *args], env=env, capture_output=True, timeout=30)

    listing = read("ls", "--volume", clone, URL)
    require(listing.returncode == 0, "Reader cannot verify the local backupstore inventory")
    catalog_empty_entry(json.loads(listing.stdout), clone, name)
    result = read("inspect", URL + "?" + urlencode({"backup": name, "volume": clone}))
    require(
        result.returncode != 0 and b"in progress" in (result.stdout + result.stderr).lower(),
        "First archive did not report an incomplete native backup",
    )
