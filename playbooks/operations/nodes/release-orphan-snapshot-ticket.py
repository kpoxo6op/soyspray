#!/usr/bin/env python3
"""Release one verified orphan Longhorn snapshot ticket during node maintenance."""

import argparse
import json
import subprocess

p = argparse.ArgumentParser()
p.add_argument("--volume", required=True)
p.add_argument("--ticket", required=True)
p.add_argument("--target", required=True, choices=["node-0", "node-1", "node-2"])
p.add_argument("--apply", action="store_true")
a = p.parse_args()
assert a.ticket.startswith("snapshot-controller-")
snapshot = a.ticket.removeprefix("snapshot-controller-")
assert snapshot and "/" not in snapshot


def get(kind, namespace=None, name=None):
    cmd = ["kubectl", "get", kind]
    if name:
        cmd.append(name)
    if namespace:
        cmd += ["-n", namespace]
    cmd += ["-o", "json"]
    return json.loads(subprocess.check_output(cmd))


ns = "longhorn-system"
node = get("node", name=a.target)
assert node["spec"].get("unschedulable") is True, "target must be cordoned"
va = get("volumeattachments.longhorn.io", ns, a.volume)
tickets = va["spec"]["attachmentTickets"]
assert set(tickets) == {a.ticket}, "unexpected attachment tickets"
assert (
    tickets[a.ticket]["nodeID"] == a.target and tickets[a.ticket]["type"] == "snapshot-controller"
)
assert not any(
    s["metadata"]["name"] == snapshot for s in get("snapshots.longhorn.io", ns)["items"]
), "snapshot still exists"
assert not any(
    x["spec"]["source"].get("persistentVolumeName") == a.volume
    for x in get("volumeattachments.storage.k8s.io")["items"]
), "CSI attachment still exists"
vol = get("volumes.longhorn.io", ns, a.volume)
assert vol["status"]["state"] == "attached" and vol["status"]["currentNodeID"] == a.target
engines = [
    e
    for e in get("engines.longhorn.io", ns)["items"]
    if e["spec"]["volumeName"] == a.volume and e["status"]["currentState"] == "running"
]
assert len(engines) == 1 and engines[0]["spec"]["nodeID"] == a.target
replicas = {
    r["metadata"]["name"]: r["spec"]["nodeID"]
    for r in get("replicas.longhorn.io", ns)["items"]
    if r["spec"]["volumeName"] == a.volume and r["status"]["currentState"] == "running"
}
rw = {
    replicas[name]
    for name, mode in engines[0]["status"]["replicaModeMap"].items()
    if mode == "RW" and name in replicas
}
assert set(["node-0", "node-1", "node-2"]) - {a.target} <= rw, (
    "both survivors must have RW replicas"
)
print(
    "Verified sole orphan ticket, no CSI attachment, and RW replicas on both survivors", flush=True
)
if a.apply:
    path = "/spec/attachmentTickets/" + a.ticket.replace("~", "~0").replace("/", "~1")
    patch = [
        {
            "op": "test",
            "path": "/metadata/resourceVersion",
            "value": va["metadata"]["resourceVersion"],
        },
        {"op": "test", "path": path, "value": tickets[a.ticket]},
        {"op": "remove", "path": path},
    ]
    subprocess.run(
        [
            "kubectl",
            "-n",
            ns,
            "patch",
            "volumeattachments.longhorn.io",
            a.volume,
            "--type=json",
            "-p",
            json.dumps(patch),
        ],
        check=True,
    )
