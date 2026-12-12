#!/usr/bin/env python3
"""Verify pinned Flannel amd64 OCI manifests and report compressed layer sizes."""

import hashlib
import json
import urllib.request

IMAGES = {
    ("flannel-io/flannel", "v0.27.4"): (
        "2ff3c5cb44d0e27b09f27816372084c98fa12486518ca95cb4a970f4a1a464c4",
        "548d0084bf3d3797c7e15f74731b15b0b7b65455a586d8a5f88b1096001a1627",
        "e83704a1773124a27dda6471ae26962cd6fac4fa8df3dac15034f8729a9ed3ab",
    ),
    ("flannel-io/flannel-cni-plugin", "v1.8.0-flannel1"): (
        "25bd091c1867d0237432a4bcb5da720f39198b7d80edcae3bdf08262d242985c",
        "ca893e9cd54e800818ba3b181dfc380d776a831a8e51e0866dd56f50b4e61653",
        "bb28ded63816ef094b17e6d91e875e41e239c6b1eedfbdbbf07048b799af63e0",
    ),
}
ACCEPT = ", ".join(
    (
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.oci.image.manifest.v1+json",
        "application/vnd.docker.distribution.manifest.v2+json",
    )
)


def checked(raw, expected):
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("OCI manifest digest mismatch")
    return json.loads(raw)


def main():
    for (name, tag), (index_hash, manifest_hash, config_hash) in IMAGES.items():
        with urllib.request.urlopen(
            "https://ghcr.io/token?scope=repository:" + name + ":pull", timeout=30
        ) as response:
            token = json.load(response)["token"]

        def fetch(ref, name=name, token=token):
            request = urllib.request.Request(
                "https://ghcr.io/v2/" + name + "/manifests/" + ref,
                headers={"Accept": ACCEPT, "Authorization": "Bearer " + token},
            )
            with urllib.request.urlopen(request, timeout=45) as response:
                return response.read()

        index = checked(fetch(tag), index_hash)
        candidates = [
            item
            for item in index["manifests"]
            if item.get("platform", {}).get("os") == "linux"
            and item.get("platform", {}).get("architecture") == "amd64"
        ]
        if len(candidates) != 1 or candidates[0]["digest"] != "sha256:" + manifest_hash:
            raise ValueError("missing, ambiguous or changed amd64 manifest")
        manifest = checked(fetch("sha256:" + manifest_hash), manifest_hash)
        if manifest["config"]["digest"] != "sha256:" + config_hash:
            raise ValueError("image config digest mismatch")
        print(
            name + ":" + tag,
            "manifest=sha256:" + manifest_hash,
            "config=sha256:" + config_hash,
            "compressed_layer_bytes=" + str(sum(x["size"] for x in manifest["layers"])),
        )
    print("Sizes exclude unpacked images, runtime metadata and per-guest copies.")


if __name__ == "__main__":
    main()
