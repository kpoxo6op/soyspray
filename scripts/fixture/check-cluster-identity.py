#!/usr/bin/env python3
"""Reject a rehearsal unless live fixture identity differs from trusted production."""

import argparse
import json
import hashlib
import re
import subprocess
import sys
import uuid
from pathlib import Path


def parse_uid(value):
    if not isinstance(value, str):
        raise ValueError("UID missing")
    parsed = uuid.UUID(value)
    if str(parsed) != value.lower() or parsed.int == 0:
        raise ValueError("invalid UID")
    return str(parsed)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--production-uid-file",
        required=True,
        help="private, independently captured production kube-system UID",
    )
    parser.add_argument("--kubeconfig", required=True)
    args = parser.parse_args()
    try:
        reference = Path(args.production_uid_file).read_text().strip()
        if reference.startswith("sha256:"):
            digest = reference.removeprefix("sha256:")
            if not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError("invalid production digest")
        else:
            production = parse_uid(reference)
            digest = hashlib.sha256(production.encode("ascii")).hexdigest()
        raw = subprocess.run(
            [
                "kubectl",
                "--kubeconfig",
                args.kubeconfig,
                "get",
                "namespace",
                "kube-system",
                "-o",
                "json",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=20,
        )
        obj = json.loads(raw.stdout)
        if obj.get("kind") != "Namespace" or obj.get("metadata", {}).get("name") != "kube-system":
            raise ValueError("unexpected namespace")
        fixture = parse_uid(obj["metadata"]["uid"])
        if hashlib.sha256(fixture.encode("ascii")).hexdigest() == digest:
            raise ValueError("fixture matches production")
    except (OSError, ValueError, KeyError, json.JSONDecodeError, subprocess.SubprocessError) as exc:
        print(f"fixture identity rejected: {type(exc).__name__}", file=sys.stderr)
        return 1
    print(f"fixture_kube_system_uid={fixture}")
    print("fixture_identity_distinct=verified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
