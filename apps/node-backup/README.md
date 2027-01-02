# Node-local recovery backup

This package creates a daily Restic snapshot from the durable node-local paths
that were verified on `node-0`. The 03:00 Auckland CronJob is suspended. Its previous AWS history shares a
Restic repository with the independent recovery-input service. Keep that
service and its snapshots intact.

The backup runs on `node-0` and reads these paths through read-only host mounts:

- `/srv/media/jellyfin-data/data`
- `/srv/media/jellyfin-data/metadata`
- `/srv/media/jellyfin-data/plugins`
- `/srv/media/jellyfin-data/root`
- `/srv/media/downloads/books`

The original `data/jellyfin.db`, `jellyfin.db-wal`, and `jellyfin.db-shm` files
are never copied. The Python SQLite backup API writes a consistent shadow
`jellyfin/data/jellyfin.db` into the temporary backup tree. The script runs
`PRAGMA integrity_check`, records SHA-256 hashes, checks the Restic file list,
and writes `/work/reports/report.json`. A failed Restic command leaves a failed
report and returns a non-zero status.

The original retention rule kept 30 daily snapshots, grouped by host.
For the reduced AWS history, follow the [artwork retirement and restore
procedure](../../playbooks/operations/recovery/README.md#remove-jellyfin-artwork).

The backup does not include caches, transcodes, reproducible voice models,
large media trees, or broad host configuration such as `/etc`. The two unique
GI voice models use the separate encrypted recovery-input backup and its private
laptop model store. No additional durable node-local unit or configuration file
was proven for inclusion in this package.

The image uses the existing pinned Python 3.13 Alpine base. It installs the
Restic 0.18.1 Linux amd64 binary from the upstream release with a pinned
SHA-256 checksum. The image is run as root because the verified Jellyfin files
are root-owned. The container has no Kubernetes API token and has no writable
host mount.

## Credentials

The Secret `media/node-backup-credentials` must provide these keys to the
CronJob:

- `RESTIC_REPOSITORY`
- `RESTIC_PASSWORD`
- `AWS_ACCESS_KEY_ID`
- `AWS_SECRET_ACCESS_KEY`
- `AWS_REGION`

The script receives `RESTIC_PASSWORD_FILE` as a mounted file path. Do not put
password or access-key values in manifests, reports, test fixtures, or logs.

## Checks

Run the unit and local recovery tests from the repository root:

```text
python3 apps/node-backup/tests/test_backup.py
```

The tests use a concurrent SQLite writer and a temporary local Restic
repository. They verify the restored database integrity and the absence of the
original WAL and shared-memory files. The test is local only. It does not use
cluster mounts or upload to an off-cluster repository.

The dedicated workflow builds the image and runs these tests with the packaged
Python and Restic binaries. A main-branch run publishes the tested image;
deployment requires a separate digest promotion. Each snapshot includes a
content manifest with file hashes and the SQLite integrity result. Image changes require a separate tested digest promotion.

## Operations

Store the restricted `node/` identity in
`~/.config/soyspray/recovery/node-backup.vault.yml` as `node_backup_credentials`.
The bootstrap rejects credential mismatches and preserves an existing Secret.

Merge the pull request to deploy through Argo from `main`. Run
`apps/node-backup/run.yml` through the
standard Ansible inventory with `node_backup_run_id` and a private
`node_backup_evidence_dir`. It requires an inactive CronJob temporarily suspended through Git and removes
its temporary Job after saving the log.

Use `make restore-check APP=node-backup SNAPSHOT=ID` to check the S3 repository structure,
restore the snapshot in a private laptop directory, verify each file against its
saved hash, and check Jellyfin SQLite integrity and row counts. The command removes
restored files and retains a private report under `~/.local/state/soyspray/restores`.
This does not prove playback; check the existing Jellyfin playback command separately.

The first real restore verified 9,562 files, all saved hashes, and Jellyfin SQLite
integrity and row counts. Operator evidence is private. A successful backup log
and its snapshot ID must be retained with each manually accepted restore.

## Single-run home pilot

The `home-backup` entry point starts one Job from node-1 while the AWS
CronJob is enabled and idle. Provide a separately built and reviewed
digest of this package supporting `run(home_pilot=True)`. Older images
reject this call before backing up. The home path takes a SQLite shadow,
hashes the selected books and Jellyfin inputs, and verifies the saved tree.
It skips retention and pruning. It limits the source to 2560 MiB (2.5 GiB). The live scope on 3 December measured 2,251,179,171 bytes including directory entries. The job uses a 3 GiB scratch limit and
its temporary workspace to 3 GiB. Serialize the pilot with other backup
work. Kubernetes retires its Job after a day.

Use the separate node-0 TLS endpoint on port 9447, dedicated bucket
`node-backup-home-pilot`, prefix `node/`, and confirmed 8 GiB hard limit.
Provision a fresh Restic repository, restricted writer, and read/list-only
restore identity before running. In the existing `media` namespace the
`node-backup-home-writer` Secret must contain `AWS_ACCESS_KEY_ID`,
`AWS_SECRET_ACCESS_KEY`, `AWS_REGION`, `RESTIC_PASSWORD`, `HOME_CA_PEM`
and `RESTIC_REPOSITORY=s3:https://192.168.20.10:9447/node-backup-home-pilot/node`.
Writer access must allow Restic's normal lock management. Supply the trusted
CA's DER SHA-256 independently.

On node-1 install the maintained recovery venv, Restic and kubectl.
Provide `~/.config/soyspray/recovery/node-backup-home-reader.vault.yml`
with `ca_file`, `ca_sha256`, and `node_backup_home_credentials`.
This mapping holds the dedicated reader's two S3 keys, `AWS_REGION`,
`RESTIC_REPOSITORY` and `RESTIC_PASSWORD`. Keep maintenance idle for
the read-only `--no-lock` check. The exact snapshot is restored on node-1
with Restic verification, SHA-256/size comparisons and SQLite integrity.
Reserve 5 GiB on the independent executor.

```sh
export SOYSPRAY_RECOVERY_KUBECONFIG="$HOME/.kube/config"
export NODE_HOME_IMAGE NODE_HOME_CA_SHA256 RUN_ID
make -f apps/node-backup/Makefile home-backup
make restore-check APP=node-backup PROFILE=home-pilot SNAPSHOT="$snapshot_id"
```

The Jellyfin database, settings and books in this backup originate on the
same Seagate that receives the home copy. Keep AWS protection while this
is their only separate device. A passing local check proves the restored
format and content at that point. Seagate failure may remove both copies.

The fixed Kubernetes Job name serializes concurrent pilot submissions. The
run name is included in its attestation. A retry of that run may resume the
same Job. A different run waits until the previous Job expires.

On the provisioned node-1 root executor, `SOYSPRAY_SECONDARY_ESCROW=1`
selects `/etc/soyspray-seagate-escrow/node-backup-home-reader.json` with
the same key schema. Native files must be root-owned regular files with
mode 0600. The home reader accepts Restic on the executor's PATH.
