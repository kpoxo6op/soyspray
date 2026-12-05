# Receiver-local retention of verified application points

Run the normal rollout on node-0 with the existing inventory and become:
`ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu -b playbooks/operations/recovery/home-retention/rollout.yml -e rotation_action=enroll`.
Enrollment validates each live inventory and exercises the normal systemd units.
Timers then execute twice daily with bounded scope. The maintenance Lease advances
on a successful pass; missing or late workers raise a Prometheus alert.

The source registry contains the six small application volumes, two application
SQL databases, Redis, Vaultwarden and Home Assistant. Retain at least 30 verified
UTC daily generations after 30 observed days and recheck seven continuous days
at the source's RPO before expiry. Vaultwarden also keeps the most recent 48, the
full seven-day receipt window and its predecessor. The Home Assistant migration
seed remains pinned. Storage ceilings and the other writers' reservations still apply.
Check a single source on node-0 with
`sudo python3 -EsB /opt/soyspray-home-retention/rotate.py plan redis`.

Before changing a mature archive the worker inventories the complete relevant
catalog and verifies surviving boundaries through the application's restore path.
Restic uses exact snapshot IDs, journaled transactions, a 128-MiB repack bound
and checks before and after compaction. Vaultwarden checks references throughout
the retained manifest set. Redis removes only its exact owned dated archive.
An identity mismatch, foreign object, changed digest, inadequate history or
missing dependent data prevents expiry. The disposable RAM exercise uses actual
Restic and restores every surviving synthetic Vaultwarden generation:
`ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu -b playbooks/operations/recovery/home-retention/rollout.yml -e rotation_action=fixture`.

Pause an individual maintenance timer to preserve its complete history. Its source
writer still honors capacity limits. This service has no AWS backend.

## Native Longhorn backups

Use the same inventory and become with `longhorn.yml -e lh_retention=enroll`.
Boys runs on node-1, Mosquitto and Jellyfin configuration on node-0. The three
workers share the source lock and each accepts only its bound shadow or clone,
independent source job, completed local backup URL, original UID and source
receipt. Daily backups have their own filesystem and application proof; Boys
also restores the surviving oldest and newest before and after expiry. Longhorn
owns shared incremental blocks. Workers submit individual Backup deletions with
UID and resourceVersion preconditions to the dedicated `seagate-home` target.
The two Boys seeds and Jellyfin seed remain pinned. Source limits, leases and
three daily retries bound failures. Use `longhorn_rotation.py plan boys` on the
registered source host to inspect the native catalog.

## Paired Immich repository

Both PostgreSQL and the three required media roots are stored in one Restic
snapshot. The source already retains 48 recent paired snapshots and 30 UTC
daily points. The new node-0 compactor never runs forget. It pins the source
CronJob UID/generation, Restic repository ID, TLS endpoint and guarded 16-GiB
filesystem. After 30 consecutive dates, 48 recent complete slots, a successful
seven-day source observation and an actual successful application drill during
the past eight days, it verifies the database capture time at both boundaries.
It then checks the repository, plans compaction, repacks at most 64 MiB,
checks all retained IDs and verifies the repository again. Each CLI call has a
68-second deadline and the native service runs between paired backups at
07:19 and 19:19 UTC. Enrollment uses `paired.yml -e paired_action=enroll`.
A missing, stale or ambiguous input prevents compaction. AWS stays independent.

## Secondary archives and Barman

The node-1 source publishes a bounded registry of verified daily node snapshots
and Obsidian full/delta dependencies at 07:07 and 19:07 UTC. Node-0 rechecks
the registered images, space, application receipts, exact object identities
and policy at 07:11 and 19:11. At :17 node-1 reconciles acknowledgements.
Each offer has a digest. A pending journal records its identity before any
retirement. Interruption triggers read-only reconciliation against the catalog.
Unrecognized generations and retained delta parents are protected. A daily
point and both retained edges must already pass their real application checks.
The Seagate holds the Books and Jellyfin source bytes as well as this local
archive. Their independent disk-loss recovery still uses AWS.

For local initial setup use `scoped/authority.yml -e scope_lane=LANE -e scope_action=activate`,
then `scoped/secondary.yml -e archive_lane=LANE` for node or obsidian. An
independently scoped local identity is projected by systemd. Writer and reader
rights are unchanged. The object fixture tests ETag-conditional removal on
one synthetic nonce. The scheduler never needs a model, laptop or AWS signer.

For PostgreSQL use `scoped/barman.yml -e barman_lane=LANE -e barman_action=enroll`.
The local vendor client checks the source identity, base catalog and WAL
receipts twice daily. Immich runs at 06:27 and 18:27 UTC, Authentik at 06:07
and 18:07. Removal requires a currently healthy standby, the complete 60- or
30-day observed window, a real edge restore within eight days and seven days
of measured capacity. The policy preserves nine extra days plus two older
bases. At most one explicit old full base is retired per run by Barman under
the historical drill lock. Barman manages its WAL dependencies. The worker
verifies retained edges before and after the operation and reconciles any
durable journal before a further retirement. The initial Authentik deployment
only qualifies its existing reader. Activate that lane's maintenance role
only after production and the WAL stream recover. Existing source and history
alerts continue to cover Authentik while its maintenance lease is excluded.

After a maintenance promotion, the local Barman worker validates an older base
against the live primary's timeline history and requires its end LSN to precede
the fork. The standby monitor checks the WAL ranges of both scheduled and
explicitly registered maintenance backups. The worker can evaluate retention
read-only across these timelines. A deletion due while the catalog spans
timelines stops for review under the existing deletion scope.
