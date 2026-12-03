# Vaultwarden local Longhorn restore proof

This operation qualifies one frozen point of the existing `vaultwarden/vaultwarden-data` PVC. The operator checks the bound UID, Longhorn source UID, healthy three-replica volume, enabled filesystem freeze, unchanged AWS target and one Ready Vaultwarden image mounting that claim. It selects an existing `critical-recent` snapshot at most thirty minutes old and pins its UID and capture time. It never mounts the production PVC.

Use the delivered checkout and normal inventory. Run serially with the other proof operations, using one new short run ID for each source point.

```bash
play=playbooks/operations/recovery/longhorn-home/vaultwarden.yml
args=(-i inventory/soycluster/hosts.yml -u ubuntu -b "$play" -e vaultwarden_home_run=first)
ansible-playbook "${args[@]}" -e vaultwarden_home_action=inspect
ansible-playbook "${args[@]}" -e vaultwarden_home_action=prove
ansible-playbook "${args[@]}" -e vaultwarden_home_action=cleanup
```

Inspect stages the public operator on node-0 and reads cluster state. Prove creates a dedicated deny-all namespace and two single-replica scratch claims, an exact full-copy clone and a separate restore of its completed native backup on `seagate-home`. It measures actual Longhorn scheduling headroom for 2 GiB and reserves room for one full 1 GiB transfer on the shared 16 GiB receiver, in addition to the Boys forecast and its existing reserve. Stop on a failed capacity gate. The source AWS target remains active.

Nonroot read-only pods compare the full clone and restore file trees, including file bytes, relative names, modes and ownership. Only the ext4 root `lost+found` is excluded. The verifier rejects other unsupported file types or unreadable subdirectories. The aggregate digest and source lineage are retained in the local backup's metadata. The maintained `apps/vaultwarden/check_restore.py::check_data` runs unchanged inside the restored volume. It checks SQLite integrity and foreign keys, encrypted records, attachment presence and sizes, and presence of the server signing key. At least one user and one encrypted record must exist. The stock source-image digest then serves `/alive` to a loopback-only probe in the same pod. The operation publishes counts and status; it does not export vault data, invoke Bitwarden login or attempt key recovery. Zero attachment records leaves attachment-file verification unexercised. Human unlock, item decryption and attachment decryption require a separate authorized drill.

Cleanup requires the completed archive and a successful app receipt, revalidates exact owned bindings and removes the two scratch claims, their helper pods and storage classes. Namespace, isolation policy, aggregate receipts and the backup remain. The same run ID with `vaultwarden_home_action=restore` can restore the original archive again after cleanup. On a replacement cluster, first re-enroll the receiver, load its dedicated Longhorn target credentials and allow Longhorn to import the backup metadata. Restore can reconstruct the source lineage from the completed local backup without querying the original PVC. The original source UID and archived image must still satisfy the code guard. Receiver enrollment, cluster reconstruction, restricted login and a timed full-site recovery are separate evidence gates.

A single successful proof measures one restore. This operation creates no recurring Vaultwarden writer or retention rule. It cannot establish a sustained RPO on its own.
