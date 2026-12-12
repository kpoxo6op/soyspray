#!/usr/bin/env python3
"""Check pinned offline fixture CNI inputs; performs no cluster writes."""

import hashlib
import pathlib
import sys
import tarfile

import yaml

PINS = (
    "f17c57f82ffef1d53dbf558ac30755241980563044622778a15df339e4346c57",
    "1a28a0506bfe5bcdc981caf1a49eeab7e72da8321f1119b7be85f22621013098",
)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    if len(sys.argv) != 3:
        raise SystemExit("usage: check-cni-artifacts.py FLANNEL_MANIFEST CNI_PLUGIN_TGZ")
    manifest, plugins = map(pathlib.Path, sys.argv[1:])
    if (digest(manifest), digest(plugins)) != PINS:
        raise SystemExit("CNI artifact checksum mismatch")
    docs = list(yaml.safe_load_all(manifest.read_text()))
    ds = [d for d in docs if d and d.get("kind") == "DaemonSet"]
    if len(ds) != 1:
        raise SystemExit("unexpected Flannel daemonset")
    spec = ds[0]["spec"]["template"]["spec"]
    images = {c["image"] for c in spec["containers"] + spec["initContainers"]}
    if images != {
        "ghcr.io/flannel-io/flannel:v0.27.4",
        "ghcr.io/flannel-io/flannel-cni-plugin:v1.8.0-flannel1",
    }:
        raise SystemExit("unexpected Flannel images")
    configs = [
        d
        for d in docs
        if d and d.get("kind") == "ConfigMap" and d["metadata"]["name"] == "kube-flannel-cfg"
    ]
    if len(configs) != 1 or '"Network": "10.244.0.0/16"' not in configs[0]["data"]["net-conf.json"]:
        raise SystemExit("unexpected pod network")
    with tarfile.open(plugins, "r:gz") as archive:
        names = {m.name.removeprefix("./") for m in archive.getmembers() if m.isfile()}
    if not {"bridge", "host-local", "loopback", "portmap"} <= names:
        raise SystemExit("required CNI binaries missing")
    print("fixture_cni_artifacts=verified")


if __name__ == "__main__":
    main()
