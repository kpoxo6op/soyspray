"""Validate an independently bootstrapped recovery enrollment before touching source data."""

import hashlib
import json
import os
import re
import stat
import subprocess
from pathlib import Path

from catalog import regular
from seal import pinned_recipient

CONFIG = Path("/etc/soyspray-recovery-inputs-home")
REGISTER = "soyspray-recovery-inputs-enrollment-v1"
PROOF = "soyspray-recovery-inputs-possession-v1"


def require(test):
    if not test:
        raise ValueError("Recovery enrollment or metadata gate failed")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":")) + "\n").encode()


def registered_file(name, limit=32768, *, directory=CONFIG):
    require(re.fullmatch(r"[a-z0-9.-]+", name))
    for parent in (Path("/"), *reversed(directory.parents[:-1]), directory):
        m = parent.lstat()
        require(stat.S_ISDIR(m.st_mode) and m.st_uid == 0 and not m.st_mode & 0o022)
    with regular(directory / name) as f:
        meta = os.fstat(f.fileno())
        require(meta.st_uid == 0 and not meta.st_mode & 0o022 and meta.st_size <= limit)
        data = f.read(limit + 1)
        require(0 < len(data) <= limit)
        return data


def public(blob):
    parts = blob.rstrip().split()
    supported = {
        b"ssh-ed25519",
        b"ssh-rsa",
        b"ecdsa-sha2-nistp256",
        b"ecdsa-sha2-nistp384",
        b"ecdsa-sha2-nistp521",
        b"sk-ssh-ed25519@openssh.com",
        b"sk-ecdsa-sha2-nistp256@openssh.com",
    }
    require(len(parts) >= 2 and parts[0] in supported and len(blob.splitlines()) == 1)
    return b" ".join(parts[:2])


def verify_sig(pub, context, message, signature):
    key = public(pub)
    with (
        os.fdopen(os.memfd_create("public-signature"), "w+b") as sig,
        os.fdopen(os.memfd_create("public-anchor"), "w+b") as anchor,
    ):
        sig.write(signature)
        sig.seek(0)
        anchor.write(b"enrolled " + key + b"\n")
        anchor.seek(0)
        subprocess.run(
            [
                "ssh-keygen",
                "-Y",
                "verify",
                "-I",
                "enrolled",
                "-n",
                context,
                "-f",
                f"/proc/self/fd/{anchor.fileno()}",
                "-s",
                f"/proc/self/fd/{sig.fileno()}",
            ],
            input=message,
            capture_output=True,
            check=True,
            pass_fds=(sig.fileno(), anchor.fileno()),
            timeout=10,
        )


def existing_registration():
    return json.loads(
        registered_file("recipient.json", directory=Path("/etc/soyspray-recovery-trust"))
    )


def authorized(now, read=registered_file, lookup=existing_registration):
    reg = json.loads(read("enrollment.json"))
    if reg.get("schema") == 2:
        return owner_approved(reg, read)
    registrar, owner, sender = [read(n + ".pub") for n in ("registrar", "owner", "source")]
    require(public(owner) != public(sender))
    trust = lookup()
    require(
        reg.keys()
        == {
            "schema",
            "registration_id",
            "issued",
            "expires",
            "operator_domain",
            "receiver",
            "witness_host",
            "hashes",
            "recipient_spki",
            "challenge_sha256",
            "challenge_answer_sha256",
            "catalog_sha256",
        }
        and reg["schema"] == 1
        and type(reg["issued"]) is int
        and type(reg["expires"]) is int
        and reg["issued"] <= now < reg["expires"]
        and reg["receiver"] == "ubuntu@192.168.20.10"
        and re.fullmatch(r"[a-zA-Z0-9_.-]{1,80}", reg["operator_domain"])
        and re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,200}", reg["witness_host"])
        and reg["witness_host"].split(".")[0]
        not in ("localhost", "platt", "node-0", "node-1", "node-2")
        and reg["witness_host"] not in ("192.168.20.10", "192.168.20.11", "192.168.20.12")
        and all(
            re.fullmatch("[0-9a-f]{64}", reg[k])
            for k in (
                "recipient_spki",
                "challenge_sha256",
                "challenge_answer_sha256",
                "catalog_sha256",
            )
        )
    )
    require(
        trust.get("active") is True
        and trust.get("operator_custody") == "independent-of-platt-and-cluster"
        and reg["registration_id"] == trust["registration_id"]
        and isinstance(reg["registration_id"], str)
        and bool(reg["registration_id"])
        and type(trust["registered_at"]) is int
        and trust["registered_at"] < reg["issued"]
        and reg["recipient_spki"] == trust["recipient_spki"]
        and reg["operator_domain"] == trust["operator_domain"]
        and digest(public(owner)) == trust["owner_key_sha256"]
        and digest(public(registrar)) == trust["registrar_key_sha256"]
    )
    verify_sig(registrar, REGISTER, canonical(reg), read("enrollment.sig"))
    answer = json.loads(read("response.json"))
    require(
        set(answer) == {"enrollment_sha256", "answer_hex", "domain"}
        and answer["domain"] == reg["operator_domain"]
        and answer["enrollment_sha256"] == digest(canonical(reg))
        and re.fullmatch("[0-9a-f]{64}", answer["answer_hex"])
        and digest(bytes.fromhex(answer["answer_hex"])) == reg["challenge_answer_sha256"]
    )
    verify_sig(owner, PROOF, canonical(answer), read("response.sig"))
    require(digest(read("challenge.cms")) == reg["challenge_sha256"])
    files = (
        "recipient.crt",
        "owner.pub",
        "source.pub",
        "receiver-hosts",
        "witness-hosts",
        "source-map.json",
    )
    require(
        set(reg["hashes"]) == set(files)
        and all(re.fullmatch("[0-9a-f]{64}", v) for v in reg["hashes"].values())
    )
    # Delay even opening the private path map until receiver and witness capacity/admission succeed.
    for name in files[:-1]:
        require(digest(read(name)) == reg["hashes"][name])
    cert = read("recipient.crt")
    pinned_recipient(cert, reg["recipient_spki"])
    return reg, cert, sender


def owner_approved(reg, read):
    """One operator may pin the enrollment and confirm a response from their own offline executor."""
    require(
        set(reg)
        == {
            "schema",
            "receiver",
            "operator_domain",
            "hashes",
            "recipient_spki",
            "challenge_sha256",
            "challenge_answer_sha256",
            "catalog_sha256",
        }
        and type(reg["schema"]) is int
        and reg["schema"] == 2
        and reg["receiver"] == "ubuntu@192.168.20.10"
        and re.fullmatch(r"[a-zA-Z0-9_.-]{1,80}", reg["operator_domain"])
        and all(
            re.fullmatch("[0-9a-f]{64}", reg[k])
            for k in (
                "recipient_spki",
                "challenge_sha256",
                "challenge_answer_sha256",
                "catalog_sha256",
            )
        )
    )
    approve = json.loads(read("custody-approval.json"))
    answer = json.loads(read("response.json"))
    enrollment_hash = digest(canonical(reg))
    require(
        set(approve)
        == {
            "known_recipient_spki",
            "enrollment_sha256",
            "confirmed_response_sha256",
            "off_cluster_confirmed",
        }
        and approve["off_cluster_confirmed"] is True
        and approve["known_recipient_spki"] == reg["recipient_spki"]
        and approve["enrollment_sha256"] == enrollment_hash
        and approve["confirmed_response_sha256"] == digest(canonical(answer))
    )
    require(
        set(answer) == {"domain", "enrollment_sha256", "answer_hex"}
        and answer["domain"] == reg["operator_domain"]
        and answer["enrollment_sha256"] == enrollment_hash
        and re.fullmatch("[0-9a-f]{64}", answer["answer_hex"])
        and digest(bytes.fromhex(answer["answer_hex"])) == reg["challenge_answer_sha256"]
        and digest(read("challenge.cms")) == reg["challenge_sha256"]
    )
    hashes = reg["hashes"]
    require(
        set(hashes) == {"recipient.crt", "source.pub", "receiver-hosts", "source-map.json"}
        and all(re.fullmatch("[0-9a-f]{64}", v) for v in hashes.values())
    )
    cert, sender = read("recipient.crt"), read("source.pub")
    require(
        digest(cert) == hashes["recipient.crt"]
        and digest(sender) == hashes["source.pub"]
        and digest(read("receiver-hosts")) == hashes["receiver-hosts"]
    )
    public(sender)
    pinned_recipient(cert, reg["recipient_spki"])
    return reg, cert, sender
