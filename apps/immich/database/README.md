# Immich production database

This folder declares the existing Immich PostgreSQL database and its stable
service alias. Argo CD owns both paths as direct, non-pruning Applications.

`production/` renders these existing objects:

- `Cluster/immich-db-a`
- `Secret/immich-app-secret-a`
- `ScheduledBackup/immich-db-daily-a`

`alias/` renders `Service/immich-db-active`. It points to
`immich-db-a-rw.postgresql.svc.cluster.local`.

The production database keeps its current PostgreSQL system identity, image,
PVC, credentials, and inactive Barman archive configuration. Do not
rename or recreate these resources during recovery work.

## Normal checks

Run the maintained application checks from the repository root:

```sh
kubectl -n argocd get application immich -o yaml
make check APP=immich
make check
```

Render the database paths directly when reviewing a manifest change:

```sh
kubectl kustomize apps/immich/database/production
kubectl kustomize apps/immich/database/alias
```

Normal delivery is a pull request merged to `main`. The two Applications have
no automated child sync and keep `Prune=false,Delete=false`. Do not delete an
Application, database object, claim, or volume as a rollback action.

## Recovery

Use [`apps/immich/recovery/`](../recovery/) for the isolated recovery check. It
restores into a new namespace and a new database. It does not use this folder's
historical A/B suffix or role overlays, and it does not cut production over to
a restored database.

The daily ScheduledBackup is suspended and the Barman plugin and WAL archiver
are disabled. No new AWS recovery points are expected. Old Backup objects can
outlive their files. Do not use them as proof of recoverability. To resume,
verify the destination, enable the plugin and WAL archiver, then re-enable the
schedule and verify a fresh base backup and isolated recovery.

For the manual archive stop, first verify that Authentik has finished rolling
and that the only Immich differences are the disabled archiver and suspended
schedule. From a reviewed merge on `main`, run the following in the repository
environment with `reviewed_main` set to the inspected commit SHA.

```sh
ansible-playbook -i inventory/soycluster/hosts.yml --become --become-user=root --user ubuntu \
  playbooks/operations/recovery/sync-immich-archive-stop.yml -e "reviewed_main=$reviewed_main" --check
```

Remove `--check` to request the non-pruning sync. Verify Argo sync and health,
three ready instances, synchronous replication, application reads, an empty
archive queue and a quiet destination before considering archive retirement.
