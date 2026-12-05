# Independent logical SQL points for BookLore and Dispatcharr

The operator binds the exact original PVC, PV, Longhorn UID and container image
and selects a single ready pod mounting that PVC. The MariaDB deployment overlaps
application labels, so source selection uses PVC and container identity. After
a drain it follows the healthy Longhorn attachment and requires the ready
MariaDB container on that same cluster node. Dispatcharr stays on node-0.
BookLore runs its installed mariadb-dump inside the source container with the
existing application account. The dump includes the registered InnoDB schema,
triggers, events and routines in a nonlocking consistent transaction. Dispatcharr
uses its existing local database role for a read-only custom-format PostgreSQL
dump. Admission rejects unexpected source-size or engine conditions, oversized
dumps and source changes. No credentials leave their production boundary.

Each source has an immutable, separately tagged dump in the private guarded
Restic repository. The node-0 verifier independently reads and hashes the
dump before importing it into a fresh, unswapped, no-network database container
with the pinned locally cached image, no capabilities, a read-only OS filesystem
and RAM-only database storage. Checks include mariadb-check and real book,
metadata, user and library rows, or PostgreSQL pg_amcheck and joined channel,
stream and account records. No application data enters the laptop or Git.
A previously committed snapshot is resumed after an interruption.

```sh
ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu -b \
  playbooks/operations/recovery/app-sql-points/rollout.yml -e app_sql_action=activate
```

BookLore runs at 09:01 UTC, Dispatcharr at 09:55, with two hourly retry
opportunities per source. Each enables a source-age alert after 26 hours.
Use `sudo python3 -EsB /opt/soyspray-app-sql-points/sqlpoints.py status
booklore` or `dispatch` on node-0. Both respect the existing disk reservations
and a maximum of 32 concurrent daily points per source and 512 MiB across the Restic repository.
Pausing the matching native timer preserves both the points and AWS writers.

The SQL scopes cover the application databases. The previous AWS physical volume
also carries system database accounts, server configuration and files outside
the database. BookLore assets, books and Dispatcharr's non-database files,
global roles and external media endpoints require separate coverage and
application validation before physical-backup retirement. The isolated PostgreSQL
test checks recovered channel metadata without contacting media sources.

On a replacement machine unlock the original Seagate through the independent
LUKS recovery path, then mount it read-only. Use the small-app-points Restic
recovery procedure with tag sql-booklore-YYYYMMDD or sql-dispatch-YYYYMMDD
and file /database.dump. Match the date's immutable receipt and intent digest.
Process the dump only on an isolated destination. The profile restore script
rebuilds the engine from empty private RAM and exercises the application data.
