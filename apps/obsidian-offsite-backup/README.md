# Obsidian Offsite Backup

Daily backup of Obsidian LiveSync CouchDB data to AWS S3.

## Overview

- CronJob runs daily at 12:55 Pacific/Auckland time
- Backs up all user databases (excludes system databases starting with `_`)
- Compresses backups with gzip
- Uploads to S3 with date-based paths: `s3://bucket/obsidian-livesync/YYYYMMDD-HHMMSS/`

## Components

- ServiceAccount: `obsidian-offsite-backup`
- ConfigMap: Backup script using Python and AWS CLI
- CronJob: Scheduled backup job
- Secret: `obsidian-offsite-writer` (AWS credentials and bucket info)

## Validation

```bash
# Check CronJob status
kubectl get cronjob -n obsidian obsidian-couchdb-offsite-backup

# Check recent backup jobs
kubectl get jobs -n obsidian -l job-name=obsidian-couchdb-offsite-backup

# View backup job logs
kubectl logs -n obsidian job/obsidian-couchdb-offsite-backup-<timestamp>

# List backups in S3
aws s3 ls s3://obsidian-offsite-archive-au2/obsidian-livesync/ --recursive
```


## Single-run home pilot

On node-1, the optional pilot archives the current documents of `obsidian-main`
and their native attachment bodies. It refuses changed update sequences,
unresolved conflicts, omitted attachment bytes or a response larger than
64 MiB. It creates one object per run using an insert-only conditional PUT.
Earlier revisions, tombstones, other databases and CouchDB server configuration
remain outside this logical export.

The receiver must first provide the dedicated TLS endpoint on node-0 port
9448, bucket `obsidian-home-pilot`, 2 GiB hard limit and prefix `pilot/`.
Use separate writer and read-only identities. On node-1 install the pinned
recovery venv with boto3 supporting conditional PUT, kubectl, and nerdctl.
Load the verified official CouchDB image digest matching the source version
into the private containerd namespace `soyspray-secondary-home` before the
drill. Podman and Docker are also supported. The restore container runs with
network disabled and a 256 MiB memory-backed data directory. The source reader verifies the Ready endpoint identity and runs three
fixed loopback GETs inside the existing CouchDB container. Credentials
stay in that container. Its exec stream reaches node-1 directly.

In the independent executor's encrypted recovery directory, create
`obsidian-home-writer.vault.yml` and `obsidian-home-reader.vault.yml` with
their respective `access_key`, `secret_key`, `ca_file`, and independently
verified `ca_sha256` (DER fingerprint). The reader also needs the
digest-pinned `couch_image` and optionally `container_runtime` (defaults
to `nerdctl`). Provision independent access to the recovery keys.

Set `SOYSPRAY_RECOVERY_KUBECONFIG` on the source reader and choose a new
lowercase alphanumeric run name for each deliberate backup:

```sh
make -f apps/obsidian-offsite-backup/Makefile home-backup PROFILE=home-pilot RUN_ID="$run"
make restore-check APP=obsidian-offsite-backup PROFILE=home-pilot RUN_ID="$run"
```

The second command reads the designated object, imports it into an empty
isolated CouchDB and compares document content/revisions. It reads native
attachments through their HTTP endpoints and compares their bytes. For active
LiveSync `newnote` binary documents it decodes the ordered Base64 leaves and
embedded Eden chunks from the restored DB and compares reconstructed length
and SHA-256. Unsupported encodings or missing chunks fail. A snapshot with
zero verified attachment bytes returns an unverified result. Only aggregate
counts are printed. The existing AWS CronJob and Longhorn restore procedure
continue independently.

On the provisioned node-1 root executor, `SOYSPRAY_SECONDARY_ESCROW=1`
selects `obsidian-home-writer.json` and `obsidian-home-reader.json` from
`/etc/soyspray-seagate-escrow` using the same schemas. Each file must be
a root-owned regular file with mode 0600. A backup retry reads the saved
run manifest and verifies content equivalence and a real isolated restore.
Changed source content cannot overwrite a completed run. The isolated
container has a unique run name and owner label. Cleanup verifies the name,
label and immutable ID before stopping or removing it.
