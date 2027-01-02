# Immich offsite backup

This Argo application retains the suspended database and original-file backup.
The AWS and home schedules are both off. A successful historical Job does
not prove that its data still exists. Restoring the manifest alone cannot
recover retired backups.
The runtime scripts and recovery code live in `apps/immich-offsite-backup/manifests/runtime/` and
`apps/immich/recovery/`; this directory owns the native Application package and
its service account.

Use `make check APP=immich-offsite-backup` for the paired-backup manifest
checks and `make diff APP=immich-offsite-backup` for a read-only live
comparison. Use `make restore-check APP=immich` for the maintained isolated
database and media restore. Merge changes to `main` for Argo delivery.

The template references the private writer Secret and S3 repository. Restic
owns retention. Preserve the database identity, archive identity, schedule,
credentials, and `immich-library` claim. A completed upload is not restore
proof; only the private restore-candidate and isolated restore evidence count.

## Parallel home pilot

When enabled, `immich/immich-paired-backup-home` runs at minutes 07 and 37 UTC. Its template
uses the production image digests and read-only library mount. PostgreSQL
sessions default to read-only and verify the database, role and SELECT access
before the paired dump. The Restic container uses only the home writer,
password and pinned CA. Its destination is
`s3:https://192.168.20.10:9443/soyspray-home-pilot/immich` (`us-east-1`).

Provision the home receiver first, including its prefix-restricted writer
and a certificate valid for the receiver IP. On node-0 the receiver owns the
root-only regular file `/etc/soyspray-seagate/immich-home-pilot.json` with
string fields `access_key`, `secret_key`, `restic_password` and `ca_cert`
(PEM). Keep the independent recovery key accessible outside the node.
For a new receiver, deliver the home schedule suspended and wait for Argo before bootstrapping it:

```sh
ansible-playbook -i inventory/soycluster/hosts.yml \
  apps/immich-offsite-backup/manifests/home-pilot/run.yml \
  -e immich_home_run_id=pilot-01
```

This creates or matches the immutable `immich/immich-home-pilot` Secret on
node-0. The prepare Job verifies the restricted HTTPS prefix and opens the
repository with the supplied password. A missing repository can be initialized
only in an empty prefix. A failed check stops the operation. The first backup
Job follows the paired dump, original-file verification and snapshot tagging
path. Jobs and logs stay in Kubernetes for 24 hours. Reuse the run identifier
to resume an interrupted wait during that window. Investigate a failed Job
before retrying. The Secret helper supports Ansible check mode after the
suspended CronJob has synced.

After a successful first point and an isolated home-only restore, promote
`spec.suspend: false` in `manifests/home-pilot/paired-pilot.yaml` through Git
to start the independent schedule at minutes 07 and 37 UTC. Check completed
Jobs and restore-candidate age at the home destination. To pause, promote
`suspend: true` there. An in-flight Job may finish. Neither operation enables the AWS schedule.

The first home point was verified on 2026-12-03 by closing and reopening the encrypted receiver and running the isolated application restore from an independent node. Recheck the receiver before enabling any scheduled writes.
