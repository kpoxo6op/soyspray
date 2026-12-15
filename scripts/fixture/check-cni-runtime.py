#!/usr/bin/env python3
"""Validate effective containerd CNI paths against the guarded installer."""

import sys

import tomllib

with open(sys.argv[1], "rb") as source:
    config = tomllib.load(source)
cni = config["plugins"]["io.containerd.cri.v1.runtime"]["cni"]
# containerd versions with bin_dirs use it in preference to the legacy bin_dir.
paths = cni.get("bin_dirs") or [cni["bin_dir"]]
if "/opt/cni/bin" not in paths or cni["conf_dir"] != "/etc/cni/net.d":
    raise SystemExit("effective CNI paths do not match fixture installer")
print("cni_effective_paths=verified")
