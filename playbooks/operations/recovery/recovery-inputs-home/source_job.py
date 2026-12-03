"""Daily activated-only job. The receiver gets ciphertext; the witness gets signed metadata."""

import base64
import datetime as dt
import json
import resource
import socket
import subprocess
import sys

import archive
import catalog
import producer
from enrollment import CONFIG, authorized, canonical, digest, registered_file, require, verify_sig
from seal import receiver_command, strict_ssh
from verify import CONTEXT, receipt_bytes

ACTIVE = {"gi-v7.tflite": "openwakeword-gi-model-v7b", "gi-v2.tflite": "openwakeword-gi-model-v2"}
WITNESS = "/usr/local/bin/soyspray-recovery-inputs-receipt"


def bounded(cmd, data, limit):
    require(len(data) <= 8192)
    with subprocess.Popen(
        ["timeout", "--kill-after=2s", "35s", *cmd],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as proc:
        try:
            with proc.stdin as pipe:
                pipe.write(data)
            reply = proc.stdout.read(limit + 1)
            require(0 < len(reply) <= limit and proc.wait(timeout=40) == 0)
            return reply
        finally:
            if proc.poll() is None:
                proc.kill()


def rpc(cmd, data=None):
    return json.loads(bounded(cmd, data or b"", 8192))


def active_model(name):
    require(name in ACTIVE.values())
    cmd = [
        *strict_ssh("ubuntu@192.168.20.10", CONFIG / "receiver-hosts"),
        "sudo",
        "-n",
        "kubectl",
        "--kubeconfig=/etc/kubernetes/admin.conf",
        "get",
        "--raw",
        "/api/v1/namespaces/home-automation/configmaps/" + name,
    ]
    res = bounded(cmd, b"", 8 * 1024**2)
    model = base64.b64decode(json.loads(res)["binaryData"]["gi.tflite"], validate=True)
    require(model[4:8] == b"TFL3")
    return digest(model)


def approved_catalog(reg):
    blob = registered_file("source-map.json", 256 * 1024)
    require(digest(blob) == reg["hashes"]["source-map.json"])
    paths = json.loads(blob)
    require(
        type(paths) is dict
        and 0 < len(paths) <= archive.MAX_FILES
        and all(isinstance(v, str) and v.startswith("/") for v in paths.values())
    )
    names = {"local/" + n for n in paths} | archive.NODES | {"voice/" + m for m in archive.MODELS}
    archive.validate_names(names, archive.MODELS)
    require(archive.catalog_fingerprint(names) == reg["catalog_sha256"])
    models = {m: (ACTIVE[m], h) for m, h in archive.MODELS.items()}

    def current():
        return catalog.build(lambda: paths, read_node, active_model, models)

    def read_node(n, f):
        return catalog.node_config(n, f, known_hosts=CONFIG / "receiver-hosts")

    return current


def tick(now):
    reg, cert, pub = authorized(int(now.timestamp()))
    day = now.date().isoformat()
    receiver = receiver_command(CONFIG / "receiver-hosts")
    local = reg.get("schema") == 2
    if local:
        receipt_store, read_action, write_action = receiver, "attested", "attest"
    else:
        receipt_store = strict_ssh(
            "soyspray-receipts@" + reg["witness_host"], CONFIG / "witness-hosts"
        ) + [WITNESS]
        read_action, write_action = "get", "record"
    stored = rpc([*receipt_store, read_action, day])
    state = rpc([*receiver, "preflight", day])
    if stored != {"day_utc": day, "present": False}:
        require(
            set(stored) == {"receipt", "signature"}
            and stored["receipt"] == state
            and state["day_utc"] == day
        )
        verify_sig(pub, CONTEXT, receipt_bytes(state), stored["signature"].encode())
        return "already-attested"
    require(state == {"day_utc": day, "can_accept": True})
    # Confirm the already-enrolled source signing agent before crossing the source read boundary.
    probe = subprocess.run(
        [
            "ssh-keygen",
            "-Y",
            "sign",
            "-f",
            str(CONFIG / "source.pub"),
            "-n",
            "soyspray-recovery-inputs-agent-probe",
        ],
        input=b"agent preflight\n",
        capture_output=True,
        check=True,
        timeout=10,
    ).stdout
    verify_sig(pub, "soyspray-recovery-inputs-agent-probe", b"agent preflight\n", probe)
    receipt, sig = producer.backup_day(
        approved_catalog(reg),
        reg["catalog_sha256"],
        cert,
        reg["recipient_spki"],
        CONFIG / "source.pub",
        receiver_known_hosts=CONFIG / "receiver-hosts",
        day=day,
    )
    require(receipt["day_utc"] == day)
    verify_sig(pub, CONTEXT, receipt_bytes(receipt), sig)
    signed = {"receipt": receipt, "signature": sig.decode("ascii")}
    # Preserve aggregate-only source evidence in case the receiver commits and the witness becomes unavailable.
    print(canonical(signed).decode(), end="", flush=True)
    require(rpc([*receipt_store, write_action, day], canonical(signed)) == signed)
    require(rpc([*receipt_store, read_action, day]) == signed)
    return "signed-on-seagate" if local else "witnessed"


if __name__ == "__main__":
    try:
        require(socket.gethostname().split(".")[0] == "platt")
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        print(tick(dt.datetime.now(dt.timezone.utc)))
    except Exception:
        sys.exit("Daily recovery-input gate failed; reconcile signed UTC-day evidence.")
