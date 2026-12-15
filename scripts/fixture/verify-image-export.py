#!/usr/bin/env python3
"""Verify the unique tagged OCI export and its content-addressed config."""

import hashlib
import json
import sys
import tarfile

archive, image, expected = sys.argv[1:]
with tarfile.open(archive) as t:
    index = json.load(t.extractfile("index.json"))
    descriptors = index["manifests"]
    print("export_descriptors=" + json.dumps(descriptors, sort_keys=True))
    matches = [
        d
        for d in descriptors
        if d.get("annotations", {}).get("io.containerd.image.name") == image
        or d.get("annotations", {}).get("org.opencontainers.image.ref.name") == image
    ]
    if len(matches) != 1:
        raise ValueError("tagged descriptor missing or ambiguous: " + image)

    def blob(digest):
        algorithm, value = digest.split(":", 1)
        if algorithm != "sha256" or len(value) != 64:
            raise ValueError("invalid digest")
        data = t.extractfile("blobs/sha256/" + value).read()
        if hashlib.sha256(data).hexdigest() != value:
            raise ValueError("blob digest mismatch: " + digest)
        return data

    manifest = json.loads(blob(matches[0]["digest"]))
    actual = manifest["config"]["digest"]
    blob(actual)
    print("image=" + image + " expected_config=" + expected + " actual_config=" + actual)
    if actual != expected:
        raise ValueError("config digest mismatch")
    print("guest_config_digest_match=verified")
