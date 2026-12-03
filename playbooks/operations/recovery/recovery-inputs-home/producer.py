"""Produce and attest one daily object from the operator's explicitly approved source catalog."""

import datetime as dt
import subprocess

from archive import produce
from seal import submit
from verify import CONTEXT, receipt_bytes


def backup_day(catalog, expected_catalog, recipient, pin, signing_public_key):
    """Return receipt+signature metadata. A transport failure cannot trigger signing."""
    with signing_public_key.open("rb") as keyfile:
        public = keyfile.read(1025)
    if (
        len(public) > 1024
        or not public.startswith(b"ssh-ed25519 ")
        or len(public.splitlines()) != 1
    ):
        raise ValueError("Expected the enrolled Ed25519 public signing identity")
    day = dt.datetime.now(dt.timezone.utc).date().isoformat()
    receipt = submit(lambda output: produce(output, catalog, expected_catalog), recipient, pin, day)
    signature = subprocess.run(
        ["ssh-keygen", "-Y", "sign", "-f", str(signing_public_key), "-n", CONTEXT],
        input=receipt_bytes(receipt),
        capture_output=True,
        check=True,
        timeout=15,
    ).stdout
    return receipt, signature
