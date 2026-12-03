"""Produce and attest one daily object from the operator's explicitly approved source catalog."""

import datetime as dt
import subprocess

from archive import produce
from enrollment import public as public_identity
from seal import submit
from verify import CONTEXT, receipt_bytes


def backup_day(
    catalog,
    expected_catalog,
    recipient,
    pin,
    signing_public_key,
    *,
    receiver_known_hosts=None,
    day=None,
):
    """Return receipt+signature metadata. A transport failure cannot trigger signing."""
    with signing_public_key.open("rb") as keyfile:
        public = keyfile.read(1025)
    if len(public) > 1024:
        raise ValueError("Oversized source public identity")
    public_identity(public)
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    if day is not None and day != today:
        raise ValueError("UTC day changed before source publication")
    day = today
    options = {"known_hosts": receiver_known_hosts} if receiver_known_hosts is not None else {}
    receipt = submit(
        lambda output: produce(output, catalog, expected_catalog), recipient, pin, day, **options
    )
    signature = subprocess.run(
        ["ssh-keygen", "-Y", "sign", "-f", str(signing_public_key), "-n", CONTEXT],
        input=receipt_bytes(receipt),
        capture_output=True,
        check=True,
        timeout=15,
    ).stdout
    return receipt, signature
