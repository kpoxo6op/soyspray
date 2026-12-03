# Native source service and independent recovery enrollment

The repository contains inert user-systemd units and a source job. Nothing installs or enables them. The proposed daily time is 20:17 UTC. Keep the current AWS job through a verified real recovery and an explicit retirement decision. Steady execution uses Python, OpenSSL, OpenSSH and systemd. It has no AI, API tokens for AI, online key generation or private-key distribution.

## Home route with one operator

Schema 2 is the homelab route. Boris can operate the source and perform the independent check himself on a surviving/offline computer. A separate registrar, third-party witness, paid service, online custodian and daily offsite connection are optional. The native daily job communicates only with the existing three LAN nodes. It sends ciphertext to the fixed Seagate receiver on node-0 and places a source-signed receipt beside that day's object.

**The external dependency is a previously known RSA recipient fingerprint with a working decrypt path after loss of platt and the cluster.** Confirm the public SHA-256 SPKI pin through an existing trusted record or direct secure exchange. On the independent computer demonstrate recovery of a fresh unpredictable challenge encrypted to that pin. Knowing the fingerprint, signing an SSH nonce on platt, and unwrapping the node seed on node-1/2 do not establish this. A single person can identify the controlled computer and confirm its response in person. Nothing in this procedure creates, copies or relocates a private key.

1. Use a public X.509 PEM certificate containing the already registered RSA public key for CMS. Trust is the securely supplied SPKI pin; a certificate authority is unnecessary. If the existing public record is raw RSA/SPKI only, the independent holder can provide a matching public self-signed certificate using that same key. Keep the key with its current holder. The implementation supports RSA keys of 2048 bits and above, OAEP-SHA256 and AES-256-GCM.
2. Run `challenge.py issue --cert recipient.crt --pin KNOWN_SPKI` with only public inputs. Decode the returned base64 to `challenge.cms`. Assemble the schema-2 enrollment using the fields below. Canonical JSON means UTF-8, sorted keys, compact separators and a final newline. Independently confirm the SHA-256 of that canonical enrollment with the offline operator.
3. On the independent host, run `challenge.py answer --enrollment enrollment.json --approved-enrollment-sha256 APPROVED_HASH --domain CHOSEN_DOMAIN --cms challenge.cms --cert recipient.crt --key EXISTING_DECRYPT_KEY`. It checks the pinned enrollment before decrypting and returns canonical `response.json` containing only the spent random challenge, bound enrollment digest and domain. The operator confirms that reply over the same secure channel. No additional signature identity is needed.
4. The operator records the public custody approval at `/etc/soyspray-recovery-inputs-home/custody-approval.json` beside the approved enrollment and response. It contains exactly `known_recipient_spki`, `enrollment_sha256`, `confirmed_response_sha256` and `off_cluster_confirmed: true`. The response hash is the SHA-256 of the confirmed canonical reply. The operator must supply these pins independently of the untrusted package being checked. Root ownership and removal of group/other write permissions on the config and its ancestry protect that decision from changes by the backup job. Withdrawal of the approval stops subsequent submissions. Re-enroll changed keys, scope or route.
5. Reuse an existing source signing identity that works with the source's unattended SSH agent. Its public file `source.pub` is pinned in the enrollment. Install the corresponding single public line with principal `soyspray-recovery-inputs` at the receiver’s root-controlled `/etc/soyspray-recovery-inputs-home/source-allowed-signers`, and keep its public verification copy offline. Only receipt signing happens on the source. Use the existing pinned LAN host keys, constrained backup receiver and reviewed source map.

| Schema-2 `enrollment.json` field | Content |
| --- | --- |
| `schema`, `receiver` | Integer 2 and `ubuntu@192.168.20.10` |
| `operator_domain`, `recipient_spki` | A local label for the independent executor and existing approved RSA SPKI fingerprint |
| `challenge_sha256`, `challenge_answer_sha256` | Both commitments returned by challenge issuance |
| `catalog_sha256` | Independently confirmed fingerprint of the complete legacy logical name set |
| `hashes` | SHA-256 of the exact bytes of `recipient.crt`, `source.pub`, `receiver-hosts` and `source-map.json` |

`source-map.json` explicitly binds the authorized legacy logical labels to their absolute regular-file paths. The service opens it after the receiver preflight and checks its pin and logical member set before opening any member. Keep the private map on the source. Changes in dynamic legacy inputs outside that explicit map must be reconciled by the owner. The fixed node config paths and two model ConfigMaps are also bound by the producer. The source and receiver need LAN connectivity and adequate space on Seagate. The 20% reserve, 512 MiB aggregate limit, 16 MiB daily limit and no-prune policy remain active.

Daily publication ends after the receiver validates the signature against the committed ciphertext, writes the read-only sidecar atomically, syncs the directory, and returns the exact signed packet to the source on readback. A retry can credit an identical signed day. Unsigned ciphertext, a signature mismatch, replacement or an unknown partial file stops the run. If the source journal holds the original signed receipt from an interrupted submission, manually present that exact packet to `attest DAY` to reconcile it. Re-signing a receiver-provided digest alone would lose origin evidence. Co-located evidence can detect altered data with an independently trusted signer but cannot prove the survival of a deleted object or receipt. The two files share the same physical disk.

For a later independent sample retrieve the signed packet via `attested DAY` and the corresponding ciphertext via `get DAY CIPHERTEXT_SHA256`. On the independent executor:

```sh
python3 verify.py --signed-receipt daily.signed.json --allowed-signers trusted_source_signers \
  --recipient-cert recipient.crt --recipient-key EXISTING_DECRYPT_KEY \
  --recipient-spki-sha256 KNOWN_SPKI --expected-catalog-sha256 APPROVED_CATALOG < daily.cms
```

That command verifies the source signature, decrypts with the independently retained key and checks every member against the enrolled set. Separately exercise the actual disaster recovery before approving AWS retirement. No source job, receiver or key is provisioned by this change. Once genuinely enrolled, the normal source path is the inert user service/timer described above.

## Optional schema 1 with an online metadata witness

The following alternate route is for operators who already use a registered signing authority and an independently reachable metadata witness. These are additional capabilities of schema 1 and are not prerequisites for the home route.

### Existing registry route

The bootstrap owner is the person responsible for the **existing independent recovery registry**. Identify that owner and registration before activating anything. The source checkout's Seagate provisioner takes an externally supplied operator public PEM and creates seed escrow paths on node-1/node-2. This does not establish custody of an independently registered CMS recipient or an independent signing authority. A challenge answered only on platt or on the cluster cannot qualify a recipient.

The bootstrap owner must provide a trust export, authenticated out of band and kept separately from source enrollment. The job reads its public mirror at `/etc/soyspray-recovery-trust/recipient.json`. It consumes these fields:

| Field | Required evidence |
| --- | --- |
| `registration_id`, `registered_at`, `active` | Existing registry identifier, UTC epoch seconds before this enrollment was issued, and active status |
| `operator_domain`, `operator_custody` | The independently identified executor/custodian and its exact assertion `independent-of-platt-and-cluster` |
| `recipient_spki` | SHA-256 hex of the DER RSA SubjectPublicKeyInfo from the existing certificate |
| `owner_key_sha256`, `registrar_key_sha256` | SHA-256 hex of the existing Ed25519 public identities as ASCII `ssh-ed25519 BASE64`, excluding comment and newline |

The off-cluster owner must actually be able to decrypt. The source signing agent and independent owner must have different keys. No private keys are installed by this package. A registry file fabricated from the new source bundle, a hostname, matching public keys or a cluster seed receipt cannot establish independence. An authority can revoke enrollment by deactivating the registry or withdrawing its public mirror.

### Signed enrollment and challenge

The immutable operator-controlled service config lives in `/etc/soyspray-recovery-inputs-home/`. Its files and directory ancestry must be root-owned and free from group/other write permission. Give the private source map only the read access the service needs.

1. On a trusted registrar executor, `challenge.py issue --cert EXISTING.crt --pin REGISTERED_SPKI` produces only a public base64 CMS envelope and SHA-256 commitments to that envelope and a freshly generated 32-byte challenge. Decode the envelope to `challenge.cms`. The command discards the unencrypted challenge and generates no keys. Preserve the original signed registration independently.
2. Build `enrollment.json` with exactly the fields below. Encode signed JSON as UTF-8, sorted keys, compact separators, and exactly one trailing newline. Sign the canonical bytes with the existing registrar Ed25519 identity in OpenSSH namespace `soyspray-recovery-inputs-enrollment-v1`, yielding `enrollment.sig`.
3. On the independently registered executor, use the trusted registrar public key, its expected domain and the existing recovery private key with `challenge.py answer --enrollment enrollment.json --cms challenge.cms --cert recipient.crt --key EXISTING_KEY --registrar TRUSTED_REGISTRAR.pub --signature enrollment.sig --domain REGISTERED_DOMAIN`. This verifies the registrar signature, challenge and recipient binding before decrypting. Its canonical output is `response.json`. Sign those bytes with the independent owner's existing Ed25519 identity in namespace `soyspray-recovery-inputs-possession-v1`, yielding `response.sig`. An OpenSSH agent can sign bytes on standard input with `ssh-keygen -Y sign -f EXISTING_PUBLIC_ID -n NAMESPACE`. The response exposes only the now-spent random challenge, bound enrollment hash and registered domain.
4. Deliver only public trust/challenge material to the source. Preserve verification trust anchors and the catalog pin outside the laptop and cluster. Expiry or a changed recipient, signer, source map, route or registration fails closed.

| Enrollment field | Value |
| --- | --- |
| `schema`, `registration_id` | Integer 1 and the existing registry identifier |
| `issued`, `expires` | UTC epoch seconds selected by the bootstrap owner |
| `operator_domain`, `recipient_spki` | Values from the independent trust registry |
| `receiver` | `ubuntu@192.168.20.10` |
| `witness_host` | Approved metadata-only witness DNS name or IPv4 address with a pinned SSH host key and registered independent ownership |
| `challenge_sha256`, `challenge_answer_sha256` | Public commitments from issuance |
| `catalog_sha256` | Independently enrolled full logical member-set fingerprint, as defined in the package README |
| `hashes` | Mapping of exactly `recipient.crt`, `owner.pub`, `source.pub`, `receiver-hosts`, `witness-hosts`, `source-map.json` to SHA-256 hex of each file's exact bytes |

`registrar.pub`, `owner.pub` and `source.pub` are existing public Ed25519 identities. The first two must match the pre-enrollment trust registry. `receiver-hosts` contains explicitly enrolled SSH host keys for the three fixed cluster inventory IPs used to read the twelve declared node configs. `witness-hosts` pins the separately approved metadata destination. Strict SSH disables mutable user routing configuration and global known-host fallback. Verify that the constrained service can use its existing agent, source files and host-key pins without interactive prompts.

The private `source-map.json` contains an explicitly approved map from existing legacy logical labels to exact absolute regular-file paths. Generate or review the map using the established source owner and inventory, without sharing its contents or paths externally. The job reads it only after verifying recipient custody and remote preflight, verifies its registered digest, and checks the complete set including the fixed node configs and both immutable model versions. It does not search for new identities/files. If the legacy dynamic inventory changes outside the explicit map, the owner must reconcile and re-enroll it; this artifact cannot certify that the legacy inventory is unchanged. The source reads both fixed model ConfigMaps through node-0. No data is staged on platt.

### Independent witness

The reference `witness.py` accepts only `get DAY` and `record DAY` under a restricted SSH forced command. Its principal is `soyspray-receipts`. The administrator must authorize that independent endpoint, pin the source public signing key in `/etc/soyspray-recovery-receipts/source.pub`, and own a separate receipt directory at `/var/lib/soyspray-recovery-receipts` with mode 0700 under the service identity. Install the reviewed Python helpers together in a trusted directory, then bind the forced command to the wrapper. Disable agent/port forwarding, PTY and general shell access for that identity. This is an optional future provisioning step, with no assumed machine, consent or contact. Witness records contain only date, ciphertext bytes, digest and detached signature. Repeating an identical receipt is safe; there is no overwrite or delete command.

Before opening the source map, the job validates registration, expiration, independent decryption response, source signing key, pinned receiver identity/20% reserve/512 MiB budget and availability of the metadata witness. If a signed daily receipt already matches the receiver it finishes without reopening the sources. If the receiver has committed an object but the witness has no matching receipt, the job stops. It never signs a ciphertext digest supplied solely by the receiver. For an interrupted witness save, reconcile the exact source-signed metadata from the source journal against receiver and witness. Publication and receipt storage finish under a 15-minute service deadline with no automatic destructive retry.

After real independent enrollment, separately provision the guarded receiver and witness, validate the checked-out source map, install pinned helpers into a root-owned deployment directory and test one authorized UTC day before enabling the user timer. Root-owned immutable source code and the existing user signing agent are prerequisites. A source host that is asleep cannot publish. Monitor systemd failures and verify completed signed days at the independent witness. The receiver eventually reaches its 512 MiB cap; preserving 30 daily points long term still needs a separately approved retirement policy. A successful native job cannot by itself prove an application restore or end AWS charges.
