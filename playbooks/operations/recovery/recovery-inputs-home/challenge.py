"""Create a harmless challenge or answer one on an independently registered operator executor."""

import argparse
import base64
import json
import secrets
import socket
import subprocess
import sys
from pathlib import Path

from enrollment import REGISTER, canonical, digest, require, verify_sig
from seal import pinned_recipient


def issue(cert, pin):
    certificate = cert.read_bytes()
    pinned_recipient(certificate, pin)
    answer = secrets.token_bytes(32)
    cms = subprocess.run(
        [
            "openssl",
            "cms",
            "-encrypt",
            "-binary",
            "-aes-256-gcm",
            "-outform",
            "DER",
            "-recip",
            str(cert),
            "-keyopt",
            "rsa_padding_mode:oaep",
            "-keyopt",
            "rsa_oaep_md:sha256",
        ],
        input=answer,
        check=True,
        capture_output=True,
        timeout=10,
    ).stdout
    return {
        "challenge_b64": base64.b64encode(cms).decode(),
        "challenge_sha256": digest(cms),
        "challenge_answer_sha256": digest(answer),
    }


def response(enrollment, cms, cert, key, registrar, signature, domain, approved_digest=None):
    require(socket.gethostname().split(".")[0] not in ("platt", "node-0", "node-1", "node-2"))
    reg = json.loads(enrollment.read_bytes())
    if approved_digest is not None:
        require(reg["schema"] == 2 and digest(canonical(reg)) == approved_digest)
    else:
        require(reg["schema"] == 1 and registrar and signature)
        verify_sig(registrar.read_bytes(), REGISTER, canonical(reg), signature.read_bytes())
    require(reg["operator_domain"] == domain)
    pinned_recipient(cert.read_bytes(), reg["recipient_spki"])
    encrypted = cms.read_bytes()
    require(0 < len(encrypted) <= 32768 and digest(encrypted) == reg["challenge_sha256"])
    answer = subprocess.run(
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
        input=encrypted,
        check=True,
        capture_output=True,
        timeout=30,
    ).stdout
    require(len(answer) == 32 and digest(answer) == reg["challenge_answer_sha256"])
    return {
        "domain": reg["operator_domain"],
        "enrollment_sha256": digest(canonical(reg)),
        "answer_hex": answer.hex(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    p = parser.add_subparsers(dest="mode", required=True)
    fresh = p.add_parser("issue")
    fresh.add_argument("--cert", type=Path, required=True)
    fresh.add_argument("--pin", required=True)
    operator = p.add_parser("answer")
    operator.add_argument("--approved-enrollment-sha256")
    operator.add_argument("--registrar", type=Path)
    operator.add_argument("--signature", type=Path)
    operator.add_argument("--domain", required=True)
    for name in ("enrollment", "cms", "cert", "key"):
        operator.add_argument("--" + name, type=Path, required=True)
    a = parser.parse_args()
    result = (
        issue(a.cert, a.pin)
        if a.mode == "issue"
        else response(
            a.enrollment,
            a.cms,
            a.cert,
            a.key,
            a.registrar,
            a.signature,
            a.domain,
            a.approved_enrollment_sha256,
        )
    )
    sys.stdout.buffer.write(canonical(result))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit("Public challenge operation failed")
