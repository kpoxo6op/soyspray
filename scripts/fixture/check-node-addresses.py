#!/usr/bin/env python3
"""Require the exact private fixture node names and unique InternalIPs."""

import json
import sys

expected = {"fixture-1": "10.231.11.1", "fixture-2": "10.231.11.2", "fixture-3": "10.231.12.3"}
try:
    nodes = json.load(sys.stdin)["items"]
    actual = {}
    for node in nodes:
        name = node["metadata"]["name"]
        addresses = [a["address"] for a in node["status"]["addresses"] if a["type"] == "InternalIP"]
        if name in actual or len(addresses) != 1:
            raise ValueError("ambiguous node identity or address")
        actual[name] = addresses[0]
    if actual != expected or len(nodes) != 3:
        raise ValueError("fixture node addresses differ")
except (KeyError, TypeError, ValueError) as exc:
    print(f"fixture node addresses rejected: {exc}", file=sys.stderr)
    sys.exit(1)
print("fixture_node_addresses=verified")
