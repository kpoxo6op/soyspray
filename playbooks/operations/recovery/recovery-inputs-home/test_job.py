import datetime as dt
import json
from types import SimpleNamespace

import enrollment as e
import pytest
import source_job as job
import witness


def enrollment_fixture():
    files = {
        n + ".pub": b"ssh-ed25519 fixture-" + n.encode() for n in ("owner", "source", "registrar")
    }
    files.update(
        {
            "recipient.crt": b"public fixture",
            "challenge.cms": b"synthetic envelope",
            "receiver-hosts": b"pinned receiver",
            "witness-hosts": b"pinned witness",
            "source-map.json": b"{}",
        }
    )
    names = (
        "recipient.crt",
        "owner.pub",
        "source.pub",
        "receiver-hosts",
        "witness-hosts",
        "source-map.json",
    )
    reg = {
        "schema": 1,
        "registration_id": "prior-registration",
        "issued": 20,
        "expires": 31,
        "operator_domain": "independent-test-lab",
        "receiver": "ubuntu@192.168.20.10",
        "witness_host": "witness.invalid",
        "hashes": {n: e.digest(files[n]) for n in names},
        "recipient_spki": "a" * 64,
        "challenge_sha256": e.digest(files["challenge.cms"]),
        "catalog_sha256": "b" * 64,
        "challenge_answer_sha256": e.digest(b"a" * 32),
    }
    response = {
        "domain": reg["operator_domain"],
        "enrollment_sha256": e.digest(e.canonical(reg)),
        "answer_hex": (b"a" * 32).hex(),
    }
    files.update(
        {
            "enrollment.json": e.canonical(reg),
            "response.json": e.canonical(response),
            "enrollment.sig": b"reg",
            "response.sig": b"proof",
        }
    )
    registry = {
        "active": True,
        "operator_custody": "independent-of-platt-and-cluster",
        "registered_at": 10,
        "registration_id": reg["registration_id"],
        "recipient_spki": reg["recipient_spki"],
        "operator_domain": reg["operator_domain"],
        "owner_key_sha256": e.digest(e.public(files["owner.pub"])),
        "registrar_key_sha256": e.digest(e.public(files["registrar.pub"])),
    }
    return files, registry


def test_prior_registration_response_and_trust_precede_source_map(monkeypatch):
    files, registry = enrollment_fixture()
    monkeypatch.setattr(e, "pinned_recipient", lambda *a: None)

    def checksig(pub, ctx, msg, sig):
        assert (pub, ctx, sig) in [
            (files["registrar.pub"], e.REGISTER, b"reg"),
            (files["owner.pub"], e.PROOF, b"proof"),
        ]

    monkeypatch.setattr(e, "verify_sig", checksig)

    def read(name):
        assert name != "source-map.json"
        return files[name]

    assert e.authorized(21, read, lambda: registry)[2] == files["source.pub"]
    for altered in (
        {"active": False},
        {"operator_custody": "cluster-seed"},
        {"registered_at": 22},
        {"owner_key_sha256": "0" * 64},
        {"recipient_spki": "3" * 64},
    ):
        with pytest.raises(ValueError):
            e.authorized(21, read, lambda change=altered: {**registry, **change})
    with pytest.raises(ValueError):
        e.authorized(31, read, lambda: registry)
    files["response.json"] = e.canonical(
        {**json.loads(files["response.json"]), "answer_hex": "00" * 32}
    )
    with pytest.raises(ValueError):
        e.authorized(21, read, lambda: registry)


def test_tick_checks_room_and_existing_receipts_before_reading_source(monkeypatch, capsys):
    today = dt.datetime(2026, 12, 3, tzinfo=dt.timezone.utc)
    day = today.date().isoformat()
    reg = {
        "witness_host": "fixture.invalid",
        "recipient_spki": "f" * 64,
        "catalog_sha256": "a" * 64,
    }
    monkeypatch.setattr(job, "authorized", lambda timestamp: (reg, b"public", b"source-pub"))
    monkeypatch.setattr(job.subprocess, "run", lambda *a, **kw: SimpleNamespace(stdout=b"sig"))
    monkeypatch.setattr(job, "verify_sig", lambda *a: None)
    states = {
        "witness": {"day_utc": day, "present": False},
        "receiver": {"day_utc": day, "can_accept": False},
    }
    sources = []

    def rpc(cmd, data=None):
        if cmd[-2] == "preflight":
            return states["receiver"]
        if cmd[-2] == "record":
            states["witness"] = json.loads(data)
        return states["witness"]

    monkeypatch.setattr(job, "rpc", rpc)
    monkeypatch.setattr(job, "approved_catalog", lambda reg: sources.append(1) or "bound-catalog")
    with pytest.raises(ValueError):
        job.tick(today)
    assert not sources
    receipt = {"day_utc": day, "bytes": 234, "ciphertext_sha256": "2" * 64}
    states["receiver"] = receipt
    with pytest.raises(ValueError):
        job.tick(today)
    assert not sources
    states["receiver"] = {"day_utc": day, "can_accept": True}

    def fake_backup(*args, **kwargs):
        assert kwargs["day"] == day and kwargs["receiver_known_hosts"].name == "receiver-hosts"
        states["receiver"] = receipt
        return receipt, b"sig"

    monkeypatch.setattr(job.producer, "backup_day", fake_backup)
    assert job.tick(today) == "witnessed"
    assert job.tick(today) == "already-attested"
    assert sources == [1] and set(json.loads(capsys.readouterr().out)) == {"signature", "receipt"}


def test_witness_is_append_only_and_accepts_metadata_only(tmp_path, monkeypatch):
    tmp_path.chmod(0o700)
    monkeypatch.setattr(witness, "verify_sig", lambda *a: None)
    day = "2026-12-03"
    signed = {
        "receipt": {"day_utc": day, "bytes": 123, "ciphertext_sha256": "1" * 64},
        "signature": "fixture",
    }
    assert not witness.serve("get", day, b"", tmp_path, b"")["present"]
    assert witness.serve("record", day, e.canonical(signed), tmp_path, b"") == signed
    assert witness.serve("get", day, b"", tmp_path, b"") == signed
    with pytest.raises(ValueError):
        witness.serve("record", day, e.canonical({**signed, "extra": "payload"}), tmp_path, b"")
    with pytest.raises(ValueError):
        witness.serve("record", day, e.canonical({**signed, "signature": "another"}), tmp_path, b"")
    assert witness.serve("get", day, b"", tmp_path, b"") == signed


def test_one_offline_operator_no_registry_no_registrar(monkeypatch):
    files, _ = enrollment_fixture()
    reg = json.loads(files["enrollment.json"])
    for field in ("registration_id", "issued", "expires", "witness_host"):
        del reg[field]
    reg["schema"] = 2
    del reg["hashes"]["owner.pub"], reg["hashes"]["witness-hosts"]
    hdr = e.digest(e.canonical(reg))
    response = {
        "domain": reg["operator_domain"],
        "enrollment_sha256": hdr,
        "answer_hex": (b"a" * 32).hex(),
    }
    approval = {
        "known_recipient_spki": reg["recipient_spki"],
        "enrollment_sha256": hdr,
        "confirmed_response_sha256": e.digest(e.canonical(response)),
        "off_cluster_confirmed": True,
    }
    files.update(
        {
            "enrollment.json": e.canonical(reg),
            "response.json": e.canonical(response),
            "custody-approval.json": e.canonical(approval),
        }
    )
    monkeypatch.setattr(e, "pinned_recipient", lambda *a: None)

    def read(k):
        assert k not in (
            "source-map.json",
            "registrar.pub",
            "owner.pub",
            "enrollment.sig",
            "response.sig",
            "witness-hosts",
        )
        return files[k]

    def registry():
        pytest.fail("No institutional registry required")

    assert e.authorized(100, read, registry)[0]["schema"] == 2
    for change in (
        {"off_cluster_confirmed": False},
        {"known_recipient_spki": "4" * 64},
        {"confirmed_response_sha256": "0" * 64},
    ):
        files["custody-approval.json"] = e.canonical({**approval, **change})
        with pytest.raises(ValueError):
            e.authorized(100, read, registry)


def test_local_receipt_is_atomic_immutable_budgeted_and_retrievable(tmp_path, monkeypatch):
    import receive

    d = "2026-12-03"
    data = b"synthetic ciphertext fixture"
    h = e.digest(data)
    obj = tmp_path / (d + "." + h + ".cms")
    obj.write_bytes(data)
    obj.chmod(0o400)
    receipt = receive.receipt(obj, d, h)
    att = {"receipt": receipt, "signature": "fixture-signature"}
    monkeypatch.setattr(
        receive, "source_signature", lambda p: e.require(p["signature"] == "fixture-signature")
    )
    _, used = receive.read_catalog(tmp_path)
    assert receive.signed_receipt("attested", obj, receipt, b"", used) == {
        "day_utc": d,
        "present": False,
    }
    with pytest.raises(ValueError):
        receive.signed_receipt(
            "attest", obj, receipt, e.canonical({**att, "signature": "wrong"}), used
        )
    assert receive.signed_receipt("attest", obj, receipt, e.canonical(att), used) == att
    objects, after = receive.read_catalog(tmp_path)
    assert objects[d][1] == h and after > used
    assert receive.signed_receipt("attested", obj, receipt, b"", after) == att
    assert receive.signed_receipt("attest", obj, receipt, e.canonical(att), after) == att
    with pytest.raises(ValueError):
        receive.signed_receipt(
            "attest", obj, receipt, e.canonical({**att, "receipt": dict(receipt, bytes=123)}), after
        )


def test_local_tick_never_contacts_witness(monkeypatch):
    day = "2026-12-03"
    clock = dt.datetime.fromisoformat(day + "T01:00:00+00:00")
    receipt = {"day_utc": day, "bytes": 5, "ciphertext_sha256": "0" * 64}
    reg = {"schema": 2, "recipient_spki": "1" * 64, "catalog_sha256": "2" * 64}
    monkeypatch.setattr(job, "authorized", lambda now: (reg, b"testcert", b"pub"))
    monkeypatch.setattr(job, "approved_catalog", lambda reg: "approved")
    monkeypatch.setattr(job, "verify_sig", lambda *a: None)
    monkeypatch.setattr(job.subprocess, "run", lambda *a, **kw: SimpleNamespace(stdout=b"sig"))
    packets = []
    sent = []

    def rpc(cmd, data=None):
        assert "ubuntu@192.168.20.10" in cmd and job.WITNESS not in cmd
        if cmd[-2] == "attested":
            return packets[0] if packets else {"day_utc": day, "present": False}
        if cmd[-2] == "attest":
            packets.append(json.loads(data))
            return packets[0]
        assert cmd[-2] == "preflight"
        return receipt if sent else {"day_utc": day, "can_accept": True}

    monkeypatch.setattr(job, "rpc", rpc)

    def backup(*a, **kw):
        sent.append(1)
        return receipt, b"fixture"

    monkeypatch.setattr(job.producer, "backup_day", backup)
    assert job.tick(clock) == "signed-on-seagate"
    assert job.tick(clock) == "already-attested"
    assert sent == [1]


def test_native_openssh_verifies_retained_public_fixture(tmp_path):
    import subprocess

    import receive

    allowed = tmp_path / "public-allowed-signers"
    allowed.write_text(
        "soyspray-recovery-inputs ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIBEMA2/LYy3aGKSKtzB9Z7pkE4CFpcGnVLUiJcBCA4IB\n"
    )
    packet = {
        "receipt": json.loads(
            '{"bytes":17379,"ciphertext_sha256":"da7dad556fc40af1f16f0c3cc5235d66b9c7cd6d11e840769442e2d87b070e9b","day_utc":"2026-12-03"}\n'
        ),
        "signature": "-----BEGIN SSH SIGNATURE-----\nU1NIU0lHAAAAAQAAADMAAAALc3NoLWVkMjU1MTkAAAAgEQwDb8tjLdoYpIq3MH1numQTgI\nWlwadUtSIlwEIDggEAAAAgc295c3ByYXktcmVjb3ZlcnktaW5wdXRzLWhvbWUtdjEAAAAA\nAAAABnNoYTUxMgAAAFMAAAALc3NoLWVkMjU1MTkAAABApu30iNxQVzxbXOG7GI8oj93MT4\nhiahH1PDM8FruUpauvXuQNp+qdA/zdpxwf0TzZ2GALA2Se5OAn4h/M0iBuDQ==\n-----END SSH SIGNATURE-----\n",
    }
    receive.verify_receipt_signature(packet, str(allowed))
    packet["receipt"]["bytes"] += 1
    with pytest.raises(subprocess.CalledProcessError):
        receive.verify_receipt_signature(packet, str(allowed))


def test_offline_cli_accepts_local_sidecar_without_splitting_files(tmp_path, monkeypatch, capsys):
    import io
    import sys
    from pathlib import Path

    import verify

    monkeypatch.setattr(verify.socket, "gethostname", lambda: "offline-fixture")
    monkeypatch.setattr(verify.resource, "setrlimit", lambda *a: None)
    packet = {
        "receipt": {"day_utc": "2026-12-03", "bytes": 12, "ciphertext_sha256": "0" * 64},
        "signature": "public fixture",
    }
    side = tmp_path / "sidecar"
    side.write_bytes(e.canonical(packet))
    args = [
        "verify.py",
        "--signed-receipt",
        str(side),
        "--allowed-signers",
        "public",
        "--recipient-cert",
        "cert",
        "--recipient-key",
        "offline",
        "--recipient-spki-sha256",
        "3" * 64,
        "--expected-catalog-sha256",
        "4" * 64,
    ]
    monkeypatch.setattr(sys, "argv", args)
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"fake")))

    def confirm(blob, receipt, allowed, sig, *args):
        assert (
            blob == b"fake"
            and receipt == packet["receipt"]
            and Path(sig).read_text() == packet["signature"]
        )
        return {"integrity": "verified"}

    monkeypatch.setattr(verify, "verify", confirm)
    verify.main()
    assert json.loads(capsys.readouterr().out) == {"integrity": "verified"}
