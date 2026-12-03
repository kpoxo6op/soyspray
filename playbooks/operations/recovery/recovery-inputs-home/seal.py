"""Bounded stream transport for a validated archive producer. No plaintext output or temporary files."""

import hashlib
import json
import os
import re
import struct
import subprocess
import threading

BLOCK = 64 * 1024
LIMIT = 16 * 1024**2
MAGIC = b"SOY-HOME-CMS-1\n"


def openssl(args, data):
    return subprocess.run(
        ["openssl", *args], input=data, capture_output=True, check=True, timeout=5
    ).stdout


def pinned_recipient(pem, expected, *, for_encryption=True):
    if len(pem) > 32768 or pem.count(b"-----BEGIN CERTIFICATE-----") != 1 or b"PRIVATE KEY" in pem:
        raise ValueError("Expected one public recipient certificate")
    pub = openssl(["x509", "-pubkey", "-noout"], pem)
    der = openssl(["pkey", "-pubin", "-outform", "DER"], pub)
    if not re.fullmatch(r"[0-9a-f]{64}", expected) or hashlib.sha256(der).hexdigest() != expected:
        raise ValueError("Operator public key does not match the independent pin")
    description = openssl(["rsa", "-pubin", "-text", "-noout"], pub)
    bits = re.search(rb"Public-Key: \(([0-9]+) bit\)", description)
    if not bits or int(bits[1]) < 2048:
        raise ValueError("Expected an RSA recipient of at least 2048 bits")
    if for_encryption:
        openssl(["x509", "-noout", "-checkend", "86400"], pem)


def seal(producer, destination, cert, pin):
    """Only emit the commit frame after the producer's own integrity checks and OpenSSL succeed."""
    pinned_recipient(cert, pin)
    error = []
    with os.fdopen(os.memfd_create("public-operator-cert"), "wb+") as public:
        public.write(cert)
        public.seek(0)
        fd = public.fileno()
        cmd = [
            "openssl",
            "cms",
            "-encrypt",
            "-binary",
            "-stream",
            "-aes-256-gcm",
            "-outform",
            "DER",
            "-recip",
            f"/proc/self/fd/{fd}",
            "-keyopt",
            "rsa_padding_mode:oaep",
            "-keyopt",
            "rsa_oaep_md:sha256",
        ]
        with subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            pass_fds=(fd,),
        ) as cipher:

            def write_input():
                try:
                    with cipher.stdin as source:
                        producer(source)
                except BaseException as exc:
                    error.append(type(exc).__name__)

            writer = threading.Thread(target=write_input, daemon=True)
            writer.start()
            digest = hashlib.sha256()
            size = 0
            try:
                destination.write(MAGIC)
                for block in iter(lambda: cipher.stdout.read(BLOCK), b""):
                    size += len(block)
                    if size > LIMIT:
                        raise ValueError("Encrypted daily object exceeds its budget")
                    destination.write(struct.pack("!I", len(block)) + block)
                    digest.update(block)
                writer.join(timeout=10)
                if writer.is_alive() or error or cipher.wait(timeout=10) or not size:
                    raise ValueError("Archive or envelope did not finish")
                destination.write(struct.pack("!I", 0) + digest.digest())
                destination.flush()
            finally:
                if cipher.poll() is None:
                    cipher.kill()
    return {"ciphertext_sha256": digest.hexdigest(), "bytes": size}


def strict_ssh(host, known_hosts=None):
    # Production enrollment supplies an operator-pinned dedicated known-hosts file.
    args = [
        "ssh",
        "-T",
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "UpdateHostKeys=no",
        "-o",
        "ForwardAgent=no",
        "-o",
        "ClearAllForwardings=yes",
        "-o",
        "ConnectTimeout=8",
        "-o",
        "ServerAliveInterval=20",
        "-o",
        "ServerAliveCountMax=2",
    ]
    if known_hosts is not None:
        args.extend(
            [
                "-F",
                "/dev/null",
                "-o",
                "GlobalKnownHostsFile=/dev/null",
                "-o",
                "UserKnownHostsFile=" + str(known_hosts),
            ]
        )
    return [*args, host]


def receiver_command(known_hosts=None):
    return [
        *strict_ssh("ubuntu@192.168.20.10", known_hosts),
        "sudo",
        "-n",
        "/usr/local/sbin/soyspray-recovery-inputs-home",
    ]


def submit(producer, cert, pin, day, *, known_hosts=None):
    """Only transmit to the fixed receiver command."""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        raise ValueError("Invalid UTC day")
    command = receiver_command(known_hosts)
    expected = {"day_utc": day}
    with subprocess.Popen(
        [*command, "put", day],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as transport:
        try:
            with transport.stdin as wire:
                expected.update(seal(producer, wire, cert, pin))
            if transport.wait(timeout=45):
                raise ValueError("Submission outcome uncertain; check the receiver receipt")
            result = json.loads(transport.stdout.read(1024))
            if result != expected:
                raise ValueError("Durable ciphertext receipt does not match the submitted stream")
            return result
        finally:
            if transport.poll() is None:
                transport.kill()
