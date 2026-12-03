"""Compare one quarantined Mosquitto restore to a fresh clone of its exact frozen point."""

import json
from pathlib import Path

from operation import (
    CSI_PUBLISHER,
    HANDLES,
    LH,
    MIB,
    matches,
    publisher,
    reader_spec,
    require,
    wait,
)

HERE = Path(__file__).resolve().parent
ARCHIVE_UID = "13f6903b-5b27-475f-ac19-e78f791980f8"
RESTORED = "pvc-6f4b0a04-f731-4ba4-94dd-b9b15b7cafae"
POINT_UID = "5a6489b0-a14f-4377-8916-bbfc845046f5"


def inspect_tree(op, role, handle, url):
    claim = op.ns + "-" + role
    pvc = op.api.get("PersistentVolumeClaim", claim, op.ns)
    require(
        pvc
        and matches(op.labels, pvc["metadata"].get("labels", {}))
        and op.volume(pvc, claim, url) == handle
        and handle not in HANDLES,
        "Wrong diagnostic mount",
    )
    name = claim + "-diagnose"
    spec = reader_spec(claim, 100 * MIB)
    worker = spec.pop("initContainers")[0]
    spec["containers"] = [worker]
    # Use the same strict digest, then instrument individual field categories for
    # these three known entries. Raw attribute values and payloads stay in this pod.
    program = (HERE / "payload.py").read_text().split('if __name__ == "__main__":')[0]
    worker["command"] = [
        "python",
        "-I",
        "-B",
        "-c",
        program + (HERE / "mqtt_fields.py").read_text(),
    ]
    holder = op.api.get("Pod", claim + "-hash", op.ns)
    if holder:
        require(matches(op.labels, holder["metadata"].get("labels", {})), "Foreign holder")
        spec["nodeName"] = holder["spec"]["nodeName"]
    pod = op.object("Pod", name, op.ns, spec=spec)

    def finished(obj):
        require(
            obj["metadata"]["uid"] == pod["metadata"]["uid"]
            and obj.get("status", {}).get("phase") != "Failed",
            "Diagnostic pod failed",
        )
        return obj.get("status", {}).get("phase") == "Succeeded"

    done = wait(op.api, "Pod", name, op.ns, finished, seconds=180)
    result = done["status"]["containerStatuses"][0]["state"]["terminated"]
    require(
        result["exitCode"] == 0 and len(result["message"]) < 4096,
        "Invalid field evidence",
    )
    fields = json.loads(result["message"])
    fields["csi-publisher"] = publisher(op.api, done["spec"]["nodeName"])
    op.api.remove("Pod", name, op.ns, op.labels, checked=done)
    return fields


def diagnose(op):
    op.isolate()
    rec, tree = op.ticket("source-point"), op.ticket("source-tree")
    require(
        op.claim == "mosquitto-data" and rec["point-uid"] == POINT_UID,
        "Unexpected Mosquitto case",
    )
    op.lineage(rec, True)
    arch = op.archive(rec, tree)
    require(arch["uid"] == ARCHIVE_UID, "Different archive")
    restored = inspect_tree(op, "restore", RESTORED, arch["url"])
    origin = "snap://" + rec["source"] + "/" + rec["point"]
    clone = op.storage_one("forensic", origin=origin)
    require(clone not in (tree["clone"], RESTORED), "Unexpected reused scratch")
    wait(
        op.api,
        "Volume",
        clone,
        LH,
        lambda v: matches(
            {
                "state": "completed",
                "sourceVolume": rec["source"],
                "snapshot": rec["point"],
            },
            v.get("status", {}).get("cloneStatus", {}),
        ),
        seconds=600,
    )
    op.lineage(rec, True)
    original = inspect_tree(op, "forensic", clone, "")
    op.release("forensic", clone, origin=origin)
    fields = {}
    for name in ("root", "recovery-directory", "broker-database"):
        fields[name] = {k: original[name][k] == restored[name][k] for k in original[name]}
    consistent = all(
        equal
        for role, values in fields.items()
        for key, equal in values.items()
        if (role, key) != ("root", "mtime_ns")
    )
    require(
        consistent
        and original["csi-sha256"] == restored["csi-sha256"]
        and original["csi-publisher"] == restored["csi-publisher"] == CSI_PUBLISHER
        and tree["entries"] == "3"
        and tree["files"] == "1"
        and original["broker-database"]["bytes"] == int(tree["bytes"]),
        "Pinned CSI replay does not match the restored application and metadata",
    )
    expected = {
        "source": rec["source"],
        "point-uid": rec["point-uid"],
        "backup-uid": ARCHIVE_UID,
        "original-strict": tree["sha256"],
        "csi-sha256": original["csi-sha256"],
        "csi-publisher": CSI_PUBLISHER,
        **{k: tree[k] for k in ("files", "entries", "bytes")},
    }
    op.ticket("source-csi-replay-v2", expected)
    return {
        "source_recaptured_matches_original_strict": original["strict"] == tree["sha256"],
        "restore_matches_original_strict": restored["strict"] == tree["sha256"],
        "restore_strict": restored["strict"],
        "field_equality": fields,
    }
