"""Disposable stock Vaultwarden on node-1 with RAM-only data and no network peers."""

import subprocess
import time

NS = "lh-home-vw-logical"
LABEL = {"soyspray.vip/home-restore": "vw-logical"}
IMAGE = "ghcr.io/dani-garcia/vaultwarden@sha256:93a29083d81bab3b29a34252662cd50d8191eeb248e2d9f9573ba455b4367934"
KUBE = ["/usr/local/bin/kubectl", "--kubeconfig=/etc/kubernetes/admin.conf"]


class Refused(ValueError):
    pass


def must(ok, why):
    if not ok:
        raise Refused(why)


def command(pod, argv, data=None, timeout=15):
    return subprocess.run(
        [*KUBE, "-n", NS, "exec", *(["-i"] if data else []), pod, "-c", "app", "--", *argv],
        input=data,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=timeout,
    ).returncode


def spec():
    env = {
        "ROCKET_ADDRESS": "127.0.0.1",
        "ROCKET_PORT": "8080",
        "DOMAIN": "http://localhost:8080",
        "SIGNUPS_ALLOWED": "false",
        "INVITATIONS_ALLOWED": "false",
        "PUSH_ENABLED": "false",
        "CONFIG_FILE": "/tmp/isolated-vaultwarden.json",
    }
    return {
        "nodeSelector": {"kubernetes.io/hostname": "node-1"},
        "restartPolicy": "Never",
        "activeDeadlineSeconds": 180,
        "terminationGracePeriodSeconds": 2,
        "automountServiceAccountToken": False,
        "enableServiceLinks": False,
        "securityContext": {
            "runAsNonRoot": True,
            "runAsUser": 1000,
            "runAsGroup": 1000,
            "fsGroup": 1000,
            "seccompProfile": {"type": "RuntimeDefault"},
        },
        "volumes": [
            {"name": x, "emptyDir": {"medium": "Memory", "sizeLimit": size}}
            for x, size in (("data", "32Mi"), ("tmp", "16Mi"))
        ],
        "containers": [
            {
                "name": "app",
                "image": IMAGE,
                "imagePullPolicy": "Never",
                "command": [
                    "/bin/sh",
                    "-ec",
                    "until test -f /data/.soyspray-vw-ready; do sleep 1; done; exec /vaultwarden >/dev/null 2>&1",
                ],
                "env": [{"name": k, "value": v} for k, v in env.items()],
                "securityContext": {
                    "readOnlyRootFilesystem": True,
                    "allowPrivilegeEscalation": False,
                    "capabilities": {"drop": ["ALL"]},
                },
                "resources": {
                    "requests": {"cpu": "10m", "memory": "48Mi"},
                    "limits": {"cpu": "500m", "memory": "256Mi"},
                },
                "volumeMounts": [{"name": x, "mountPath": "/" + x} for x in ("data", "tmp")],
            }
        ],
    }


def run(api, wait, data, slot):
    pod = "audit-" + slot
    api.ensure("Namespace", NS, "", LABEL)
    api.ensure(
        "NetworkPolicy",
        "deny-all",
        NS,
        LABEL,
        spec={"podSelector": {}, "policyTypes": ["Ingress", "Egress"]},
    )
    policies = api.request(
        "GET", "/apis/networking.k8s.io/v1/namespaces/" + NS + "/networkpolicies"
    )["items"]
    must(
        len(policies) == 1
        and not policies[0]["spec"].get("ingress")
        and not policies[0]["spec"].get("egress"),
        "Isolation policy changed",
    )
    existing = api.get("Pod", pod, NS)
    if existing:
        must(
            existing["metadata"].get("labels") == LABEL
            and existing["status"].get("phase") in ("Failed", "Succeeded"),
            "Previous audit still running or foreign",
        )
        api.remove("Pod", pod, NS, LABEL, checked=existing)
        for _ in range(12):
            if not api.get("Pod", pod, NS):
                break
            time.sleep(1)
    owned = api.ensure("Pod", pod, NS, LABEL, spec=spec())
    try:
        live = wait(api, "Pod", pod, NS, lambda p: p["status"].get("phase") == "Running", 60)
        must(
            live["metadata"]["uid"] == owned["metadata"]["uid"]
            and live["spec"]["nodeName"] == "node-1"
            and not live["spec"].get("initContainers")
            and not live["spec"].get("ephemeralContainers")
            and not live["spec"].get("automountServiceAccountToken")
            and all(
                set(v) == {"name", "emptyDir"} and v["emptyDir"].get("medium") == "Memory"
                for v in live["spec"]["volumes"]
            )
            and not any(live["spec"].get(k) for k in ("hostNetwork", "hostIPC", "hostPID"))
            and live["status"]["containerStatuses"][0]["imageID"] == IMAGE,
            "Audit pod identity changed",
        )
        must(
            command(
                pod,
                [
                    "tar",
                    "--extract",
                    "--file=-",
                    "--no-same-owner",
                    "--no-same-permissions",
                    "-C",
                    "/data",
                ],
                data,
                40,
            )
            == 0,
            "Isolated archive transfer failed",
        )
        must(
            command(pod, ["touch", "/data/.soyspray-vw-ready"]) == 0,
            "Isolated readiness marker failed",
        )
        await_http = 'for i in $(seq 1 45); do test "$(curl -sS -o /dev/null -w "%{http_code}" --max-time 2 http://127.0.0.1:8080/alive)" != 200 || exit 0; sleep 1; done; exit 1'
        must(
            command(pod, ["/bin/sh", "-ec", await_http], timeout=65) == 0,
            "Isolated Vaultwarden did not answer HTTP 200",
        )
    finally:
        real = api.get("Pod", pod, NS)
        if real and real["metadata"]["uid"] == owned["metadata"]["uid"]:
            api.remove("Pod", pod, NS, LABEL, checked=real)
