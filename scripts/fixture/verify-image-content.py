#!/usr/bin/env python3
"""Verify an exact containerd image reference through its content descriptors."""

import hashlib
import json
import subprocess
import sys

image, expected = sys.argv[1:]


def ctr(*args):
    return subprocess.check_output(["sudo", "ctr", "-n", "k8s.io", *args])


def blob(digest):
    algorithm, value = digest.split(":", 1)
    if algorithm != "sha256" or len(value) != 64:
        raise ValueError("unsupported digest")
    data = ctr("content", "get", digest)
    if hashlib.sha256(data).hexdigest() != value:
        raise ValueError("content digest mismatch: " + digest)
    return data


rows = [line.split() for line in ctr("images", "list").decode().splitlines()[1:]]
matches = [row for row in rows if row and row[0] == image]
if len(matches) != 1 or len(matches[0]) < 3:
    raise ValueError("image reference missing or ambiguous: " + image)
digest = matches[0][2]
obj = json.loads(blob(digest))
if "manifests" in obj:
    candidates = [
        d
        for d in obj["manifests"]
        if d.get("platform", {}).get("os") == "linux"
        and d.get("platform", {}).get("architecture") == "amd64"
        and not d.get("platform", {}).get("variant")
    ]
    if len(candidates) != 1:
        raise ValueError("platform manifest missing or ambiguous")
    obj = json.loads(blob(candidates[0]["digest"]))
actual = obj["config"]["digest"]
blob(actual)
print("image=" + image + " expected_config=" + expected + " actual_config=" + actual)
if actual != expected:
    raise ValueError("config digest mismatch")
print("guest_config_digest_match=verified")
