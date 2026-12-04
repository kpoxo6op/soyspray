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
