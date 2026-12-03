# Immich isolated restore

This workflow restores one completed paired Restic snapshot into a new
namespace. It creates a disposable Longhorn claim, CNPG database, Redis Pod,
and Immich server. It creates no external Service or Ingress.

The default check does not read the production namespace, production database,
production Secret, production claim, or production volume. Recovery credentials
come from the encrypted off-cluster file at
`~/.config/soyspray/recovery/immich-backup.vault.yml`. The Vault password stays
in the separate `vault-password` file. Do not pass either secret on the command
line.

Run the check from the pushed repository revision. Name the target kubeconfig
and inventory explicitly:

```sh
SOYSPRAY_RECOVERY_KUBECONFIG="$HOME/.kube/config" \
SOYSPRAY_RECOVERY_INVENTORY="$PWD/inventory/soycluster/hosts.yml" \
  make restore-check APP=immich
```

Set `SOYSPRAY_COMPARE_PRODUCTION=1` only when an optional before/after identity
comparison is useful. That comparison reads production metadata. It is not a
recovery input and is disabled by default.

The workflow selects the newest Restic snapshot with host `immich` and tag
`restore-candidate`. It ignores pending snapshots. It runs `restic restore
--verify`, checks the paired PostgreSQL dump and file trees, restores the dump
into a fresh database, and compares database file references with the paired
manifest. It records actual asset, album, and user counts.

All runtime images are pinned by digest. Scratch workloads use normal scheduler
placement and normal registry pulls. NetworkPolicy denies cross-namespace and
private-network access from application Pods. Only the Restic Pod can reach
public HTTPS. CNPG management traffic retains its explicit cluster API access.

The runner writes private logs and `report.json` under
`~/.local/state/soyspray/restores/immich/`. Passed and failed runs delete only a
namespace whose purpose, app, check ID, and UID match. The wrapper also runs
guarded cleanup after `SIGINT` or `SIGTERM`.

To retry cleanup for a known check ID:

```sh
ansible-playbook -i inventory/soycluster/hosts.yml \
  --become --become-user=root --user ubuntu \
  apps/immich/recovery/cleanup.yml \
  -e recovery_check_id=CHECK_ID
```

A successful check proves recovery through the existing Kubernetes, Longhorn,
CNPG, DNS, and registry infrastructure. It does not prove total-cluster recovery
and does not authorize a production cutover. The home application check requires at least one restored image or video.


## Seagate pilot

Run the same entry point from the independent recovery host (for example
node-1) with its own private checkout of the delivered main revision,
repository venv, inventory, kubeconfig, Vault unlock file and adequate scratch
storage. The application restore uses new PVCs in the named cluster. Controller
cache, temporary files and reports belong on the recovery host. The controller
compares the kube-system namespace UID with the inventory control plane before
creating or cleaning the workspace. The pilot requests 1 GiB for media and
2 GiB for PostgreSQL. Before creating the namespace it checks three eligible
nodes against both Longhorn's allocation and minimum-free-space rules.
Serialize the home drills since another allocation may race this check.

Store only the pilot's credentials under `immich_home_restic_credentials` in
`~/.config/soyspray/recovery/immich-home-pilot.vault.yml`. Use the five Restic
and S3 keys from the AWS profile format and the exact repository
`s3:https://192.168.20.10:9443/soyspray-home-pilot/immich`. Supply
`home_ca_pem` and its independently checked DER SHA-256 as `home_ca_sha256`.
The endpoint certificate must have the node IP as a subject alternative name.
Use a dedicated read/list-only S3 identity. The home profile uses Restic
`--no-lock` for both snapshot inspection and the verified restore. Keep
retention, prune and repository maintenance idle throughout the pilot check.

The home health job selects one image or video from the restored database.
A short-lived download-only credential, the asset identifier and its expected
Immich checksum stay inside the scratch environment. The probe streams one
authenticated HTTP 200 response through a byte counter and SHA-1 comparison
against the restored database checksum. Only aggregate counts, verified byte
count and success reach the report. No image is shown to an operator. Empty
collections and missing or mismatched originals fail the check.

From the independent executor, provide the full final snapshot ID carrying
the `restore-candidate` tag and use the exact recovery inventory and cluster:

```sh
SOYSPRAY_IMMICH_RESTORE_PROFILE=home-pilot \
SOYSPRAY_IMMICH_SNAPSHOT="$snapshot_id" \
SOYSPRAY_RECOVERY_KUBECONFIG="$HOME/.kube/config" \
SOYSPRAY_RECOVERY_INVENTORY="$PWD/inventory/soycluster/hosts.yml" \
  make restore-check APP=immich
```

The home profile limits object-store egress from the Restic Pod to
`192.168.20.10:9443` and uses the pinned private CA. Its success is scoped to
the selected paired Immich snapshot on this endpoint.
