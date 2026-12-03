"""Bind an existing approved inventory to per-member readers without creating a staging directory."""

import os
import stat
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def regular(path):
    path = Path(path)
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("Source must be an explicit absolute regular-file path")
    # Pin every directory component; a symlink replacement cannot expand the approved source scope.
    fd = os.open("/", os.O_DIRECTORY)
    try:
        for part in path.parts[1:-1]:
            child = os.open(part, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        opened = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        with os.fdopen(opened, "rb") as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode):
                raise ValueError("Source is not a regular file")
            yield stream
            after = os.stat(path.name, dir_fd=fd, follow_symlinks=False)

            def identity(s):
                return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns

            if identity(before) != identity(after):
                raise ValueError("Source changed while being read")
    finally:
        os.close(fd)


def build(local_inputs, node_input, active_model, models):
    """Provider hooks supply the existing approved path map, node reads and live-model evidence."""
    locations = local_inputs()
    result = {
        "local/" + name: (lambda path=path: regular(path)) for name, path in locations.items()
    }
    for model, (configmap, expected) in models.items():
        if active_model(configmap) != expected:
            raise ValueError("Active model differs from the accepted source contract")
        path = locations["recovery/voice-models/" + model]
        result["voice/" + model] = lambda path=path: regular(path)
    for n in range(3):
        for filename in ("fstab", "hostname", "hosts", "50-cloud-init.yaml"):
            node = f"node-{n}"
            result[f"nodes/{node}/{filename}"] = lambda node=node, filename=filename: node_input(
                node, filename
            )
    return result


@contextmanager
def node_config(node, name, *, known_hosts=None):
    """Stream one of the twelve existing node files, with the inventory IP and path fixed."""
    import subprocess

    nodes = {"node-0": "192.168.20.10", "node-1": "192.168.20.11", "node-2": "192.168.20.12"}
    paths = {
        "fstab": "/etc/fstab",
        "hostname": "/etc/hostname",
        "hosts": "/etc/hosts",
        "50-cloud-init.yaml": "/etc/netplan/50-cloud-init.yaml",
    }
    host, path = nodes[node], paths[name]
    args = [
        "timeout",
        "--kill-after=2s",
        "20s",
        "ssh",
        "-nT",
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "UpdateHostKeys=no",
        "-o",
        "ClearAllForwardings=yes",
        "-o",
        "ForwardAgent=no",
        "-o",
        "ConnectTimeout=5",
        "ubuntu@" + host,
        "sudo",
        "-n",
        "cat",
        "--",
        path,
    ]
    if known_hosts is not None:
        args[5:5] = [
            "-F",
            "/dev/null",
            "-o",
            "GlobalKnownHostsFile=/dev/null",
            "-o",
            "UserKnownHostsFile=" + str(known_hosts),
        ]
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        try:
            with proc.stdout as stream:
                yield stream
            if proc.wait(timeout=22):
                raise ValueError("A declared node configuration could not be read")
        finally:
            if proc.poll() is None:
                proc.kill()
