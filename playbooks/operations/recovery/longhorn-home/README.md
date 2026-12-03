# Native Longhorn Seagate restore pilot

Run from the repository root using its Ansible environment. The receiver must have provisioned the dedicated bucket `longhorn-home` and private node-0 writer record. The pilot creates or verifies immutable Secret `longhorn-system/longhorn-home-s3-v2` from this record, with PEM whitespace normalized for Longhorn admission. The Secret carries a bucket-scoped access key and secret, `AWS_ENDPOINTS=https://192.168.20.10:9444`, `AWS_CERT` with the PEM private CA, and `VIRTUAL_HOSTED_STYLE=false`. Preserve the receiver, CA, and credentials outside the cluster for disaster recovery. A target reporting available only demonstrates connectivity.

```bash
ansible-playbook -i inventory/soycluster/hosts.yml --user ubuntu --become \
  playbooks/operations/recovery/longhorn-home/pilot.yml \
  -e longhorn_home_run=first -e longhorn_home_action=inspect

ansible-playbook -i inventory/soycluster/hosts.yml --user ubuntu --become \
  playbooks/operations/recovery/longhorn-home/pilot.yml \
  -e longhorn_home_run=first
```

The pilot provisions a dedicated `seagate-home` BackupTarget and two isolated 1 GiB scratch claims. The seed pod syncs a run-specific marker to the first volume. Longhorn snapshots it and writes a native backup to the home bucket. The restore StorageClass uses that completed backup URL. A read-only verifier checks SHA-256 on the second volume. Success requires `verified-synthetic`, separate volume IDs and a native backup UID. The run ID supports retries. Reuse the same ID after an interrupted operation, and use a fresh ID to produce independent evidence on a later date.

The default target, AWS-backed production volume targets, backup groups and schedules remain under their existing owners. Each Longhorn v1.10 volume has one native backup target. This synthetic result is evidence for the receiver path only. Production cutover requires separate, recent application recovery points on the new store, isolated application-level restores, demonstrated cadence/retention and independent recovery credentials. Validate the production data against the native application recovery checks before retiring an AWS path.

To release only the disposable restore volume and verifier, repeat the playbook with the same ID and `-e longhorn_home_action=cleanup`. Cleanup checks ownership, the bound CSI identity and the completed local backup. It records the restored claim UID, then waits until the claim, its UID-derived PV and the Longhorn volume disappear. An interrupted cleanup resumes from this record. The canary writer and read-only verifier run as UID/GID 1000 with an explicit filesystem group. The seed, native backup, and target remain available for further recovery checks. A failed or inconsistent operation leaves evidence for inspection.
