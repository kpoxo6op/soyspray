# Seagate pilot receiver

The address-specific listener uses systemd FreeBind so it can start before the node address appears. The existing storage verification remains a prerequisite; network access still requires the configured address. Updating the unit file alone does not change an already active socket.

This operation adds an independent S3 endpoint at `https://192.168.20.10:9443` on node-0. It uses a new, preallocated 16 GiB LUKS2 file in `/srv/media/.soyspray-seagate-pilot-v1/`. The current filesystem, media catalog, bind mounts, Kubernetes workloads and AWS schedules stay in service. The allocation requires another 20% of the parent filesystem to remain available. The check does not limit subsequent writes by existing media services.

SeaweedFS 4.56 is pinned to the published SHA-256 of the Linux amd64 archive. The download and digest verification run on node-0. A dedicated service account runs its POSIX data store inside the encrypted mount. systemd places the backend in a private network namespace and forwards only its TLS S3 port to the LAN. The public CA is specific to the pilot. [Upstream release](https://github.com/seaweedfs/seaweedfs/releases/tag/4.56)

## Provision

From the operator's Soyspray checkout, using the project's Ansible environment:

```sh
ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu -b \
  playbooks/operations/recovery/seagate/provision.yml \
  -e seagate_recovery_public_key=/absolute/path/to/recovery-public.pem \
  -e seagate_recovery_ssh_identity=/absolute/path/to/rsa-identity \
  -e seagate_expected_fs_uuid="$VERIFIED_SEAGATE_EXT4_UUID"
```

Supply the previously verified ext4 UUID and the RSA public part of an independently recoverable key in PEM SubjectPublicKeyInfo format. The playbook matches the PEM to the SSH public key and verifies a fresh, signed non-secret challenge. The signer may use its private key path or its public path with ssh-agent. Verify custody at the separate disaster-recovery destination. Keep the original RSA private key outside the cluster and available after loss of the laptop. An OpenSSH-format private key needs a compatible conversion on a protected recovery host before use with OpenSSL. Keep the original untouched. Use all three inventory nodes and do not pass `--diff`.

The playbook confirms the exact One Touch USB device, filesystem UUID, root mount and file ownership. It verifies that the two other nodes can independently decrypt their escrow envelopes before allocating space. It starts S3 privately and checks list access, sibling-prefix denials, reader write denial and anonymous denial before enabling the LAN socket. Run the provision command again to repeat these checks. Reboots open only a previously committed file. A missing published image or changed identity requires investigation. An explicitly repeated provision can finish an owned `.building` only after matching the LUKS key and UUID, the exact loop backing file and an idle mapper. A new filesystem is allowed only when two independent signature probes report empty. An existing matching pilot ext4 filesystem is reused. Ambiguous state is preserved.

Both pilot clients use path-style S3 and the `immich/` prefix in `soyspray-home-pilot`. The writer also has object write/delete and multipart access inside that prefix. Node-0 keeps the root-only writer material in `/etc/soyspray-seagate/immich-home-pilot.json`. Node-1 derives `/etc/soyspray-seagate-escrow/immich-home-reader.json` locally. Both JSON objects have `access_key`, `secret_key`, `restic_password` and `ca_cert`. Read them only in the authorized job bootstrap or isolated restore process, never in terminal output. Use Restic's read-only mode (`--no-lock`) for independent restores. Additional recovery systems require separate buckets and identities.

## Recovery and retirement

The encrypted operator envelope and its public-key fingerprint sit beside the image. Each of node-1 and node-2 separately keeps its root-only RSA private key and a matching base64-encoded OAEP envelope in `/etc/soyspray-seagate-escrow`. The operator envelope uses raw binary. All wrap the same 32-byte high-entropy seed using RSA OAEP with SHA-256. The helper derives the LUKS key with HMAC-SHA256(seed, ASCII `soyspray-seagate-v1/disk-key`). It derives the writer and reader credentials and the shared repository password using the separate labels in `receiver.py`. The design needs a surviving Seagate plus any verified unwrap key; the source media and the pilot share one physical device.

On a replacement Linux machine, mount the approved filesystem read-only first, validate its identity, and verify the retained image and escrow against the operator record. Decrypt the seed in a protected recovery environment and use the derived disk key with `cryptsetup open --readonly --key-file -` on the file. Mount the resulting ext4 filesystem with `ro,noload` for inspection. To serve objects from a damaged system, provide separate authorized scratch space for a working image or restore the verified read/write receiver on the replacement node. Start the pinned service on the recovered store before accessing Restic. A read-only inspection does not prove that the S3 engine or applications recover.

The pilot CA certificate expires after five years, the initial leaf after 825 days. Track renewal before expiry. If node-0 TLS material is lost, explicitly issue a new CA and leaf on the trusted recovery host, verify the new public CA independently, and update clients' trust. Never disable certificate verification. A surviving pilot cannot restore unrelated media files that were never backed up.

To pause only the pilot after operator approval, stop and disable the proxy socket and backend, stop the proxy service, and stop the storage unit. Before releasing the backing file, confirm its exact device mapping and that there are no open users of the pilot mount. Unmount only `/run/soyspray-seagate/data` and close only the verified `soyspray-seagate-pilot` mapper. Preserve the image and envelopes. Physical disk removal remains unsafe while the existing media workloads use the underlying Seagate.

## Checks

`PYTHONDONTWRITEBYTECODE=1 python3 -m unittest test_receiver.py` runs scoped policy, key derivation and mount guard checks from this directory. The private and LAN checks use the node's curl to sign the default HTTPS authority and connect directly to TCP 9443, preserving IP certificate validation on curl 7.81. A denial must contain the S3 error code `AccessDenied`. Production clients use the full endpoint including its port. A separate seeded Restic restore from node-1 is required to qualify the receiver.
