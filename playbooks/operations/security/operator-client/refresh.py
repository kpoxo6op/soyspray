"""Refresh the existing Soyspray operator login on the control terminal."""

import base64
import datetime
import json
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml
from cryptography import x509

VIP = "https://192.168.20.13:6443"
HOSTS = ("192.168.20.12", "192.168.20.11", "192.168.20.10")
ADMIN = "kubernetes-admin"
CONTEXT = "kubernetes-admin@cluster.local"
CERT = "client-certificate-data"
KEY = "client-key-data"
CA = "certificate-authority-data"


def command(args):
    return subprocess.check_output(args, stderr=subprocess.DEVNULL, timeout=25)


def cluster_and_user(config):
    if config["current-context"] != CONTEXT:
        raise ValueError("unexpected context")
    contexts = [entry["context"] for entry in config["contexts"] if entry["name"] == CONTEXT]
    if (
        len(contexts) != 1
        or contexts[0]["user"] != ADMIN
        or contexts[0]["cluster"] != "cluster.local"
    ):
        raise ValueError("unexpected context bindings")
    (cluster,) = (e["cluster"] for e in config["clusters"] if e["name"] == "cluster.local")
    (user,) = (e["user"] for e in config["users"] if e["name"] == ADMIN)
    if set(user) != {CERT, KEY} or CA not in cluster or cluster.get("insecure-skip-tls-verify"):
        raise ValueError("unexpected TLS settings")
    return cluster, user


def certificate(user):
    return x509.load_pem_x509_certificate(base64.b64decode(user[CERT], validate=True))


def refresh(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("expected a private, owned kubeconfig")
    original = path.read_bytes()
    config = yaml.safe_load(original)
    cluster, user = cluster_and_user(config)
    if cluster["server"] not in {VIP, *(f"https://{host}:6443" for host in HOSTS)}:
        raise ValueError("unexpected operator API endpoint")
    current = certificate(user)
    horizon = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=180)
    if current.not_valid_after_utc > horizon and cluster["server"] == VIP:
        print("Operator client expires", current.not_valid_after_utc.date())
        return

    verified_source = False
    for host in HOSTS:
        ssh = [
            "ssh",
            "-o",
            "BatchMode=yes",
            "-o",
            "StrictHostKeyChecking=yes",
            "-o",
            "ConnectTimeout=5",
            f"ubuntu@{host}",
        ]
        try:
            raw = command(
                [
                    *ssh,
                    "sudo",
                    "-n",
                    "/usr/local/bin/kubectl",
                    "config",
                    "view",
                    "--raw",
                    "--minify",
                    "--kubeconfig=/etc/kubernetes/admin.conf",
                    "-o",
                    "json",
                ]
            )
        except (subprocess.SubprocessError, OSError):
            continue
        source_cluster, source_user = cluster_and_user(json.loads(raw))
        candidate = certificate(source_user)
        if (
            source_cluster[CA] != cluster[CA]
            or candidate.subject != current.subject
            or candidate.issuer != current.issuer
        ):
            raise ValueError("control-plane certificate identity or cluster CA changed")
        verified_source = True
        if candidate.not_valid_after_utc <= max(horizon, current.not_valid_after_utc):
            continue
        user.update(source_user)
        cluster["server"] = VIP
        with tempfile.TemporaryDirectory(dir=path.parent) as directory:
            pending = Path(directory) / "config"
            with open(pending, "x", opener=private_open) as stream:
                yaml.safe_dump(config, stream, sort_keys=False)
                stream.flush()
                os.fsync(stream.fileno())
            args = ["kubectl", f"--kubeconfig={pending}", "--request-timeout=10s"]
            identity = json.loads(command([*args, "auth", "whoami", "-o", "json"]))["status"][
                "userInfo"
            ]
            if (
                identity["username"] != ADMIN
                or set(identity["groups"]) != {"system:authenticated", "kubeadm:cluster-admins"}
                or command([*args, "get", "--raw=/readyz"]).strip() != b"ok"
            ):
                raise ValueError("replacement login failed the authenticated API checks")
            lock = Path(str(path) + ".lock")
            with lock.open("x"):
                try:
                    if path.read_bytes() != original:
                        raise ValueError("operator config changed during renewal")
                    os.replace(pending, path)
                finally:
                    lock.unlink()
        print(
            "Verified operator client at the API VIP, expires", candidate.not_valid_after_utc.date()
        )
        return
    # Kubespray may renew the source later in its own renewal window.
    if (
        verified_source
        and cluster["server"] == VIP
        and current.not_valid_after_utc
        > (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=30))
    ):
        print(
            "Awaiting control-plane renewal, operator client expires",
            current.not_valid_after_utc.date(),
        )
        return
    raise RuntimeError("no reachable control plane supplied a fresh certificate")


def private_open(path, flags):
    return os.open(path, flags, 0o600)


if __name__ == "__main__":
    try:
        refresh(Path.home() / ".kube/config")
    except (
        OSError,
        ValueError,
        KeyError,
        RuntimeError,
        subprocess.SubprocessError,
        yaml.YAMLError,
    ) as error:
        # Some parser exceptions contain input. Keep all config material out of the journal.
        sys.exit(
            f"Operator client renewal failed ({type(error).__name__}). Check the control plane and local kubeconfig."
        )
