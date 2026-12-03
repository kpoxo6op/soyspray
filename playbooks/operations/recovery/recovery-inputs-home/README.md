# Sealed recovery-input transport

This package implements a non-staging producer, an append-only daily receiver and
an off-cluster verifier for an operator-approved catalog.
The native source job and timer are staged as inert files. There is no deployed sender, timer, production recovery point or
retirement action. The existing AWS recovery-input service is still the only
exercised production path for this input set.

## Scope and trust

The maintained source inventory is in `apps/recovery-input-backup/backup.py`.
It includes private bootstrap and identity material, the two preserved voice
models and the active connection's auxiliary inputs. The separate collector
checks four declared configuration files on each of the three inventory nodes.
The most recent previously verified aggregate was 62 files and 8,159,363 bytes
on 2026-12-02. A complete replacement must preserve this coverage, the
source-before/after integrity checks and the active/stable model comparisons.
Private names, member hashes, keys and contents belong inside the encrypted
manifest. No part of this prototype runs the legacy staging operation.

The source encrypts to an independently held operator RSA certificate.
The receiver receives ciphertext only. A separate read-only verifier can
compare a ciphertext digest with its receipt. Only a trusted operator
recovery executor holding the matching private key may decrypt the archive
and check every file and its encrypted manifest. Do not distribute this key
to the Seagate host, the cluster or the backup service. Existing LUKS escrow
protects its own images; it does not establish custody of this new CMS recipient.
Keep the signer’s public verification identity and the source-signed receipt outside
the laptop and the cluster. Disaster verification requires neither the signing
agent nor the source laptop.

## Implemented boundaries

`seal.py` exposes a stream adapter for an approved archive producer. It checks
the RSA public-key pin and minimum 2048-bit size, uses OpenSSL CMS
AES-256-GCM with RSA-OAEP/SHA-256, and streams to the verified inventory SSH
host on port 22. No S3 identity, listener, temporary plaintext archive or
Restic cache is needed on platt. Only a successful producer and successful
OpenSSL close can send the final commit frame. A producer exception, truncated
stream or exceeded 16 MiB limit cannot publish a daily object.

On node-0 the proposed root-owned receiver validates the Seagate UUID,
filesystem, model and transport before opening its own directory on the
mounted device. The directory is `/srv/media/.soyspray-recovery-inputs-v1`.
It stays separate from the Immich image and media directories. Each UTC date
has at most one committed, read-only, content-addressed CMS file. A lock
serializes operations. The receiver enforces a **512 MiB total cap** and a
**20% outer-filesystem reserve**, includes the entire candidate in its budget,
and stops on unrecognized files or interrupted uploads. It exposes `put DAY`,
`receipt DAY`, and `get DAY CIPHERTEXT_SHA256`. The last operation streams
verified ciphertext to the independent recovery executor. If SSH is interrupted,
read the existing UTC-day receipt before attempting transmission again.
Publishing is append-only under this service. A privileged receiver operator
still has filesystem control.

Thirty daily objects at the 16 MiB cap require at most 480 MiB of data, plus
filesystem overhead. The next writes eventually reach the total cap. There is
no expiry or pruning command. Continuous 30-day rotation needs an approved
retirement procedure with recovery checks before deleting an older object.

## Producer and source enrollment

`catalog.build(local_inputs, node_input, active_model, models)` accepts the
existing approved logical-name/path mapping, a node reader and the model evidence
provider. `catalog.node_config` reads only the four declared paths on the three
fixed inventory nodes over strict SSH. No Ansible fetch or plaintext staging
directory is used. `archive.produce` opens the approved regular files without
following symlinks, streams their bytes to encryption and rebuilds the entire
catalog to check membership, size and SHA-256 a second time. It checks both
model hashes, their TFLite headers and the three node identities. The ZIP
manifest and member names exist only inside the authenticated envelope.

Independently enroll the expected complete **set of logical member names** using
the operator-approved legacy inventory. Save its `archive.catalog_fingerprint`
privately on the source and on the independent recovery executor. The canonical
input is the UTF-8 encoding of Python's ASCII JSON array of sorted logical names
with compact separators. The pin is stable across content changes. Added,
renamed or omitted members require scope reconciliation before a new enrollment.
Computing the pin from the object being verified would defeat the coverage check.

`producer.backup_day(catalog, expected_catalog, recipient, pin, signing_public_key)`
is the source service entry point. It returns only the matched receiver receipt
and its detached OpenSSH signature. The public Ed25519 signing identity refers
to an existing source signing agent. The recipient private key remains with the
operator. In the standard home route the receiver verifies and durably stores the signed receipt next to the ciphertext. An online external metadata witness is optional. Signing
begins only after the returned receipt matches the ciphertext sent. An absent
signature, including a signing failure after receiver commit, is an unverified
day. Do not re-sign an object solely on the receiver's claim.

Source binding still requires operator validation on the actual source. In the
legacy inventory, kubeconfig resolves referenced CA/certificate/key paths, the
effective SSH configuration selects identities by host, the AWS credentials
file is conditional, and the two fixed local roots determine individual members.
The active voice ConfigMaps supply the model bytes compared with the stable
source versions. None of these machine-dependent inputs was inspected here.
The adapter takes the explicitly approved source mapping without discovering
additional identities or invoking the legacy staging command. Check that the
actual regular-file paths and read permissions work with its no-symlink policy.
A historical count of 62 alone cannot establish current membership.

## Independent verification

On a trusted recovery host outside the cluster and platt, stream the exact
receiver object selected by its signed receipt into the verification CLI.
A trusted allowed-signers file must bind the principal
`soyspray-recovery-inputs` to the enrolled source public signing identity.
Use a trusted executor with protected memory and swap. The verifier keeps
up to 16 MiB of ciphertext and the bounded plaintext archive in memory and
suppresses core dumps. It checks the signature, date, byte count, ciphertext
digest, recipient pin, authenticated CMS decryption and every manifest member.
The operator supplies the catalog pin separately. Certificate expiration
prevents new encryption but does not prevent recovery with the original key.
Successful output contains only integrity status, member count and total bytes.

```sh
python3 verify.py --receipt receipt.json --signature receipt.sig \
  --allowed-signers allowed_signers --recipient-cert operator.crt \
  --recipient-key operator.key --recipient-spki-sha256 "$RECIPIENT_PIN" \
  --expected-catalog-sha256 "$CATALOG_PIN" < daily.cms
```

The receiver's `get DAY CIPHERTEXT_SHA256` can supply standard input directly.
The receipt signature covers compact sorted-key JSON plus one newline.
Retain the signer trust anchor, catalog and recipient pins separately from
the receiver. The integrity check reads every member without extracting it.
The practical disaster drill must also exercise restoration of services in
the intended recovery environment.

## Gates before production use

[Native home service, pinned independent CMS challenge and local signed receipts](ENROLLMENT.md) describes the exact deployment contract. The checked-in code supplies no real identities or enrollment.

1. Challenge the independently held private recipient key on a trusted recovery
   executor with a fresh harmless envelope. Bind the matching public certificate
   and independent SPKI pin. Enroll the signer trust anchor and complete source
   catalog. Keep the trusted public signer and approved catalog pin available on the independent recovery executor.
2. Bind the approved source mapping, fixed node reader and model evidence to the
   producer in an operator-owned source service. Pin installed code and public
   configuration, enforce a native execution timeout and report metadata-only
   failures. Test one real point with the existing AWS service running.
3. Verify the exact source-signed object on the independent executor, prove full
   membership against its enrollment and perform a disaster drill. Measure size,
   sustainable space and ability to preserve 30 daily points. The package does
   not expire old objects or change existing backups.

The synthetic tests use ephemeral keys, a private test SSH agent, generated
source files and a loopback substitute for the receiver connection. They exercise
`backup_day` and the actual verifier CLI code. No real source or cluster
connection is needed.

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
  playbooks/operations/recovery/recovery-inputs-home
```
