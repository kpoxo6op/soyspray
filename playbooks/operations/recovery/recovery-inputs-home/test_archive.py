import hashlib
import io
import json
import socket
import subprocess
import sys
import time

import archive
import catalog
import producer
import pytest
import receive
import seal
import verify


def synthetic(tmp_path):
    local = {
        "kubeconfig": b"fake-test-config",
        "ssh/config": b"test",
        "ssh/known_hosts": b"test",
        "aws/config": b"ordinary test string",
        "kubespray/fixture": b"another fixture",
    }
    models = {}
    for m in ("gi-v7.tflite", "gi-v2.tflite"):
        value = b"TESTTFL3synthetic-" + m.encode()
        local["recovery/voice-models/" + m] = value
        models[m] = ("fixture-" + m, hashlib.sha256(value).hexdigest())
    for n in range(41):
        local[f"recovery/test-{n}"] = f"synthetic number {n}".encode()
    paths = {}
    for label, data in local.items():
        source = tmp_path / label
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_bytes(data)
        paths[label] = source

    def node(n, f):
        return io.BytesIO(n.encode() + b"\n" if f == "hostname" else b"synthetic config")

    def inventory():
        return catalog.build(lambda: paths, node, lambda c: models[c[8:]][1], models)

    return inventory, {m: value[1] for m, value in models.items()}, paths


def test_full_signed_archive_and_off_cluster_verification(tmp_path, monkeypatch, capsys):
    inventory, models, _ = synthetic(tmp_path / "original")
    cert, key, signer = (tmp_path / n for n in ("cert", "test-key", "test-signer"))
    subprocess.run(
        [
            "openssl",
            "req",
            "-new",
            "-x509",
            "-newkey",
            "rsa:3072",
            "-nodes",
            "-keyout",
            str(key),
            "-out",
            str(cert),
            "-subj",
            "/CN=synthetic-test-only",
            "-days",
            "2",
        ],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(signer)],
        check=True,
        capture_output=True,
    )
    allowed = tmp_path / "allowed"
    allowed.write_text("soyspray-recovery-inputs " + signer.with_suffix(".pub").read_text())
    pem = cert.read_bytes()
    spki = seal.openssl(
        ["pkey", "-pubin", "-outform", "DER"], seal.openssl(["x509", "-pubkey", "-noout"], pem)
    )
    pin = hashlib.sha256(spki).hexdigest()
    approved = archive.catalog_fingerprint(inventory())
    files = tmp_path / "ciphertext"
    files.mkdir()
    monkeypatch.setattr(archive, "MODELS", models)

    def loopback(produce, recipient, checked_pin, day):
        wire = io.BytesIO()
        expected = seal.seal(produce, wire, recipient, checked_pin)
        assert b"synthetic number" not in wire.getvalue()
        wire.seek(0)
        saved = receive.accept(files, wire, day, 0)
        assert saved == {"day_utc": day, **expected}
        return saved

    monkeypatch.setattr(producer, "submit", loopback)
    # The only key loaded in this isolated agent is the generated synthetic test identity.
    agent_socket = tmp_path / "test-agent"
    monkeypatch.setenv("SSH_AUTH_SOCK", str(agent_socket))
    with subprocess.Popen(
        ["ssh-agent", "-D", "-a", str(agent_socket)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ) as agent:
        try:
            for _ in range(100):
                if agent_socket.exists():
                    break
                time.sleep(0.01)
            subprocess.run(
                ["ssh-add", str(signer)], stdin=subprocess.DEVNULL, check=True, capture_output=True
            )
            saved, signature = producer.backup_day(
                inventory, approved, pem, pin, signer.with_suffix(".pub")
            )
        finally:
            agent.terminate()
    expected_day = saved["day_utc"]
    sig = tmp_path / "attestation.sig"
    sig.write_bytes(signature)
    blob = next(files.iterdir()).read_bytes()
    metadata = tmp_path / "receipt.json"
    metadata.write_bytes(verify.receipt_bytes(saved))
    monkeypatch.setattr(socket, "gethostname", lambda: "synthetic-independent-executor")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "verify.py",
            "--receipt",
            str(metadata),
            "--allowed-signers",
            str(allowed),
            "--signature",
            str(sig),
            "--recipient-cert",
            str(cert),
            "--recipient-key",
            str(key),
            "--recipient-spki-sha256",
            pin,
            "--expected-catalog-sha256",
            approved,
        ],
    )
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(blob)))
    monkeypatch.setattr(verify.resource, "setrlimit", lambda *args: None)
    verify.main()
    assert json.loads(capsys.readouterr().out)["members_verified"] == 62
    counts = verify.verify(blob, saved, allowed, sig, cert, key, pin, approved, models)
    assert (
        set(counts) == {"integrity", "members_verified", "bytes_verified"}
        and counts["members_verified"] == 62
    )
    with pytest.raises(subprocess.CalledProcessError):
        verify.verify(
            blob,
            dict(saved, day_utc="2000-01-01" if expected_day != "2000-01-01" else "2001-01-01"),
            allowed,
            sig,
            cert,
            key,
            pin,
            approved,
            models,
        )
    with pytest.raises(ValueError, match="receipt mismatch"):
        verify.verify(blob[:-1], saved, allowed, sig, cert, key, pin, approved, models)


def test_source_added_replaced_symlinked_or_changed_must_abort(tmp_path):
    inventory, models, paths = synthetic(tmp_path)
    approved = archive.catalog_fingerprint(inventory())
    calls = []

    def changed():
        calls.append(1)
        if len(calls) == 2:
            paths["kubeconfig"].write_bytes(b"changed input")
        return inventory()

    with pytest.raises(ValueError):
        archive.produce(io.BytesIO(), changed, approved, models)
    paths["kubeconfig"].unlink()
    paths["kubeconfig"].symlink_to(paths["ssh/config"])
    with pytest.raises(OSError):
        archive.produce(io.BytesIO(), inventory, approved, models)
    bad = inventory()
    bad["local/../../outside"] = lambda: io.BytesIO()
    with pytest.raises(ValueError):
        archive.produce(io.BytesIO(), lambda: bad, approved, models)


def test_live_model_mismatch_and_missing_node_inputs_fail_closed(tmp_path):
    inventory, models, paths = synthetic(tmp_path)
    with pytest.raises(ValueError):
        catalog.build(
            lambda: paths,
            lambda *args: io.BytesIO(),
            lambda _: "wrong",
            {m: (m, h) for m, h in models.items()},
        )
    incomplete = inventory()
    del incomplete["nodes/node-1/hostname"]
    with pytest.raises(ValueError):
        archive.produce(
            io.BytesIO(), lambda: incomplete, archive.catalog_fingerprint(incomplete), models
        )


def test_independent_catalog_rejects_consistently_missing_member(tmp_path):
    inventory, models, paths = synthetic(tmp_path)
    approved = archive.catalog_fingerprint(inventory())
    smaller = dict(inventory())
    del smaller["local/recovery/test-1"]
    with pytest.raises(ValueError):
        archive.produce(io.BytesIO(), lambda: smaller, approved, models)
    wire = io.BytesIO()
    paths["recovery/test-0"].write_bytes(b"")
    archive.produce(wire, inventory, approved, models)
    assert archive.verify_archive(wire.getvalue(), approved, models)["members_verified"] == 62
    with pytest.raises(ValueError):
        archive.verify_archive(wire.getvalue(), archive.catalog_fingerprint(smaller), models)


def test_node_configuration_reader_is_bounded_and_host_pinned(monkeypatch):
    commands = []

    class Process:
        def __init__(self, args, **kwargs):
            commands.append(args)
            self.stdout = io.BytesIO(b"node-2\n")

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def wait(self, timeout):
            return 0

        def poll(self):
            return 0

    monkeypatch.setattr(subprocess, "Popen", Process)
    with catalog.node_config("node-2", "hostname") as stream:
        assert stream.read() == b"node-2\n"
    assert commands[0][-6:] == ["ubuntu@192.168.20.12", "sudo", "-n", "cat", "--", "/etc/hostname"]
    for invalid in (("node-3", "hostname"), ("node-2", "/etc/hosts")):
        with pytest.raises(KeyError), catalog.node_config(*invalid):
            pass
    assert len(commands) == 1
