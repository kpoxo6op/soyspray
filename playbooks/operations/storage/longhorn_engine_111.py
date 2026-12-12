#!/usr/bin/env python3
"""Upgrade exactly one attached healthy three-node V1 engine, or refuse."""

import argparse
import time

from kubernetes import client, config

NS = "longhorn-system"
OLD = "longhornio/longhorn-engine:v1.10.0"
NEW = "docker.io/longhornio/longhorn-engine:v1.11.3"


def require(condition, message):
    if not condition:
        raise RuntimeError("Refusing: " + message)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--kubeconfig", required=True)
    p.add_argument("--volume", required=True)
    p.add_argument("--uid", required=True)
    p.add_argument("--apply", action="store_true")
    a = p.parse_args()
    config.load_kube_config(config_file=a.kubeconfig)
    api = client.CustomObjectsApi()
    apps = client.AppsV1Api()

    def get(plural, name):
        return api.get_namespaced_custom_object("longhorn.io", "v1beta2", NS, plural, name)

    def items(plural):
        return api.list_namespaced_custom_object("longhorn.io", "v1beta2", NS, plural)["items"]

    ds = apps.read_namespaced_daemon_set("longhorn-manager", NS)
    require(
        ds.status.number_ready == 3 and ds.status.desired_number_scheduled == 3,
        "manager is not ready on three nodes",
    )
    require(
        [c.image for c in ds.spec.template.spec.containers if c.name == "longhorn-manager"]
        == ["docker.io/longhornio/longhorn-manager:v1.11.3"],
        "manager image differs",
    )
    require(get("settings", "default-engine-image")["value"] == NEW, "default image differs")
    require(
        get("settings", "concurrent-automatic-engine-upgrade-per-node-limit")["value"] == "0",
        "automatic upgrades enabled",
    )
    v = get("volumes", a.volume)
    require(v["metadata"]["uid"] == a.uid, "volume UID differs")
    s, state = v["spec"], v["status"]
    require(
        s.get("dataEngine") == "v1" and s.get("numberOfReplicas") == 3,
        "volume is not three-replica V1",
    )
    require(
        s.get("frontend") == "blockdev" and not s.get("disableFrontend"),
        "volume does not have an enabled block device frontend",
    )
    require(
        s.get("image") == OLD and state.get("currentImage") == OLD,
        "source image or transition state differs",
    )
    require(
        state.get("state") == "attached" and state.get("robustness") == "healthy",
        "volume not attached and healthy",
    )
    engines = [
        e
        for e in items("engines")
        if e["spec"].get("volumeName") == a.volume and e["status"].get("currentState") == "running"
    ]
    require(len(engines) == 1, "expected one running engine")
    modes = engines[0]["status"].get("replicaModeMap") or {}
    require(len(modes) == 3 and all(m == "RW" for m in modes.values()), "replicas not all RW")
    replicas = {r["metadata"]["name"]: r for r in items("replicas")}
    require(
        all(
            n in replicas and replicas[n]["status"].get("currentState") == "running" for n in modes
        ),
        "running replicas differ",
    )
    nodes = {replicas[n]["spec"].get("nodeID") for n in modes}
    require(
        len(nodes) == 3 and None not in nodes and "" not in nodes, "replicas not on three nodes"
    )
    print("Preflight passed for", a.volume, "UID", a.uid, flush=True)
    if not a.apply:
        return
    patch = [
        {"op": "test", "path": "/metadata/uid", "value": a.uid},
        {
            "op": "test",
            "path": "/metadata/resourceVersion",
            "value": v["metadata"]["resourceVersion"],
        },
        {"op": "test", "path": "/spec/image", "value": OLD},
        {"op": "replace", "path": "/spec/image", "value": NEW},
    ]
    api.patch_namespaced_custom_object(
        "longhorn.io",
        "v1beta2",
        NS,
        "volumes",
        a.volume,
        patch,
        _content_type="application/json-patch+json",
    )
    deadline = time.monotonic() + 900
    while time.monotonic() < deadline:
        v = get("volumes", a.volume)
        require(v["metadata"]["uid"] == a.uid, "volume identity changed")
        st = v["status"]
        engines = [
            e
            for e in items("engines")
            if e["spec"].get("volumeName") == a.volume
            and e["status"].get("currentState") == "running"
        ]
        if (
            st.get("currentImage") == NEW
            and st.get("state") == "attached"
            and st.get("robustness") == "healthy"
            and len(engines) == 1
        ):
            modes = engines[0]["status"].get("replicaModeMap") or {}
            replicas = {r["metadata"]["name"]: r for r in items("replicas")}
            nodes = {replicas[n]["spec"].get("nodeID") for n in modes if n in replicas}
            if (
                engines[0]["status"].get("currentImage") == NEW
                and len(modes) == 3
                and all(m == "RW" for m in modes.values())
                and all(
                    n in replicas and replicas[n]["status"].get("currentState") == "running"
                    for n in modes
                )
                and len(nodes) == 3
                and None not in nodes
                and "" not in nodes
            ):
                print("Engine upgrade complete; volume remains attached with three RW replicas.")
                return
        time.sleep(5)
    raise RuntimeError("Timed out after patch; stop and inspect native state, do not retry blindly")


if __name__ == "__main__":
    main()
