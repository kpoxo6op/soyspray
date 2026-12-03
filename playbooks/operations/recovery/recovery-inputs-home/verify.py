"""Verify source attestation, decrypt and check all members on the operator recovery host."""

import argparse
import datetime as dt
import hashlib
import json
import re
import resource
import socket
import subprocess
import sys
import tempfile
import zipfile
from contextlib import ExitStack
from pathlib import Path

from archive import LIMIT, verify_archive
from seal import pinned_recipient

CONTEXT = "soyspray-recovery-inputs-home-v1"


def receipt_bytes(receipt):
    if (
        not isinstance(receipt, dict)
        or set(receipt) != {"day_utc", "bytes", "ciphertext_sha256"}
        or not re.fullmatch("[0-9a-f]{64}", receipt["ciphertext_sha256"])
        or type(receipt["bytes"]) is not int
        or not 0 < receipt["bytes"] <= LIMIT
        or dt.date.fromisoformat(receipt["day_utc"]).isoformat() != receipt["day_utc"]
    ):
        raise ValueError("Invalid receipt")
    return (json.dumps(receipt, sort_keys=True, separators=(",", ":")) + "\n").encode()


def verify(blob, receipt, allowed, signature, cert, key, pin, expected_catalog, models=None):
    canonical = receipt_bytes(receipt)
    if (
        len(blob) != receipt["bytes"]
        or hashlib.sha256(blob).hexdigest() != receipt["ciphertext_sha256"]
    ):
        raise ValueError("Ciphertext receipt mismatch")
    subprocess.run(
        [
            "ssh-keygen",
            "-Y",
            "verify",
            "-f",
            str(allowed),
            "-I",
            "soyspray-recovery-inputs",
            "-n",
            CONTEXT,
            "-s",
            str(signature),
        ],
        input=canonical,
        check=True,
        capture_output=True,
        timeout=10,
    )
    pinned_recipient(cert.read_bytes(), pin, for_encryption=False)
    # OpenSSL may write plaintext before detecting a bad GCM tag. Only parse after its successful exit.
    plaintext = subprocess.run(
        [
            "openssl",
            "cms",
            "-decrypt",
            "-binary",
            "-inform",
            "DER",
            "-recip",
            str(cert),
            "-inkey",
            str(key),
        ],
        input=blob,
        capture_output=True,
        check=True,
        timeout=60,
    ).stdout
    return verify_archive(plaintext, expected_catalog, models)


def main():
    if socket.gethostname().split(".")[0] in {"platt", "node-0", "node-1", "node-2"}:
        raise ValueError("Use an independent operator recovery host")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    parser = argparse.ArgumentParser(description=__doc__)
    source_form = parser.add_mutually_exclusive_group(required=True)
    source_form.add_argument("--receipt", type=Path)
    source_form.add_argument("--signed-receipt", type=Path)
    parser.add_argument("--signature", type=Path)
    for option in ("allowed-signers", "recipient-cert", "recipient-key"):
        parser.add_argument("--" + option, type=Path, required=True)
    parser.add_argument("--recipient-spki-sha256", required=True)
    parser.add_argument("--expected-catalog-sha256", required=True)
    args = parser.parse_args()
    if bool(args.receipt) != bool(args.signature):
        parser.error("--receipt requires --signature; --signed-receipt contains its own signature")
    with ExitStack() as stack:
        with (args.signed_receipt or args.receipt).open("rb") as source:
            raw = source.read(8193)
        if len(raw) > 8192:
            raise ValueError("Oversized receipt")
        data = json.loads(raw)
        signature = args.signature
        if args.signed_receipt:
            if set(data) != {"receipt", "signature"} or len(data["signature"]) > 4096:
                raise ValueError("Invalid signed receipt")
            # Only a public SSH signature is materialized on this independent verifier.
            sig = stack.enter_context(tempfile.NamedTemporaryFile())
            sig.write(data["signature"].encode("ascii"))
            sig.flush()
            signature = sig.name
            data = data["receipt"]
        result = verify(
            sys.stdin.buffer.read(LIMIT + 1),
            data,
            args.allowed_signers,
            signature,
            args.recipient_cert,
            args.recipient_key,
            args.recipient_spki_sha256,
            args.expected_catalog_sha256,
        )
    print(json.dumps(result))


if __name__ == "__main__":
    try:
        main()
    except (
        OSError,
        KeyError,
        TypeError,
        ValueError,
        EOFError,
        zipfile.BadZipFile,
        subprocess.SubprocessError,
    ):
        sys.exit("Independent archive verification failed; no members were extracted.")
