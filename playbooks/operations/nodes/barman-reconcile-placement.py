#!/usr/bin/env python3
"""Reconcile Barman pod placement from the exact synced Git render."""

import json
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
MANIFESTS = "apps/cnpg-operator/manifests"


def command(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True, timeout=30)


def kube(*args):
    return command("kubectl", "--request-timeout=15s", *args)


def get(ns, kind, name):
    return json.loads(kube("-n", ns, "get", kind, name, "-o", "json"))


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def run():
    mode, uid, revision = sys.argv[1:4]
    require(mode in ("inspect", "apply"), "Unsupported action")
    root = get("argocd", "application", "argocd")
    app = get("argocd", "application", "cnpg-operator")
    require(root["status"]["sync"]["revision"] == revision, "Root revision changed")
    require(root["status"]["sync"]["status"] == "Synced", "Root is not synced")
    require(app["status"]["sync"]["status"] == "Synced", "CNPG application is not synced")
    require(app["status"]["sync"]["revisions"][1] == revision, "CNPG source revision changed")
    require(
        not command("git", "diff", revision, "--", MANIFESTS).strip(),
        "Local manifests differ from revision",
    )
    rendered = list(yaml.safe_load_all(kube("kustomize", MANIFESTS)))
    matches = [
        x
        for x in rendered
        if x and x.get("kind") == "Deployment" and x["metadata"]["name"] == "barman-cloud"
    ]
    require(len(matches) == 1, "Expected exactly one desired Barman Deployment")
    spec = matches[0]["spec"]["template"]["spec"]
    require("nodeSelector" not in spec and "affinity" in spec, "Unexpected desired placement")
    dep = get("cnpg-system", "deployment", "barman-cloud")
    require(dep["metadata"]["uid"] == uid, "Barman deployment identity changed")
    old = dep["spec"]["template"]["spec"]
    require(
        old.get("nodeSelector") == {"kubernetes.io/hostname": "node-2"}, "Unexpected stale selector"
    )
    require(
        "affinity" not in old and dep["status"].get("readyReplicas") == 1, "Unexpected Barman state"
    )
    operator = get("cnpg-system", "deployment", "cnpg-operator-cloudnative-pg")
    require(operator["status"].get("readyReplicas") == 1, "Operator not ready")
    if mode == "inspect":
        print("Exact stale Barman fields and desired Git render verified")
        return
    patch = [
        {"op": "test", "path": "/metadata/uid", "value": uid},
        {
            "op": "test",
            "path": "/metadata/resourceVersion",
            "value": dep["metadata"]["resourceVersion"],
        },
        {"op": "test", "path": "/spec/template/spec/nodeSelector", "value": old["nodeSelector"]},
        {"op": "remove", "path": "/spec/template/spec/nodeSelector"},
        {"op": "add", "path": "/spec/template/spec/affinity", "value": spec["affinity"]},
    ]
    kube(
        "-n",
        "cnpg-system",
        "patch",
        "deployment",
        "barman-cloud",
        "--type=json",
        "-p",
        json.dumps(patch),
    )
    print("Reconciled exact Barman placement from desired render")


if __name__ == "__main__":
    try:
        run()
    except (RuntimeError, subprocess.SubprocessError, OSError, KeyError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
