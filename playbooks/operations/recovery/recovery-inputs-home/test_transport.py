import datetime as dt
import hashlib
import io
import runpy
import struct
import subprocess
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).parent
source = runpy.run_path(str(ROOT / "seal.py"))
sink = runpy.run_path(str(ROOT / "receive.py"))
DAY = dt.date.today().isoformat()
SAMPLE = b"synthetic recovery fixture; never read an operator file\n" * 4000


@pytest.fixture(scope="module")
def recipient():
    with tempfile.TemporaryDirectory(dir="/dev/shm") as temp:
        cert, key = [Path(temp) / name for name in ["test.crt", "test.key"]]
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
        pem = cert.read_bytes()
        pub = source["openssl"](["x509", "-pubkey", "-noout"], pem)
        pin = hashlib.sha256(
            source["openssl"](["pkey", "-pubin", "-outform", "DER"], pub)
        ).hexdigest()
        yield cert, key, pem, pin


def test_real_cms_round_trip_immutable_receipt_and_tamper(tmp_path, recipient):
    cert, key, pem, pin = recipient
    wire = io.BytesIO()
    expected = source["seal"](lambda dest: dest.write(SAMPLE), wire, pem, pin)
    assert SAMPLE[:100] not in wire.getvalue()
    wire.seek(0)
    saved = sink["accept"](tmp_path, wire, DAY, 0)
    assert saved == {"day_utc": DAY, **expected}
    objects, used = sink["read_catalog"](tmp_path)
    assert used >= saved["bytes"]
    archive, digest = objects[DAY]
    assert archive.stat().st_mode & 0o777 == 0o400
    assert sink["receipt"](archive, DAY, digest) == saved
    cmd = [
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
    ]
    assert (
        subprocess.run(cmd, input=archive.read_bytes(), capture_output=True, check=True).stdout
        == SAMPLE
    )
    damaged = bytearray(archive.read_bytes())
    damaged[len(damaged) // 2] ^= 1
    assert subprocess.run(cmd, input=damaged, capture_output=True).returncode != 0
    wire.seek(0)
    with pytest.raises(FileExistsError):
        sink["accept"](tmp_path, wire, DAY, used)
    assert list(tmp_path.iterdir()) == [archive]


def test_failed_producer_truncation_and_wrong_key_never_commit(tmp_path, recipient):
    _, _, pem, pin = recipient

    def failed(dest):
        dest.write(SAMPLE)
        raise RuntimeError("synthetic change detected")

    wire = io.BytesIO()
    with pytest.raises(ValueError, match="did not finish"):
        source["seal"](failed, wire, pem, pin)
    wire.seek(0)
    with pytest.raises(ValueError, match="Incomplete"):
        sink["accept"](tmp_path, wire, DAY, 0)
    with pytest.raises(ValueError, match="pin"):
        source["seal"](
            lambda _: pytest.fail("no collection before binding"), io.BytesIO(), pem, "0" * 64
        )
    assert not list(tmp_path.iterdir())


def test_budget_random_plaintext_and_unknown_state_are_rejected(tmp_path):
    with pytest.raises(ValueError):
        sink["accept"](tmp_path, io.BytesIO(), DAY, sink["CAP"] - sink["LIMIT"] + 1)
    wire = io.BytesIO(sink["MAGIC"] + struct.pack("!I", 20) + b"plaintext" * 3)
    with pytest.raises(ValueError):
        sink["accept"](tmp_path, wire, DAY, 0)
    assert not list(tmp_path.iterdir())
    orphan = tmp_path / ".incoming-interrupted"
    orphan.touch()
    with pytest.raises(ValueError):
        sink["read_catalog"](tmp_path)
    assert orphan.exists()


def test_readback_is_ciphertext_and_requires_exact_receipt(tmp_path, recipient):
    _, _, pem, pin = recipient
    wire = io.BytesIO()
    source["seal"](lambda dest: dest.write(SAMPLE), wire, pem, pin)
    wire.seek(0)
    saved = sink["accept"](tmp_path, wire, DAY, 0)
    archive = next(tmp_path.iterdir())
    output = io.BytesIO()
    with pytest.raises(ValueError):
        sink["stream_object"](archive, DAY, "0" * 64, output)
    assert output.getvalue() == b""
    sink["stream_object"](archive, DAY, saved["ciphertext_sha256"], output)
    assert hashlib.sha256(output.getvalue()).hexdigest() == saved["ciphertext_sha256"]
    assert SAMPLE[:100] not in output.getvalue()
