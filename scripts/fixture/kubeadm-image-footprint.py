#!/usr/bin/env python3
"""Inspect kubeadm's pinned image manifests without pulling images or using credentials."""

import hashlib
import json
import subprocess
import sys
import urllib.request

accept = ", ".join(
    [
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.oci.image.manifest.v1+json",
        "application/vnd.docker.distribution.manifest.v2+json",
    ]
)


def fetch(url):
    with urllib.request.urlopen(
        urllib.request.Request(url, headers={"Accept": accept}), timeout=45
    ) as response:
        return response.read()


def checked(raw, digest):
    if "sha256:" + hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("manifest digest mismatch")
    return json.loads(raw)


images = subprocess.check_output(
    [sys.argv[1], "config", "images", "list", "--kubernetes-version", "v1.35.4"], text=True
).splitlines()
if len(images) != 7 or len(set(images)) != 7:
    raise ValueError("unexpected kubeadm image set")
expected = {
    "kube-apiserver:v1.35.4": "683fc83d3a14a364071ecace749ad42642655fa63d7b2233a996c7a6fc3a8242",
    "kube-controller-manager:v1.35.4": "71e603d3f0e6edf5cccb06ae09387e24ea43e21096d39aef60714a3b25a82b49",
    "kube-scheduler:v1.35.4": "7b652cb033c8f48b345351a969bf1ca9cdcb6ea65f4f8cfcee6d3b97691361a3",
    "kube-proxy:v1.35.4": "1fdd5616de6ae625723a988c036f9976e42b507bc5ad3ea140ffdd4ecf5ffeb7",
    "coredns/coredns:v1.13.1": "246e7333fde10251c693b68f13d21d6d64c7dbad866bbfa11bd49315e3f725a7",
    "pause:3.10.1": "e5b941ef8f71de54dc3a13398226c269ba217d06650a21bd3afcf9d890cf1f41",
    "etcd:3.6.6-0": "5279f56db4f32772bb41e47ca44c553f5c87a08fdf339d74c23a4cdc3c388d6a",
}
if {i.removeprefix("registry.k8s.io/") for i in images} != set(expected):
    raise ValueError("unexpected image names or versions")
unique_layers = {}
for image in images:
    if not image.startswith("registry.k8s.io/"):
        raise ValueError("unexpected registry")
    name, tag = image.removeprefix("registry.k8s.io/").rsplit(":", 1)
    base = "https://registry.k8s.io/v2/" + name + "/manifests/"
    index_raw = fetch(base + tag)
    index = json.loads(index_raw)
    candidates = [
        m
        for m in index.get("manifests", [])
        if m.get("platform", {}).get("os") == "linux"
        and m.get("platform", {}).get("architecture") == "amd64"
    ]
    if len(candidates) != 1:
        raise ValueError("missing or ambiguous linux/amd64 manifest for " + image)
    digest = candidates[0]["digest"]
    if digest != "sha256:" + expected[name + ":" + tag]:
        raise ValueError("pinned amd64 digest changed for " + image)
    manifest = checked(fetch(base + digest), digest)
    layers = manifest["layers"]
    for layer in layers:
        key, size = layer["digest"], layer["size"]
        if key in unique_layers and unique_layers[key] != size:
            raise ValueError("inconsistent layer size")
        unique_layers[key] = size
    print(
        image,
        digest,
        "config_digest=" + manifest["config"]["digest"],
        "compressed_layer_bytes=" + str(sum(x["size"] for x in layers)),
        flush=True,
    )
print("unique_compressed_layer_bytes=" + str(sum(unique_layers.values())))
print(
    "Layer sizes do not include unpacked filesystem, runtime metadata, Longhorn images, or per-guest copies."
)
