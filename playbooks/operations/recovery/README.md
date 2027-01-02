# Recovery operations

Use these operations before changing ownership of durable applications. Keep
the existing backup stores until the replacement has passed a real restore.

## Current coverage

AWS stores the small Longhorn backups, the CouchDB export and the encrypted
recovery inputs. The paired Immich job and both production PostgreSQL backup
schedules are suspended. Both production WAL writers are disabled. Do not
assume the old archives or a replacement home backup are available. Historical
migration checks below describe how to qualify a replacement if one is wanted.

## Retire discontinued S3 archives

Use this one-time operation only for approved permanent loss of the production
Immich and Authentik archive history. The home recovery procedures below do
not establish that another copy exists. A completed Kubernetes Backup record
cannot restore an object that has been removed.

Check application reads, SQL replication and unchanged volume identities.
Hold the maintenance lock. Use the operator SDK profile described below,
an absolute Python path with boto3 supporting conditional deletes, and
the production kubectl context. From the delivered revision run

```sh
ansible-playbook -i inventory/soycluster/hosts.yml --user ubuntu --become --become-user=root \
  playbooks/operations/recovery/retire-bulk-s3.yml \
  -e retirement_python="$sdk_python" --check
```

The play runs locally without privilege escalation. It checks the stopped
writers, application health, S3 ownership, destination, versioning, pending
uploads and 30 minutes of inactivity. Review the byte count, version and
marker counts, and each prefix. Only the old database and media archives
and the paired repository's snapshots, indexes and packs are in scope.
Its config and keys remain. No other recovery path is selected.

Replace `--check` with `-e retire_sha256="$reviewed_sha256"` to apply the
same inventory. Deletion is permanent and batches are not atomic. On any
failure, inspect the remaining versions before reviewing a fresh preview.
Verify an empty preview, small backup recovery and application reads after
execution. Do not resume a writer against a retired history.

## Remove Jellyfin artwork

The AWS node writer is suspended. Its old snapshots share a repository with
active recovery inputs. Never delete individual S3 objects from this store.
Use the existing operator Vault, Restic 0.18.1 and maintenance lock away
from the daily recovery-input run. With the standard inventory and privilege
options, run `playbooks/operations/recovery/retire-artwork.yml --check`.
Review the 30 sources and protected snapshot count. Replace `--check` with
`-e artwork_step=stage -e artwork_review="$digest"`. This creates compact
snapshots while retaining every original. Review the new digest and counts.

Use `-e artwork_step=retire -e artwork_review="$staged_digest"` only for
permanent loss of the artwork. This compares each pair, restores and verifies
the latest compact snapshot, forgets the exact superseded IDs and prunes
unreferenced data through Restic. Recheck the repository and the independent
recovery-input restore. Stop on any discrepancy. Before retirement the
originals remain usable. After removal the omitted artwork cannot be recovered
from this store.

The compact snapshots have both `node-local` and `rewrite` tags. The original
checksum manifest still lists the omitted images. Use
`soyspray-venv/bin/python apps/node-backup/restore.py --snapshot "$full_id" --without-artwork`
to verify the remainder, including books, settings and the SQLite database.
The default and home restore checks still require all files.

## Recover from the Seagate on node-0

The local destination shares the existing One Touch mounted at `/srv/media`.
Each enrolled S3 service uses a separate size-limited LUKS image inside that
filesystem. The directory also contains live media. Preserve the filesystem
and all existing contents. Node-1 runs the independent readers. The ordinary
schedulers use Kubernetes and systemd and can operate while platt is off.

| Source | Operating procedure | Evidence required before retiring its AWS route |
| --- | --- | --- |
| Immich database dump and originals | [Paired freshness and drills](home-feed/README.md) | Seven days of observed scheduled points strictly less than one hour old, plus a local-only app API read of a checksum-matched restored original |
| Boys, Vaultwarden and Obsidian Longhorn volumes | [Boys](longhorn-home/boys/README.md), [independent capture](longhorn-home/source-snapshots/README.md), [Vaultwarden](longhorn-home/vaultwarden/README.md) | Proof for each application, consistent database and files, independent source capture, weekly history and bounded growth; the daily Couch export has a different cadence |
| Twelve durable-small volumes | [Per-volume native drill](longhorn-home/durable/README.md) | An identified source point, successful independent restore, application acceptance and the required history for **each** claim |
| Immich PostgreSQL and Authentik PostgreSQL | [Per-database base backup, WAL and PITR](cnpg-home/README.md) | Isolated SQL recovery at a post-base target and at the oldest required edge, 60 days for Immich and 30 days for Authentik |
| Obsidian CouchDB logical export | [Scheduled export and audit](secondary-steady/README.md) | Independent restored CouchDB serves the checked binary, with a daily receipt and monitored history |
| Node-local Books and Jellyfin | [Scheduled Restic backup and audit](secondary-steady/README.md) | Restored files, links and SQLite checks plus a surviving copy on a different physical medium for loss of the source Seagate |
| Recovery configuration and secrets | [Encrypted input recovery](recovery-inputs-home/README.md) | Catalog agreement and real decryption using the enrolled independent recovery key after loss of the laptop and cluster |

Use the [receiver restart and unlock procedure](seagate/README.md) and
[per-service recovery instructions](native-home/README.md) if node-0 is lost.
Attach the surviving Seagate to a trusted Linux recovery host, identify the
existing outer filesystem, use the escrow envelope and matching key to unlock
the correct inner image, and rebuild only the selected reader service. Start
with read-only mounts to preserve the only surviving source. A restored
filesystem or successful S3 read is intermediate evidence. Complete the
application check in an isolated environment with AWS unavailable. The cluster
bootstrap, keys, certificates and application configuration must also survive.
Losing the house or this disk can remove all home copies. Full-site and
blank-host recovery times require their own measured exercises.

For any planned AWS cutover, record the last healthy AWS point and the first
independently proven local point, preserve the existing reader and document how
to re-enable the original writer. Change one writer only after its gates pass.
If the first subsequent scheduled local point or independent read fails,
halt the cutover and restore that writer from the retained configuration. A
stop-writing change preserves previously stored objects and versioned history.
Observe the following days of S3 Usage Reports by bucket and operation, and
the following bill, before recording savings. No unattended job retires an
AWS route, deletes old objects, or enables paid fallback.

## Recovery checkpoint on 10 December 2026

At 05:10 UTC, the 15 production volumes assigned to the Longhorn AWS recovery target retained that assignment. No writer qualified for retirement. The Kubernetes API showed two Ready nodes and no node-0. Both production PostgreSQL clusters had two of three instances ready. The separate home PostgreSQL clusters reported plugin errors and both home ScheduledBackups were suspended. CNPG recorded hibernation on 7 December at 01:30:07 for Immich and 01:31:08 for Authentik.

| Writer | Latest verified evidence (UTC) | Home recovery gate |
| --- | --- | --- |
| Immich paired Restic to AWS | The 05:00 Job completed at 05:01:08. Its dump and Restic containers exited 0. The same `restore-candidate` snapshot listed the DB dump directory and all three original-content roots. | Last scheduled home success was 7 December 01:07:13, over 76 hours old. The independent node-1 status recorded a failed attempt at 7 December 04:35:19 and last success at 3 December 02:11:51. Require a new scheduled pair, a checksum-matched original served by the isolated restored app, then seven days of qualifying feed. |
| Longhorn critical to AWS | Obsidian, Boys and Vaultwarden completed at 05:00:09, 05:00:25 and 05:00:40 respectively. The daily Job also succeeded on 9 December at 14:15:50. | Boys' native seven-day verdict was false with 125 independent points and a gap over one hour. The latest home source leases for Vaultwarden and Obsidian dated to 6 December 19:36 and 7 December 01:02. Require each application's own continuous feed and independent restore. |
| Longhorn durable-small to AWS | The 9 December Job completed at 15:47:20. Individual latest points dated to 9 December for BookLore MariaDB, Dispatcharr, Home Assistant, MQTT, Redis and Zigbee2MQTT. BookLore config/data, Jellyfin config, LazyLibrarian books/config and qBittorrent config last completed on 6 December. | Check each volume's source timestamp, local history and application drill. A successful daily Job covers only volumes it actually backed up. The latest home source leases for these workloads dated to 5–6 December. |
| Authentik and Immich PostgreSQL to AWS | Their scheduled bases completed at 03:30:14 and 04:47:09. At inspection their production primaries reported most recent archive successes at 05:05:01 and 03:39:44 respectively. | Latest completed home bases in Kubernetes dated to 6 December at 12:45:24 and 09:47:17. Read the source-specific archived-through-WAL and isolated SQL receipts. The required windows are 30 and 60 days respectively. |
| Obsidian daily offsite export and node-local backup | Obsidian's offsite Job completed on 9 December at 23:55:11. The separate node-backup CronJob was suspended, last success 6 December at 14:03:20. | The independent node and Obsidian daily verification records ended on 6 December. Pending records for 7–10 December do not certify data. Books and Jellyfin still require a copy on a different physical medium. Independently held bootstrap and recovery keys are also required. |

The independent reader on node-1 validated the registered CA and endpoint IP on the Immich and Authentik receiver ports. The operator SSH endpoint refused a connection, so the current Seagate device, outer mount and LUKS backing identity could not be verified. Before resuming a writer, use the [receiver checks](seagate/README.md), verify the exact backing file and mount, capacity and endpoint, then observe its first **scheduled** success and independently restore it. The four parked media deployments remain at zero replicas. Coordinate physical or filesystem intervention with their operator.

The home paired writer and both Immich status Jobs were suspended. Both home stale-alert rules suppress themselves during that suspension. The AWS stale rule reads the AWS CronJob's own last-success metric with a 36-hour threshold and a 15-minute hold. Inspect the Job and snapshot directly for the stricter recovery objective. The external Alertmanager watchdog measures alert delivery.

For Authentik on **9 January 2027 at 11:15 UTC**, read the native weekly drill result on node-0. The same procedure reads Immich's Sunday drill with `immich` substituted for `authentik`.

```sh
sudo journalctl --utc -u soyspray-cnpg-drill@authentik.service \
  --since '2027-01-09 11:10 UTC' --until '2027-01-09 12:05 UTC'
sudo jq '{sample_time,base,target_lsn,target_date,tested_days,seconds}' \
  /var/lib/soyspray-cnpg-home/authentik-historical.json
sudo jq '{phase,last_ready,last_rpo_breach,rpo_observed_since,closed_wal}' \
  /var/lib/soyspray-cnpg-home/authentik-continuous.json
```

Match the receipt time to the run, verify successful completion and the recovered SQL target, and require the full tested depth plus continuous recovery evidence. On 10 December the private 5/6 December drill receipts on node-0 were inaccessible. On 4 December at 09:27:05 UTC, the [isolated Authentik PITR](https://github.com/kpoxo6op/soyspray/pull/827) recovered a post-base application row from scheduled base `20261204T091700` at `76/F609D4E8` in 57.8 seconds. The owner separately confirmed Argo CD login. The archive interruption leaves the next qualifying date open until the native recorder establishes a new continuous start. Preserve the existing AWS history. The last verified daily S3 export ended on 30 November and excludes 1–10 December. For the 4 December poller change, the matching full UTC weeks are 27 November–3 December and 5–11 December. Neither complete week has been verified. Writer retirement has no cutover date. Measure requests separately from residual object storage and GST.

## Read native backup state

```sh
kubectl -n longhorn-system get volumes.longhorn.io,backups.longhorn.io,backuptargets.longhorn.io
kubectl get clusters.postgresql.cnpg.io,backups.postgresql.cnpg.io,scheduledbackups.postgresql.cnpg.io -A
```

Use the Longhorn and CNPG custom resources and UIs to inspect completion,
recovery-point time, errors, targets, and schedules. Longhorn age starts at the
snapshot time. A CNPG base backup does not establish the latest recoverable WAL
point. A configured schedule and an available target do not prove a completed
backup or successful restore.

Prometheus keeps `CriticalBackupGettingOld`, `CNPGBackupStale`,
`SoysprayBackupToolFailure`, and `SoysprayDatabaseBackupFailure`. These use
native cluster observations; no production scrape depends on the laptop.
Private isolated restore reports remain under `~/.local/state/soyspray/restores/`.
Read each app's report with its recorded identities, tested image, data checks,
and cleanup result; missing or stale evidence is unknown.

## Create the S3 store

`provision-s3.yml` creates one private S3 bucket and one IAM user. The user can
manage only its selected prefix (`longhorn/` by default). The bucket has no versioning, archive rule,
or expiry rule. Longhorn owns backup retention. The operation rejects an
existing bucket with versioning or lifecycle rules and never rotates a key.

Run from an authenticated AWS operator session. AWS CloudShell can supply this
session without creating an administrator access key. Prepare its tools:

```bash
python3 -m venv recovery-venv
source recovery-venv/bin/activate
python -m pip install ansible-core==2.18.18 boto3==1.43.62
```

On the laptop, AWS CLI v2 can use the existing console session with temporary
credentials. Keep this operator session separate from backup credentials:

```sh
aws login --profile soyspray-operator --region ap-southeast-2
aws configure set region ap-southeast-2 --profile soyspray-operator
aws configure set credential_process 'aws configure export-credentials --profile soyspray-operator' --profile soyspray-operator-sdk
aws configure set region ap-southeast-2 --profile soyspray-operator-sdk
export AWS_PROFILE=soyspray-operator-sdk
aws sts get-caller-identity
```

Use the SDK profile for Ansible. It invokes the installed CLI to obtain temporary
credentials. Backup workloads use only the dedicated encrypted export. The
operator session can expire without stopping backups.

Install the collection listed in `requirements.yml` as shown below. An initial
`--check` run verifies the account and recipient but skips bucket creation and
the policy for a new user. Run check mode again after bootstrap to inspect
the existing resources.

On the laptop, create an RSA transfer key in a private directory outside Git:

```bash
umask 077
mkdir -p ~/.config/soyspray/recovery
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:4096 \
  -out ~/.config/soyspray/recovery/transfer.key
openssl pkey -in ~/.config/soyspray/recovery/transfer.key -pubout \
  -out ~/.config/soyspray/recovery/transfer.pub
```

Copy only `transfer.pub` to the AWS operator environment. Push and check the
branch, then run its playbook there:

```bash
ansible-galaxy collection install -r playbooks/operations/recovery/requirements.yml
ansible-playbook playbooks/operations/recovery/provision-s3.yml \
  -e recovery_account=<verified-account-id> \
  -e recovery_public_key=<path-to-transfer.pub> \
  -e recovery_sealed_credentials=<private-directory>/longhorn-credentials.rsa
```

Copy the encrypted `.rsa` file back to the laptop. Keep the transfer private
key outside the cluster. The export contains only the dedicated Longhorn key.
Do not print decrypted credentials or put them in Git. Keep runtime inputs in
Ansible Vault before installing them in Kubernetes. Keep the Vault password
outside the cluster and retain a separate recovery copy.

A retry uses the existing key and encrypted export. If key creation succeeded
but export failed, the operation stops. Inspect that incomplete bootstrap;
do not replace a key that a running backup may already use.

For Immich, pass `-e @apps/immich-offsite-backup/manifests/runtime/store.yml` and a separate
`recovery_sealed_credentials` path to the same operation. This creates an identity
limited to `immich/` in the recovery bucket. It does not change Longhorn's policy
or the historical archive buckets. Decrypt its export directly into Ansible Vault
with the existing private recovery key. Verify allowed object read/write/delete
and rejected access outside the prefix before deploying a backup workload.

## Check and rollback

Run `ansible-lint` and the playbook syntax check, then `make check`. After the
first apply, repeat the operation and check that it makes no changes. Verify
the bucket settings and test the dedicated identity before adding schedules.

This bootstrap does not change an existing backup bucket, workload, claim, or
backup schedule. To stop later backups, pause their schedules. Retain the
bucket and credentials until a deliberate retirement operation is approved.
Never remove a backup store as a rollback of application code.

## Enable durable volume backups

Keep these inputs in an Ansible Vault file outside Git:

```yaml
recovery_account: '<verified-account-id>'
recovery_region: ap-southeast-2
recovery_bucket: 'soyspray-recovery-au2-<verified-account-id>'
longhorn_s3_credentials:
  AWS_ACCESS_KEY_ID: '<dedicated-key-id>'
  AWS_SECRET_ACCESS_KEY: '<dedicated-secret-key>'
```

`configure-longhorn.yml` resolves the existing Obsidian, Vaultwarden, and Boys
claims and the active small-volume claims listed in the playbook by namespace
and name. It checks the PVC UID and PV CSI binding. It requires healthy, attached Longhorn volumes
with three replicas. It enables filesystem freezing for these volumes and
assigns each claim to its explicit `critical` or `durable-small` group. It keeps their names, claims,
data, and application ownership.

The playbook also reconciles freeze and group settings for a claim already
promoted to `seagate-home`. Record its exact PVC UID (`claim_uid`) and
Longhorn Volume UID (`volume_uid`) under the app's name in
`recovery_home_owners` as part of its separately reviewed one-source
cutover. The register starts empty. Missing registration, a changed UID
or a target that disagrees with registration stops reconciliation before a
volume write. The common playbook cannot promote a source to Seagate or
move a registered source back to AWS.

Push the branch and run `make check`. Use the standard inventory and privilege
settings for check mode, then omit `--check` to apply:

```bash
source soyspray-venv/bin/activate
ansible-playbook -i inventory/soycluster/hosts.yml \
  --become --become-user=root --user ubuntu \
  playbooks/operations/recovery/configure-longhorn.yml \
  -e @"${HOME}/.config/soyspray/recovery/longhorn.vault.yml" \
  --vault-password-file ~/.config/soyspray/recovery/vault-password --check
```

Longhorn makes frequent frozen snapshots locally and backs up selected
small volumes to S3 less often. Deleting a remote recovery point can list
the entire volume's block tree, even if the snapshot changed very little.

| Group | Local source | S3 upload (UTC) |
| --- | --- | --- |
| Vaultwarden, Boys and Obsidian | `critical-recent` every 30 minutes, two snapshots | `critical-daily` at 14:15, 30 backups |
| Small durable volumes | `durable-small-daily` at 15:45, two snapshots | `durable-small-weekly` Saturday at 16:45, four backups |

The second group covers small application configuration, Redis, the BookLore
database and books. Detached volumes can miss runs. Check the actual backup
time on each active claim. Local snapshots share the production disks. The
daily and weekly uploads set the offsite recovery intervals.

Both cloud jobs use `backup-force-create`. Keep
`auto-cleanup-recurring-job-backup-snapshot` enabled. Old S3 histories
belonging to the former schedules remain in place and incur storage costs.
The AWS target polls every 12 hours for external changes. Longhorn requests
a per-volume update when it finishes an upload. Other targets keep their
own intervals.

To update an existing deployment, check all three critical backups, available
snapshot slots and current volume identities first. From the merged revision,
under the maintenance lock, run the standard inventory and privilege options
with `playbooks/operations/recovery/longhorn-schedules.yml --check`. Once the
weekly job and revised alerts have been reviewed, replace `--check` with
`-e apply_schedules=true`. The operation checks for idle jobs, installs the
weekly policy, switches the two frequent sources to snapshots and slows
the AWS poller. It leaves the daily critical uploader, volumes, credentials
and home target unchanged. Rerun to verify no changes. Inspect each next
scheduled point and the alert rules separately. If rollback is needed,
restore the previous policies and discovery interval through a reviewed
change. Keep all backup data and use an explicit point for any coverage gap.

No job uses the default group. Database operator volumes, the Immich library,
monitoring data, the retired Jellyfin claim, and node-local media are not selected.
The Speech-to-Phrase and Piper volumes contain downloaded models and generated
training output. Home Assistant stores the source configuration. Unique GI model
and node-local file recovery need separate coverage; this policy does not prove it.

Run the native weekly uploader once after bootstrap to establish initial coverage. Give
each deliberate run a new identifier; retries inspect the same Job:

```bash
ansible-playbook -i inventory/soycluster/hosts.yml \
  --become --become-user=root --user ubuntu \
  playbooks/operations/recovery/backup-daily-now.yml \
  -e recovery_backup_id=initial-small-1
```

This uses Longhorn's generated CronJob template and its native retention policy.
The historical command name now selects the weekly uploader. Its CronJob owner UID must match that policy. A retry must match
the original template and identity. The completed Job expires after one day;
Longhorn retains backup records and S3 objects under its own policy. Verify a
completed backup for every selected claim in native Longhorn Backup records.
Restore each database and verify its integrity before accepting recovery coverage.


Check the actual backup results:

```bash
kubectl -n longhorn-system get backuptarget critical-s3
kubectl -n longhorn-system get recurringjobs critical-recent critical-daily
kubectl -n longhorn-system get backups
kubectl -n longhorn-system get jobs
```

Local capture and remote upload have separate schedules. A schedule alone is not
recovery evidence. Require a completed backup for each volume, then perform an
isolated restore. SQLite databases and their WAL files must be restored
together and pass an integrity check. Measure the recovery point and elapsed
restore time. The critical S3 age alert fires after 25 hours plus a five-minute hold.
The offsite recovery target is under 26 hours. A local snapshot does not meet it.

Before a data migration, also export the runtime secrets and configuration
needed to use restored data into encrypted off-cluster inputs. A volume
backup does not preserve a Boys session signing key or CouchDB credentials
stored in a Kubernetes Secret.

## Create a recovery point now

Use `backup-now.yml` before a migration or restore exercise. It uses native
Longhorn Snapshot and Backup resources. The identifier makes a retry refer to
the same recovery point. Its retention belongs to `critical-daily`.

```bash
source soyspray-venv/bin/activate
ansible-playbook -i inventory/soycluster/hosts.yml \
  --become --become-user=root --user ubuntu \
  playbooks/operations/recovery/backup-now.yml \
  -e recovery_app=boys -e recovery_backup_id=before-migration-1
```

Use `obsidian` or `vaultwarden` for the other critical apps. Choose a new
identifier for a new recovery point. A retry stops on an unhealthy volume or
failed backup. The operation waits for a completed upload; a snapshot alone
does not count as an offsite backup.

## Preserve runtime inputs

`export-runtime.yml` reads the named Boys, Vaultwarden agent, and CouchDB
runtime resources. It encrypts them directly into an off-cluster Ansible Vault
archive. It does not write a plaintext export. Use an absolute archive path
outside this repository and a private Vault password file with mode `0600`.

```bash
source soyspray-venv/bin/activate
ansible-playbook -i inventory/soycluster/hosts.yml \
  --become --become-user=root --user ubuntu \
  playbooks/operations/recovery/export-runtime.yml \
  -e recovery_runtime_archive="${HOME}/.config/soyspray/recovery/runtime-20260905.vault.yml" \
  -e recovery_vault_password_file="${HOME}/.config/soyspray/recovery/vault-password"
```

A retry retains the existing archive. Use a new filename after a deliberate
credential or runtime configuration change. Keep a separate recovery copy of
the archive and its key. The archive includes the Boys session key and crew
PIN, CouchDB credentials and configuration, and the restricted Vaultwarden
agent login. It does not contain the human vault's master password.

The archive stores the original Kubernetes objects as reference inputs.
Restore only the required data and configuration fields into reviewed
manifests. Do not apply archived UIDs, resource versions, or owner references.
An encrypted runtime archive complements the volume backups; it does not
prove that the application can be restored.

## Inspect an isolated volume restore

For Boys, `make restore-check APP=boys` runs the full isolated workflow and data
checks with automatic guarded cleanup. See the [app guide](../../../apps/boys#run-an-isolated-restore)
for encrypted inputs, report paths, and evidence limits. The operations below
remain available for deliberate inspection. Automated callers can supply
`recovery_expected_claim_uid` and `recovery_expected_backup_uid` to bind the
restore to prior observations. Cleanup also checks the supplied backup UID.

`restore-volume.yml` restores one completed critical backup into a new
Longhorn claim. Normal drills can compare the source claim. Independent drills
instead take a saved source volume identity and named backup, so they do not
read the production application namespace. The
scratch namespace denies ingress and egress. Its inspection container has no
service-account token, host mounts, or public endpoint. The container uses a
pinned Python image and stops after four hours. The disposable volume has one
replica and no selected backup jobs.

Push the branch and run `make check`. Select an actual completed backup name:

```bash
source soyspray-venv/bin/activate
ansible-playbook -i inventory/soycluster/hosts.yml \
  --become --become-user=root --user ubuntu \
  playbooks/operations/recovery/restore-volume.yml \
  -e recovery_app=boys -e recovery_check_id=initial-20260905 \
  -e recovery_backup_name=backup-initial-20260905-boys
```

Use `vaultwarden` or `obsidian` and that app's backup name for the other
critical volumes. A retry reuses the same scratch claim. Use a new check ID
for a fresh restore. The operation rejects an existing namespace or storage
class with different ownership or backup identity. Check mode validates the
source and proposed storage resources; it does not mount data.

The operation waits for Longhorn restore completion before mounting data. It
stops on a reported scheduling failure or faulted volume. Physical free space
does not guarantee scheduling capacity: inspect Longhorn disk reservations
and scheduled volume sizes. Record the failure and clean up that scratch
workspace before retrying.

Copy the restored directory to a private location outside Git for application
checks. The Boys inspector uses UID 1000, the same user as the application,
so it can read private pre-migration backup files without extra capabilities.
If a check used an older inspector, clean up that scratch workspace and use a
new check identifier. The inspection container does not run the app, so the copy includes
the SQLite database and any WAL files without concurrent app writes:

```bash
install -d -m 700 ~/.local/state/soyspray/restores/boys-initial-20260905
kubectl -n restore-boys-initial-20260905 cp --retries=3 inspect:/data \
  ~/.local/state/soyspray/restores/boys-initial-20260905/data
```

Use SQLite's backup API on the copied database before test writes. Require
`PRAGMA integrity_check` to return `ok`. Verify the existing Boys identities,
PIN hashes, sessions, dates, and events against the restored data. Start the
same app version with the archived runtime inputs, using only a loopback
endpoint. Verify the restricted Vaultwarden identity can decrypt a record.
For the stock Vaultwarden and CouchDB servers, use `start-restored-app.yml`
after copying the untouched restore. It uses the same pinned image versions
as the current deployments. It retains network isolation and mounts only the
scratch claim. CouchDB needs the encrypted runtime archive:

```bash
ansible-playbook -i inventory/soycluster/hosts.yml \
  --become --become-user=root --user ubuntu \
  playbooks/operations/recovery/start-restored-app.yml \
  -e recovery_app=obsidian -e recovery_check_id=initial-20260905 \
  -e recovery_couchdb_image=OBSERVED_PINNED_COUCHDB_IMAGE \
  -e @"${HOME}/.config/soyspray/recovery/runtime-20260905.vault.yml" \
  --vault-password-file ~/.config/soyspray/recovery/vault-password
kubectl -n restore-obsidian-initial-20260905 port-forward pod/app 15985:5984
```

For Vaultwarden, create a temporary RSA certificate outside Git. The current
Bitwarden CLI requires HTTPS. This certificate is for the isolated loopback
test and is not added to the system trust store:

```bash
restore_tls_dir="${HOME}/.local/state/soyspray/restores/vault-tls"
install -d -m 700 "$restore_tls_dir"
umask 077
openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj /CN=localhost \
  -addext 'subjectAltName=DNS:localhost,IP:127.0.0.1' \
  -addext 'basicConstraints=critical,CA:TRUE' \
  -addext 'keyUsage=critical,digitalSignature,keyEncipherment,keyCertSign' \
  -keyout "$restore_tls_dir/key.pem" -out "$restore_tls_dir/cert.pem"
```

Select `recovery_app=vaultwarden`, pass
`-e recovery_tls_directory="$restore_tls_dir"` and
`-e recovery_vaultwarden_image=PINNED_STOCK_IMAGE` to `start-restored-app.yml`, and
forward `18443:8443`. Point the separate test CLI data directory at
`https://localhost:18443`. Set `NODE_EXTRA_CA_CERTS="$restore_tls_dir/cert.pem"`
only for that CLI process. TLS uses Vaultwarden's native `ROCKET_TLS` setting.
Keep certificate verification enabled.

Use a separate Bitwarden CLI data directory for the test login. Read real
notes, attachment chunks, and vault records. Keep private data out
of logs, screenshots, and Git. Record the backup recovery point, restore
duration, results, and any unknown checks outside the repository.

The volume restore alone is not acceptance evidence. Do not move stateful
ownership until application checks pass. Keep production claims, credentials,
and offsite backups during this operation.

To stop a scratch server before copying its files or changing its pod
configuration, run `stop-restored-app.yml` with the same app and check ID. It
deletes only that verified app pod and retains the inspector and restored
claim. A failed or interrupted file copy is not a recovery candidate. Retry
the copy after the app stops, and check the complete result before using it.

After saving the results, remove only that disposable workspace:

```bash
ansible-playbook -i inventory/soycluster/hosts.yml \
  --become --become-user=root --user ubuntu \
  playbooks/operations/recovery/cleanup-restore.yml \
  -e recovery_app=boys -e recovery_check_id=initial-20260905
```

Cleanup checks ownership labels and claim bindings, then uses UID
preconditions to delete the scratch namespace and storage class. It waits
for the disposable backing volume to disappear. It retains offsite backups
and production claims. A failed restore can also use this cleanup operation;
retain its error evidence first.

## Isolated restore checks

Run `make restore-check APP=boys`, `APP=vaultwarden`, or
`APP=obsidian-livesync` when recovery or a relevant change requires a check.
The existing validators preserve production claims and identities and always
attempt guarded scratch cleanup. App READMEs describe private inputs and limits.
Reports stay outside Git; no scheduled laptop restore or evidence collector is
installed. A successful historical restore does not prove current access or
continuous recovery-point coverage.

The focused recovery preflight checks delivered source, required commands,
pinned dependencies, app entry points, and playbook syntax. It does not rerun
frontend or browser delivery checks during emergency recovery.

The independent daily [recovery-input backup](../../../apps/recovery-input-backup)
remains enabled. It collects the whole private recovery directory, Kubespray credentials,
kubeconfig, SSH identities and AWS profile inputs, plus node configuration and
preserved voice models, then restores and checksum-verifies every file from one
off-laptop Restic copy. It does not send
alerts or export production metrics.

## PostgreSQL archive migration

`migrate-cnpg-backup.yml` switches the selected existing database to the installed
Barman plugin in one guarded API request. It checks the database UID, PostgreSQL
system ID, destination and retention, waits for health, and creates a named base
backup. Use `-e cnpg_database=immich -e cnpg_backup_id=NAME` with the standard
inventory and privilege options. Run check mode first. With an old Kubernetes client on the node, this check
is local. Use an explicit server dry run for API admission validation.

The Immich production database and active alias are direct, non-pruning Argo CD
Applications. Their completed one-time ownership adoption operation was removed
after the legacy ApplicationSets disappeared and the direct Applications,
database, schedule, Secret, and alias identities were verified.

For Authentik, first use `select-authentik-database.yml -e cnpg_revision=BRANCH`.
It pauses database self-heal so the archive switch remains atomic. Then run
`migrate-cnpg-backup.yml -e cnpg_database=authentik -e cnpg_backup_id=NAME`.
After verification, select the branch again with `-e cnpg_sync=true`. After
merge, select `main`; this restores the existing automatic sync policy.

After both writer migrations, merge the Prometheus metric change. Verify the
Barman backup timestamp queries after Argo reconciles `main`.

## Small-volume restore checks

Run `python -m scripts.restore_durable` from the repository venv. The command runs
one full preflight, then restores each declared small-volume backup in
sequence. It uses the existing isolated volume and guarded cleanup commands.
It checks file readability, SQLite integrity and real table counts, JSON, XML,
and book archives. MariaDB, PostgreSQL, Redis, and Mosquitto also use their pinned
running image to validate the restored files in an isolated namespace.

Production claims and volumes must keep their identities. The command stops on
failure and retains a private report under `~/.local/state/soyspray/restores/durable`.
An empty volume is reported as empty. No fixtures are added to a restored volume.
The command does not replace the separate critical application restore checks.

To retry selected daily volumes, use `python -m scripts.restore_durable --app
booklore-mariadb mosquitto-data`. Keep earlier successful reports as evidence;
each selected run still performs preflight and guarded cleanup.

To prove recovery without production application reads, select one backup using
saved recovery evidence and pass both identities explicitly:

```bash
python -m scripts.restore_durable --app home-assistant-config \
  --source-volume pvc-SAVED-IDENTITY --backup backup-SAVED-IDENTITY
```

This mode reads the Longhorn backup catalog and disposable scratch resources,
including the restored Longhorn volume and its storage class. It does not read
the production application namespace. The private report records
`production_inputs` as `not read`.


The recovery-input README names the include set and root of trust. One human
step remains: store the recovery Vault password, Restic password, restricted S3
AWS key pair and repository address in an independently accessible password
manager. No independent unlock copy was established by the automated restore.

## Rebuild a diverged CNPG standby

When a standby cannot rejoin its primary (for example `requested timeline does
not contain minimum recovery point` or `pg_rewind: could not find common
ancestor`), `rebuild-cnpg-replica.yml` deletes only that standby's pod and PVCs.
CNPG then clones a fresh standby from the primary under the next serial. It
refuses a primary, a healthy instance, an unsettled switchover, or a cluster
whose newest completed backup is older than 26 hours. Take a logical dump first
when the primary is the only healthy copy.

```sh
ansible-playbook -i inventory/soycluster/hosts.yml --become --become-user=root --user ubuntu \
  playbooks/operations/recovery/rebuild-cnpg-replica.yml \
  -e cnpg_namespace=authentik -e cnpg_cluster=authentik-postgresql -e cnpg_instance=authentik-postgresql-2
```

### Compare S3 charges across a writer cutover

Before changing a production target, export the existing Sydney S3 **daily** Usage
Report through the preceding UTC day, covering both the recovery and Immich
archive buckets. Keep private exports under the operator's control. Record the
writer and UTC switch time, local shadow overlap and any restore or migration
traffic. If the change date moves, repeat the baseline for the new date.

Run the following from the repository root, supplying the planned UTC date
and private daily export path. The tool uses seven whole days before the switch,
excludes the switch day and uses the next seven whole days for the comparison.
Multiple non-overlapping monthly daily exports can cover a month boundary.

```sh
python3 playbooks/operations/recovery/s3_usage_week.py --cutover-utc-day "$utc_date" --period before "$daily_export"
python3 playbooks/operations/recovery/s3_usage_week.py --cutover-utc-day "$utc_date" --period after "$daily_export"
```

Compare matching bucket, usage type and operation. Request classes count calls.
Transfer types count bytes. TimedStorage values are byte-hours; dividing by 168
and 2^30 gives average GiB for the week. Preserve storage overhead and all
classes, including Glacier and Deep Archive. Observe the actual S3 invoice
lines in USD for requests, transfer, retained objects and other charges, then
record GST, credits, invoiced currency and any whole-account charges separately.
Buckets shared by writers do not identify a client. Reconcile the usage delta
with the invoice before reporting savings. The November export is a historical
control and its latest full day is November 30.
