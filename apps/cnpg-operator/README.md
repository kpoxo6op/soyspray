# Barman Cloud plugin

This Kustomize source installs the official CloudNativePG Barman Cloud plugin
and declares the two active ObjectStores. The existing `cnpg-operator`
Application keeps its identity and Helm source. It also reads this Git source
from `cnpg-system` so the plugin and its CRD are owned by the existing native
CNPG Application.

The vendored [official v0.15.0 manifest](manifests/manifest.yaml) is unchanged. Its
controller image is pinned in `manifests/kustomization.yaml`. Its sidecar
image is pinned by the Kustomize Secret patch. The exact image identities are:

```text
ghcr.io/cloudnative-pg/plugin-barman-cloud@sha256:563c680fe7fda3466ca2b1f55a1397ed2ddc9e760360107dd7724f1959c1a536
ghcr.io/cloudnative-pg/plugin-barman-cloud-sidecar@sha256:06c78deca670525daa35fb1e5323159092785d11cf87b86217bdd5c679a41a84
```
The official installation requires CloudNativePG 1.26 or newer and installs
in the operator namespace, `cnpg-system`. The repository chart `0.26.0`
declares operator version `1.27.0`.

Procedure references:

- Installation: <https://cloudnative-pg.io/plugin-barman-cloud/docs/installation/>
- Built-in backup migration: <https://cloudnative-pg.io/plugin-barman-cloud/docs/migration/>
- Release manifest:
  <https://github.com/cloudnative-pg/plugin-barman-cloud/releases/download/v0.15.0/manifest.yaml>

The ObjectStores preserve the existing destinations and credential references:

| ObjectStore | Namespace | Destination | Secret | Retention |
| --- | --- | --- | --- | --- |
| `immich-offsite` | `postgresql` | `s3://immich-offsite-archive-au2/immich/db/` | `immich-offsite-writer` | `60d` |
| `authentik-offsite` | `authentik` | `s3://immich-offsite-archive-au2/authentik/postgresql/` | `authentik-offsite-writer` | `30d` |

Each Secret uses the existing `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`,
and `AWS_REGION` keys. The ObjectStores omit `serverName`; the Cluster plugin
configuration supplies each existing archive identity. Both
`authentik/authentik-postgresql` and `postgresql/immich-db-a` now use
`barman-cloud.cloudnative-pg.io`, without native `barmanObjectStore` backup
configuration. Their application sources own the Cluster and ScheduledBackup
settings. Preserve archive identities, credentials, schedules, retention and WAL
when changing the operator or plugin. Use each database's README for completed
backup and isolated restore checks; healthy controllers alone are insufficient.

Validate locally:

```sh
kubectl kustomize apps/cnpg-operator/manifests
python3 apps/cnpg-operator/manifests/tests/test_plugin.py
```

The ObjectStores and their CRD use `Prune=false,Delete=false`. Removing the
Application or a Git path must not cascade through the archive configuration.
The upstream manifest stays unchanged; Kustomize adds the CRD protection.

Run `make check`, then merge the pull request. Argo reconciles the operator from
`main`. Verify both source revisions and plugin health. Database migrations are
separate.

The Application uses server-side apply for large CNPG schemas. Server-side
diff lets the Kubernetes API compare fields that the older Argo schema does
not recognize. Client-side apply migration is disabled to avoid the large
last-applied annotation.

## December node maintenance placement

During the serial node-1 and node-0 upgrades, the operator and Barman plugin
are scheduled on the already accepted node-2. Merge this placement only after
node-2 is readded, accepted and schedulable. Both are single-replica control
plane components: moving them interrupts reconciliation and Barman plugin
calls while they roll out. PostgreSQL data pods are not moved by this change.
Verify both rollouts, Barman Service connectivity from the operator pod, CNPG
primary and quorum health, and the affected Argo Application before a node
hop. Revert this placement after the maintenance sequence and verify the new
placements. A successful placement does not prove a backup or restore.
