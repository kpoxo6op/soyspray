"""A shared Service selector could expose private pages even when the image passes HTTP tests."""

import subprocess
from pathlib import Path

import yaml


def test_tunnel_cannot_select_the_edition_with_private_pages():
    rendered = subprocess.check_output(
        ["kubectl", "kustomize", str(Path(__file__).parent / "manifests")], text=True
    )
    objects = list(yaml.safe_load_all(rendered))
    pods = {
        item["metadata"]["name"]: item["spec"]["template"]
        for item in objects
        if item["kind"] == "Deployment"
    }
    services = {
        item["metadata"]["name"]: item["spec"]["selector"]
        for item in objects
        if item["kind"] == "Service"
    }

    def targets(name):
        selector = services[name]
        assert selector
        return {
            key
            for key, pod in pods.items()
            if selector.items() <= pod["metadata"]["labels"].items()
        }

    private = {
        key
        for key, pod in pods.items()
        if any(
            volume.get("secret", {}).get("secretName", "").startswith("reading-pages-")
            for volume in pod["spec"].get("volumes", [])
        )
    }
    public = targets("reading-origin")
    assert public and private
    assert targets("reading") == private
    assert public.isdisjoint(private)
    for name in private:
        # The connector's Calico rule also permits direct pod traffic to web.
        assert pods[name]["metadata"]["labels"].get("reading-component") != "web"
