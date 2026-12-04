"""Node-0 sender. Emits only aggregate evidence and Kubernetes identities to operator stdout."""

import argparse
import hashlib
import json
import os
import re
import signal
import socket
import struct
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from uuid import UUID

from anchor import ANCHORS, OFFLINE_POINTS
from bridge import MAX_PACKED, MIB, PrivateTree, mapping, require, verify_block
from detached_reader import object_path
from receiver import open_root
from redis_point import CLAIM as REDIS_CLAIM

HERE = Path(__file__).resolve().parent
KUBE = ["kubectl", "--kubeconfig=/etc/kubernetes/admin.conf"]
PY = "python:3.13-alpine@sha256:399babc8b49529dabfd9c922f2b5eea81d611e4512e3ed250d75bd2e7683f4b0"
ENGINE = "longhornio/longhorn-engine@sha256:2a07655fbb4ebc8cd7a5949e97b7f35ffc23f7f9217ce34fb8da68f366021fcf"
LABEL = "soyspray.vip/detached-proof"
CLAIMS = {row[2].split("/")[1]: OFFLINE_POINTS[row[0]] for row in ANCHORS}


def kube(*args, data=None, timeout=45):
    proc = subprocess.run(
        [*KUBE, *args],
        input=data,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=timeout,
        check=False,
    )
    require(proc.returncode == 0, "Kubernetes operation failed")
    return proc.stdout


def create(obj):
    return json.loads(kube("create", "-f", "-", "-o", "json", data=json.dumps(obj).encode()))


def objects(run, point):
    require(re.fullmatch("[0-9a-f]{16}", run), "invalid proof attempt")
    ns = "lh-detached-" + run
    labels = {LABEL: run}
    namespace = {
        "apiVersion": "v1",
        "kind": "Namespace",
        "metadata": {
            "name": ns,
            "labels": {**labels, "pod-security.kubernetes.io/enforce": "restricted"},
        },
    }
    policy = {
        "apiVersion": "networking.k8s.io/v1",
        "kind": "NetworkPolicy",
        "metadata": {"name": "isolate", "namespace": ns, "labels": labels},
        "spec": {"podSelector": {}, "policyTypes": ["Ingress", "Egress"]},
    }
    containers = []
    for role, image in (("engine", ENGINE), ("reader", PY)):
        containers.append(
            {
                "name": role,
                "image": image,
                "imagePullPolicy": "Never",
                "command": ["/bin/sh", "-c", "exec sleep 1200"],
                "workingDir": "/proof",
                "resources": {
                    "requests": {"cpu": "25m", "memory": "1280Mi"},
                    "limits": {"cpu": "2", "memory": "1280Mi"},
                },
                "securityContext": {
                    "allowPrivilegeEscalation": False,
                    "readOnlyRootFilesystem": True,
                    "capabilities": {"drop": ["ALL"]},
                },
                "volumeMounts": [{"name": "scratch", "mountPath": "/proof"}],
            }
        )
    cap = 2 * MIB + point.mapped // (2 * MIB) * MAX_PACKED + point.mapped + 96 * MIB
    pod = {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {"name": "proof", "namespace": ns, "labels": labels},
        "spec": {
            "automountServiceAccountToken": False,
            "enableServiceLinks": False,
            "terminationGracePeriodSeconds": 1,
            "restartPolicy": "Never",
            "activeDeadlineSeconds": 1200,
            "securityContext": {
                "runAsNonRoot": True,
                "runAsUser": 1000,
                "runAsGroup": 1000,
                "fsGroup": 1000,
                "seccompProfile": {"type": "RuntimeDefault"},
            },
            "nodeSelector": {"kubernetes.io/hostname": "node-1"},
            "containers": containers,
            "volumes": [
                {"name": "scratch", "emptyDir": {"medium": "Memory", "sizeLimit": str(cap)}}
            ],
        },
    }
    return namespace, policy, pod


def validate_pod(actual, desired, run):
    spec = actual["spec"]
    require(
        actual["metadata"]["labels"].get(LABEL) == run
        and not actual["metadata"].get("deletionTimestamp")
        and spec.get("nodeName") == "node-1"
        and not spec.get("initContainers")
        and not spec.get("ephemeralContainers")
        and spec.get("automountServiceAccountToken") is False
        and not any(
            spec.get(x) for x in ("hostNetwork", "hostPID", "hostIPC", "shareProcessNamespace")
        )
        and len(spec["volumes"]) == 1
        and spec["volumes"][0]["name"] == "scratch"
        and set(spec["volumes"][0]) == {"name", "emptyDir"}
        and spec["volumes"][0]["emptyDir"]["medium"] == "Memory"
        and spec["securityContext"] == desired["spec"]["securityContext"]
        and len(spec["containers"]) == 2,
        "admitted proof pod changed",
    )
    # The API canonicalizes binary byte counts to Kubernetes quantities.
    from kubernetes.utils.quantity import parse_quantity

    require(
        parse_quantity(spec["volumes"][0]["emptyDir"]["sizeLimit"])
        == int(desired["spec"]["volumes"][0]["emptyDir"]["sizeLimit"]),
        "tmpfs cap changed",
    )
    for c, expected in zip(spec["containers"], desired["spec"]["containers"], strict=True):
        require(
            all(
                c[k] == expected[k]
                for k in (
                    "name",
                    "image",
                    "command",
                    "workingDir",
                    "imagePullPolicy",
                    "resources",
                    "securityContext",
                    "volumeMounts",
                )
            )
            and not c.get("envFrom")
            and not c.get("env"),
            "proof container changed",
        )


def source(tree, point):
    view = f"points/{point.volume}/{point.backup}/"
    prefix = view + "store/" + point.prefix
    vd = tree.read(prefix + "volume.cfg", MIB)
    bd = tree.read(prefix + f"backups/backup_{point.backup}.cfg", MIB)
    require(vd and bd, "committed point configuration is missing")
    keys = mapping(point, vd, bd)
    expected = {
        "volume": point.volume,
        "point": point.backup,
        "snapshot": point.snapshot,
        "captured": point.captured,
        "volume_cfg_sha256": hashlib.sha256(vd).hexdigest(),
        "backup_cfg_sha256": hashlib.sha256(bd).hexdigest(),
        "unique_blocks": len(keys),
        "config_bytes": len(vd) + len(bd),
    }
    receipt = json.loads(tree.read(view + "complete.json", 8192) or b"{}")
    require(
        all(receipt.get(k) == v for k, v in expected.items())
        and type(receipt.get("packed_unique_bytes")) is int
        and 0 < receipt["packed_unique_bytes"] <= len(keys) * MAX_PACKED,
        "completed point receipt differs",
    )

    def frames():
        yield vd
        yield bd
        packed = 0
        for key in keys:
            data = tree.read(prefix + object_path(key), MAX_PACKED)
            require(data, "missing committed block")
            verify_block(data, key)
            packed += len(data)
            yield data
        require(packed == receipt["packed_unique_bytes"], "committed packed bytes differ")

    return frames(), receipt


def reader_program():
    code = "import sys,types,json\n"
    for name in ("bridge", "detached_reader"):
        body = (HERE / (name + ".py")).read_text()
        code += f"m=types.ModuleType({name!r});sys.modules[{name!r}]=m;exec({body!r},m.__dict__)\n"
    code += "m.main(sys.argv[1], sys.modules['bridge'].Point(**json.loads(sys.argv[2])))"
    return code.encode()


def reader_args(action, point, program):
    # Keep exec's URL short. Bind the exact reviewed program to a SHA-256 in its command.
    require(0 < len(program) <= 65536, "unexpected operator size")
    bootstrap = (
        "import sys,hashlib;code=sys.stdin.buffer.read(" + str(len(program)) + ");"
        "assert hashlib.sha256(code).hexdigest()=="
        + repr(hashlib.sha256(program).hexdigest())
        + ";exec(code)"
    )
    return ["python3", "-I", "-B", "-c", bootstrap, action, json.dumps(asdict(point))]


def cleanup(ns, uid, run):
    from kubernetes import client, config

    config.load_kube_config("/etc/kubernetes/admin.conf", persist_config=False)
    api = client.CoreV1Api()
    item = api.read_namespace(ns)
    require(
        str(UUID(uid)) == uid
        and item.metadata.uid == uid
        and item.metadata.labels.get(LABEL) == run,
        "namespace identity differs",
    )
    api.delete_namespace(
        ns, body=client.V1DeleteOptions(preconditions=client.V1Preconditions(uid=uid))
    )
    kube("wait", "--for=delete", "--timeout=90s", "namespace/" + ns, timeout=100)


@contextmanager
def source_root(claim):
    if claim == "synthetic":
        from detached_fixture import build

        with build() as prepared:
            yield prepared
    elif claim == REDIS_CLAIM:
        from redis_profile import POINT
        from redis_profile import open_root as redis_root

        with redis_root() as root:
            yield root, POINT
    else:
        with open_root(create=False) as root:
            yield root, CLAIMS[claim]


def prepare(run, claim):
    with source_root(claim) as (root, point):
        namespace, policy, pod = objects(run, point)
        ns = namespace["metadata"]["name"]
        frames, receipt = source(PrivateTree(root), point)
        uid = create(namespace)["metadata"]["uid"]
        try:
            create(policy)
            puid = create(pod)["metadata"]["uid"]
            kube(
                "-n", ns, "wait", "--for=condition=Ready", "pod/proof", "--timeout=90s", timeout=100
            )
            observed = json.loads(kube("-n", ns, "get", "pod/proof", "-o", "json"))
            require(observed["metadata"]["uid"] == puid, "proof pod was replaced")
            validate_pod(observed, pod, run)
            program = reader_program()
            print("Validated memory pod; starting protected feed", file=sys.stderr, flush=True)

            def send(action, bodies):
                # Bounded request/response batches use the same Pod/UID; each has a deadline.
                batch = bytearray(program)
                for body in bodies:
                    batch.extend(struct.pack(">I", len(body)))
                    batch.extend(body)
                batch.extend(bytes(4))
                kube(
                    "-n",
                    ns,
                    "exec",
                    "-i",
                    "proof",
                    "-c",
                    "reader",
                    "--",
                    *reader_args(action, point, program),
                    data=batch,
                    timeout=35,
                )

            send("configs", [next(frames), next(frames)])
            print("Two configuration frames acknowledged", file=sys.stderr, flush=True)
            start = 0
            while start < receipt["unique_blocks"]:
                count = min(8, receipt["unique_blocks"] - start)
                send(f"blocks/{start}/{count}", (next(frames) for _ in range(count)))
                start += count
            require(next(frames, None) is None, "unexpected archive frames")
            print("Protected feed complete; starting native restore", file=sys.stderr, flush=True)
            url = f"vfs:///proof/store/?backup={point.backup}&volume={point.volume}"
            kube(
                "-n",
                ns,
                "exec",
                "proof",
                "-c",
                "engine",
                "--",
                "/usr/local/bin/longhorn",
                "backup",
                "restore-to-file",
                "--output-file=/proof/result.raw",
                "--output-format=raw",
                "--concurrent-limit=1",
                url,
                timeout=300,
            )
            print("Native restore complete; verifying sparse result", file=sys.stderr, flush=True)
            result = json.loads(
                kube(
                    "-n",
                    ns,
                    "exec",
                    "-i",
                    "proof",
                    "-c",
                    "reader",
                    "--",
                    *reader_args("verify", point, program),
                    data=program,
                    timeout=90,
                )
            )
            for field in ("unique_blocks", "backup_cfg_sha256", "volume_cfg_sha256"):
                require(
                    result[field] == receipt[field],
                    "node-1 verification differs from committed point",
                )
            require(
                result["verified_offsets"] * 2 * MIB == point.mapped,
                "independent extent count differs",
            )
            return {"namespace": ns, "namespace_uid": uid, "pod_uid": puid, "verified": result}
        except BaseException:
            cleanup(ns, uid, run)
            raise


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=("prepare", "cleanup"))
    p.add_argument("run")
    p.add_argument("claim", choices=[*CLAIMS, REDIS_CLAIM, "synthetic"])
    p.add_argument("--namespace-uid")
    a = p.parse_args()
    require(socket.gethostname().split(".")[0] == "node-0" and os.geteuid() == 0, "requires node-0")
    require(re.fullmatch("[a-f0-9]{16}", a.run), "invalid proof attempt")
    if a.action == "cleanup":
        cleanup("lh-detached-" + a.run, a.namespace_uid, a.run)
    else:

        def interrupted(*_):
            raise TimeoutError("transfer window ended")

        for sig in (signal.SIGALRM, signal.SIGHUP, signal.SIGTERM):
            signal.signal(sig, interrupted)
        signal.alarm(510)
        print(json.dumps(prepare(a.run, a.claim)))
        signal.alarm(0)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit("Detached sender stopped: " + type(exc).__name__)
