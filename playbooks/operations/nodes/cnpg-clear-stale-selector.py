#!/usr/bin/env python3
"""Clear one proven stale CNPG maintenance selector with atomic preconditions."""

import json
import subprocess
import sys


def kube(*args):
    return subprocess.check_output(["kubectl", "--request-timeout=15s", *args], text=True)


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
    source = app["spec"]["sources"][0]
    require(root["status"]["sync"]["revision"] == revision, "Root revision changed")
    require(root["status"]["sync"]["status"] == "Synced", "Root is not synced")
    require(app["status"]["sync"]["status"] == "Synced", "CNPG application is not synced")
    require(
        source["chart"] == "cloudnative-pg" and source["targetRevision"] == "0.26.0",
        "Chart changed",
    )
    require(
        "nodeSelector" not in source.get("helm", {}).get("valuesObject", {}),
        "Selector remains desired",
    )
    dep = get("cnpg-system", "deployment", "cnpg-operator-cloudnative-pg")
    require(dep["metadata"]["uid"] == uid, "Operator deployment identity changed")
    require(
        dep["spec"]["template"]["spec"].get("nodeSelector") == {"kubernetes.io/hostname": "node-2"},
        "Unexpected selector",
    )
    require(dep["status"].get("readyReplicas") == 1, "Operator not ready")
    barman = get("cnpg-system", "deployment", "barman-cloud")
    require(barman["status"].get("readyReplicas") == 1, "Barman not ready")
    rv = dep["metadata"]["resourceVersion"]
    if mode == "inspect":
        print("Exact stale operator selector and desired source verified")
        return
    patch = [
        {"op": "test", "path": "/metadata/uid", "value": uid},
        {"op": "test", "path": "/metadata/resourceVersion", "value": rv},
        {
            "op": "test",
            "path": "/spec/template/spec/nodeSelector",
            "value": {"kubernetes.io/hostname": "node-2"},
        },
        {"op": "remove", "path": "/spec/template/spec/nodeSelector"},
    ]
    kube(
        "-n",
        "cnpg-system",
        "patch",
        "deployment",
        "cnpg-operator-cloudnative-pg",
        "--type=json",
        "-p",
        json.dumps(patch),
    )
    print("Removed the exact stale maintenance selector")


if __name__ == "__main__":
    try:
        run()
    except (RuntimeError, subprocess.SubprocessError, OSError, KeyError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
