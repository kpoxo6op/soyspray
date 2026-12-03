"""Prove the supplied RSA recipient matches an accessible SSH signer using a fresh public nonce."""

import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path


def command(*args, data=None):
    return subprocess.run(
        [str(a) for a in args], input=data, stdout=subprocess.PIPE, check=True
    ).stdout


def prove(pem, identity):
    public = identity if identity.suffix == ".pub" else Path(str(identity) + ".pub")
    key = public.read_text().split()
    if len(key) < 2 or key[0] != "ssh-rsa":
        raise ValueError("Use a matching SSH RSA public key with its private signer")
    exported = command("ssh-keygen", "-e", "-m", "PKCS8", "-f", public)
    der = command("openssl", "pkey", "-pubin", "-outform", "DER", data=exported)
    if command("openssl", "pkey", "-pubin", "-in", pem, "-outform", "DER") != der:
        raise ValueError("RSA public key mismatch")
    # Public challenge, allowed signer and detached signature only. No recovery seed exists here.
    with tempfile.TemporaryDirectory(dir="/dev/shm") as tmp:
        allowed = Path(tmp) / "allowed"
        allowed.write_text(f"operator {key[0]} {key[1]}\n")
        challenge = secrets.token_bytes(32)
        namespace = "soyspray-seagate-recovery"
        signature = command(
            "ssh-keygen", "-Y", "sign", "-n", namespace, "-f", identity, data=challenge
        )
        sigfile = Path(tmp) / "challenge.sig"
        sigfile.write_bytes(signature)
        command(
            "ssh-keygen",
            "-Y",
            "verify",
            "-n",
            namespace,
            "-I",
            "operator",
            "-f",
            allowed,
            "-s",
            sigfile,
            data=challenge,
        )


if __name__ == "__main__":
    os.umask(0o077)
    prove(Path(sys.argv[1]), Path(sys.argv[2]))
