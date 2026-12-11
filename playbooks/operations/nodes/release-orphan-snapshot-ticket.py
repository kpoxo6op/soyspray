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
engines = [
    e for e in get("engines.longhorn.io", ns)["items"] if e["spec"]["volumeName"] == a.volume
]
replicas = [
    r for r in get("replicas.longhorn.io", ns)["items"] if r["spec"]["volumeName"] == a.volume
]
survivors = {"node-0", "node-1", "node-2"} - {a.target}
if vol["status"]["state"] == "attached":
    assert vol["status"]["currentNodeID"] == a.target
    running = [e for e in engines if e["status"]["currentState"] == "running"]
    assert len(running) == 1 and running[0]["spec"]["nodeID"] == a.target
    names = {
        r["metadata"]["name"]: r["spec"]["nodeID"]
        for r in replicas
        if r["status"]["currentState"] == "running"
    }
    rw = {
        names[n]
        for n, mode in running[0]["status"]["replicaModeMap"].items()
        if mode == "RW" and n in names
    }
    assert survivors <= rw, "both survivors must have RW replicas"
elif vol["status"]["state"] == "attaching":
    assert not vol["status"]["currentNodeID"] and vol["spec"]["nodeID"] == a.target
    assert engines and all(e["status"]["currentState"] == "stopped" for e in engines), (
        "engine must be stopped"
    )
    assert all(e["spec"]["nodeID"] == a.target for e in engines), "unexpected engine node"
    good = {
        r["spec"]["nodeID"]
        for r in replicas
        if r["status"]["currentState"] == "running"
        and not r["spec"].get("failedAt")
        and r["spec"].get("healthyAt")
    }
    assert survivors <= good, "both survivor replicas must be running and previously healthy"
    subprocess.run(
        [
            "ssh",
            "-o",
            "BatchMode=yes",
            "-o",
            "ConnectTimeout=5",
            "ubuntu@" + a.target,
            "! systemctl is-active --quiet kubelet && ! systemctl is-active --quiet containerd",
        ],
        check=True,
    )
else:
    raise AssertionError("unexpected volume state")
print("Verified orphan ticket and survivor replica safeguards", flush=True)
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
