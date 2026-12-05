import contextlib
import hashlib
import importlib.util
import ssl
import subprocess
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[3] / "playbooks/operations/security/pikvm-tls/receive.py"
spec = importlib.util.spec_from_file_location("pikvm_tls_receiver", SOURCE)
receiver = importlib.util.module_from_spec(spec)
spec.loader.exec_module(receiver)


def openssl(*args):
    subprocess.run(["openssl", *map(str, args)], check=True, capture_output=True)


def test_receiver_rejects_a_different_private_key_before_install(tmp_path, monkeypatch):
    root = tmp_path / "ca"
    root_key = tmp_path / "ca.key"
    openssl(
        "req",
        "-new",
        "-x509",
        "-newkey",
        "ec",
        "-pkeyopt",
        "ec_paramgen_curve:P-256",
        "-nodes",
        "-subj",
        "/CN=test CA",
        "-days",
        "30",
        "-keyout",
        root_key,
        "-out",
        root,
    )
    request = tmp_path / "request"
    key = tmp_path / "server.key"
    cert = tmp_path / "server.crt"
    openssl(
        "req",
        "-new",
        "-newkey",
        "ec",
        "-pkeyopt",
        "ec_paramgen_curve:P-256",
        "-nodes",
        "-subj",
        "/CN=" + receiver.HOST,
        "-addext",
        "subjectAltName=DNS:" + receiver.HOST,
        "-keyout",
        key,
        "-out",
        request,
    )
    openssl(
        "x509",
        "-req",
        "-in",
        request,
        "-CA",
        root,
        "-CAkey",
        root_key,
        "-days",
        "21",
        "-copy_extensions",
        "copy",
        "-out",
        cert,
    )
    expected = ssl.PEM_cert_to_DER_cert(cert.read_text())
    cert.write_bytes(cert.read_bytes() + root.read_bytes())
    monkeypatch.setenv("SSL_CERT_FILE", str(root))
    assert receiver.validate(tmp_path) == expected
    key.write_bytes(root_key.read_bytes())
    with pytest.raises(ssl.SSLError):
        receiver.validate(tmp_path)


def test_failed_reload_restores_complete_pair_and_retry_activates_it(tmp_path, monkeypatch):
    tls = tmp_path / "nginx"
    tls.mkdir()
    stage = tmp_path / "new"
    stage.mkdir()
    for name in receiver.FILES:
        (tls / name).write_text("original " + name)
        (stage / name).write_text("new " + name)
    store = tls / "soyspray"
    monkeypatch.setattr(receiver, "TLS", tls)
    monkeypatch.setattr(receiver, "STORE", store)
    monkeypatch.setattr(receiver, "CURRENT", store / "current")
    monkeypatch.setattr(receiver, "writable_root", contextlib.nullcontext)
    monkeypatch.setattr(receiver.os, "sync", lambda: None)
    monkeypatch.setattr(receiver, "call", lambda *args: None)

    def failed(_):
        raise RuntimeError("verification failed")

    monkeypatch.setattr(receiver, "restart_and_verify", failed)
    with pytest.raises(RuntimeError, match="verification failed"):
        receiver.install(stage, b"candidate")
    assert [(tls / n).read_text() for n in receiver.FILES] == [
        "original " + n for n in receiver.FILES
    ]
    monkeypatch.setattr(receiver, "restart_and_verify", lambda _: None)
    receiver.install(stage, b"candidate")
    assert [(tls / n).read_text() for n in receiver.FILES] == ["new " + n for n in receiver.FILES]
    assert (store / "current").resolve().name == hashlib.sha256(b"candidate").hexdigest()
