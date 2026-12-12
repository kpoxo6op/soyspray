# Storage operations

Use these operations for deliberate changes to existing storage. Kubespray
owns the cluster foundation. Longhorn owns replica placement and recovery.

## Voice model disk blocked by multipath

[`repair-voice-multipath.yml`](repair-voice-multipath.yml) repairs a
Speech-to-Phrase mount blocked by an unused multipath map. It resolves the
existing `home-automation/speech-to-phrase-data-v1` claim and its current node,
requires healthy Longhorn storage, verifies the iSCSI LUN and map identity,
and refuses a map with active users or additional disks. It excludes that
WWID in `/etc/multipath/conf.d/soyspray-voice.conf`, reloads multipath, and releases
only that unused map. Kubelet retries the mount without deleting a pod or PVC.
The WWID may be shared by Longhorn LUNs; the operation refuses an exclusion
that would also match non-Longhorn storage.

From the reviewed and pushed branch:

```bash
source soyspray-venv/bin/activate
ansible-playbook -i inventory/soycluster/hosts.yml \
  --become --become-user=root --user ubuntu \
  playbooks/operations/storage/repair-voice-multipath.yml \
  -e voice_control_plane=node-0 --check
```

Remove `--check` to apply. The operation waits for Speech-to-Phrase readiness
and verifies that the PVC UID and volume name stayed the same. It does not
format, restore, detach, or back up data. A healthy volume is not evidence of
a completed backup. Run the voice transport checks and a spoken device test
after recovery. This does not configure multipath on other nodes.
The API reader must be a control-plane node with `python3-kubernetes` installed;
`voice_control_plane` selects it without changing the volume's actual node.

To undo the exclusion, remove only the managed fragment through Ansible and
run `multipathd reconfigure` on the same node. This may reintroduce the original
mount conflict. Preserve the voice claim and models during rollback.

The underlying conflict is described in the
[Longhorn troubleshooting guide](https://longhorn.io/kb/troubleshooting-volume-with-multipath/).

## Disposable monitoring replicas

[`monitoring-replicas.yml`](monitoring-replicas.yml) can reduce Prometheus and
Loki to one replica when scheduling capacity is needed for recovery. It keeps
claims, volume identities, storage classes, and workloads. It does not change
critical data, database, Redis, or media volumes.

Run it from the reviewed checkout:

```bash
source soyspray-venv/bin/activate
ansible-playbook -i inventory/soycluster/hosts.yml \
  --become --become-user=root --user ubuntu \
  playbooks/operations/storage/monitoring-replicas.yml --check
```

Apply only after the check identifies the intended claims and volumes. Wait
for the operation's health checks. For rollback, use the same operation with
`-e monitoring_replicas=3` and wait for replica rebuilds.

One replica is not protection from disk loss. This policy is limited to
disposable metrics and logs. Backups, isolated restores, and the node recovery
guide remain the supported recovery evidence; there is no separate node
evacuation or restore workflow.

For single-node maintenance, retain three monitoring replicas with
`monitoring-replicas.yml -e monitoring_replicas=3`. First run
`reserve-replica-capacity.yml` with `--check`, then apply it from a pushed
revision. The reserved capacity is 73,665,976,320 bytes on node-0 and node-1.
Node-2 reserves 69,371,009,024 bytes. The additional 4 GiB of schedulable
capacity accommodates three 1 GiB Authentik replica expansions and leaves
more than 1 GiB of scheduler headroom on each disk at the time of the change.
The play verifies the node-2 disk UUID and capacity before applying this change.
The stale node-0 disk entry stays untouched.
Wait for all attached volumes to be healthy and verify three running RW replicas
on distinct nodes before disconnecting hardware. The reservation does not change
100% provisioning or the 25% actual-free-space floor.

Both replica-capacity operations run on the laptop with its existing kubeconfig
and Kubernetes Python client in `soyspray-venv`; no extra Python packages are
installed on cluster nodes. Override `kubeconfig_path` for another private config.

## Longhorn LUNs excluded from multipath

[`configure-longhorn-multipath.yml`](configure-longhorn-multipath.yml) is the
standing fix. It excludes the Longhorn iSCSI target (vendor `IET`, product
`VIRTUAL-DISK`) from multipath on every node and releases only unused maps
built entirely from Longhorn LUNs. Longhorn reuses LUN WWIDs, so the old
per-WWID exclusion could not cover every volume; without this, a node reboot
can leave a pod stuck on `already mounted or mount point busy` (Prometheus,
2026-11-20). Run it after adding or reinstalling a node:

```sh
ansible-playbook -i inventory/soycluster/hosts.yml --become --become-user=root --user ubuntu \
  playbooks/operations/storage/configure-longhorn-multipath.yml
```

## Longhorn mounts during failover

`repair-longhorn-multipath.yml` applies the same device/WWID, exclusive-slave and
zero-open-user guards to an explicitly named existing claim. Run from a pushed
revision with the three-node inventory and the laptop's Kubernetes environment:

```sh
ansible-playbook -i inventory/soycluster/hosts.yml --user ubuntu \
  playbooks/operations/storage/repair-longhorn-multipath.yml \
  -e storage_namespace=postgresql -e storage_claim=immich-db-a-3 --check
```

Remove `--check` only after the guard identifies the intended unused map. It
writes `soyspray-longhorn.conf` on the claim's current node and releases only
that map. With no map, it still installs the exclusion to prevent the conflict
on later attaches. It refuses a shared WWID used by any non-Longhorn device.
It does not format devices, delete pods/claims, or detach volumes. Verify the
original claim identity and the consuming application's readiness afterwards.
The selected volume must be attached and healthy. Restore the previous fragment
through Ansible and reconfigure multipath to roll back, acknowledging that this
can bring the mount conflict back. Do not flush maps globally.

If CNPG 1.27 remains in `Not enough disk space` after Argo syncs the 6 GiB
cluster spec, its emergency reconciliation can return before updating PVCs.
`expand-authentik-claims.yml` finishes that approved resize on the bound
volume identities. Pass the previously verified Cluster UID as
`authentik_cluster_uid` and the name-to-UID mapping as `authentik_claim_uids`.
Confirm Longhorn has capacity on each replica disk, run the play with
`--check`, then apply from a pushed revision. Size increases are permanent.
Check each filesystem from kubelet or inside its original pod, followed by
replication, synchronous commits, archiving and recoverability.

### Duplicate backup target timer on Longhorn 1.10

For the diagnosed December 4 duplicate, use `retire-extra-manager-timer.yml`.
Pass the original node-2 manager Pod UID, recorded while it still held one
timer even though node-0 owned both active targets. Inspection is read-only.
Before setting `manager_timer_action=evict`, verify both Authentik serving endpoints,
the committed application write, both streaming database replicas, a new isolated local restore, three ready
manager service endpoints, and no concurrent recovery work. Record the
instance-manager Pod UID, engine identities and running backup coverage.
The play uses one policy/v1 eviction with normal termination grace and exact
resource preconditions. After an uncertain result, inspect both Pods and
their UIDs before doing anything further.

After the replacement is ready, use `manager_timer_action=verify`, compare
the unchanged data plane and next regular backups, and count target-sync
events across equal five-minute windows. This corrects one live lost-owner
timer. A subsequent ownership change on this Longhorn version can reintroduce
it. Measure billed LIST operations separately using matched AWS usage reports.

### Node-1 independent restore capacity

The guarded `reserve-node1-restore-capacity.yml` grants 4 GiB additional
scheduling capacity on the identified node-1 SSD, on top of the existing
Authentik allocation. It requires the existing reservation, disk identity,
at least 5 GiB total scheduling headroom after the change, over 50% physical
free after an additional 4 GiB, and the unchanged 100% over-provisioning and
25% minimum-free settings. Run `--check` first, then apply from merged main
while holding the shared maintenance locks. Concurrent node updates cause the
resource-version test to fail safely; inspect current state before retrying.
The general reservation operation preserves this extra allocation. Rollback is
only safe once scheduled replicas fit the previous reservation; never delete
data to make it fit. The historic Authentik replacement preflight rejects this
new reservation until separately updated, rather than changing it silently.

### Outage replica rebuild capacity

After the December 11 control-plane outage, Longhorn reported insufficient
scheduling capacity for existing protected volume replicas on node-0 and
node-2 despite substantial physical free space. `reserve-outage-rebuild-capacity.yml`
releases 8 GiB of reservation on each identified disk, retaining the 100%
over-provisioning and 25% minimum-free settings. It verifies both disk identities,
current reservations, scheduling, and physical headroom before changing either.
Run with `--check`, then apply from merged main while holding the shared maintenance
locks. Concurrent node updates fail the resource-version guard; recheck before
retrying. Monitor replica rebuilds and disk free space. Rollback to the previous
reservations is safe only after scheduled replicas fit; never delete data to fit.

### Authentik replica incident, 12 December

`authentik-rejoin-dec12.yml` is a single-incident guarded operation for the
observed diverged instance 6. It requires the fresh checksum-verified logical backup and isolated
restore on node-1, a recent completed production backup, the pinned cluster,
member and volume identities, the exact timeline fork, a synchronous surviving
replica, healthy storage and sufficient replacement capacity. It protects the
original PV with Retain and invokes the CNPG vendor operation with `--keep-pvc`;
instance 7 is the replacement. Run `authentik-rejoin-dec12-capacity.yml --check` and apply it under the
maintenance lock only after review. It releases 1 GiB on node-0 and 2 GiB on
node-1, preserving 1 GiB beyond the new claim; rollback requires scheduled
replicas to fit the previous reservation. Run `rejoin_action=plan` after capacity is available, followed by `ready`. Run `replace` once under the maintenance lock and
then `verify`. Stop on any changed state. The retained instance 6 must not be
deleted as part of this operation. A successful database check does not prove
an application login; test that separately.

## Longhorn 1.11.3 stale webhook CA

`longhorn-webhook-recovery.yml` is a narrow recovery for the upstream
[CA regeneration deadlock](https://longhorn.io/kb/troubleshooting-webhook-ca-upgrade-deadlock/).
Run its read-only preflight first. It refuses unless the manager targets 1.11.3,
the CA was regenerated and both exact Longhorn webhook configurations have
stale trust. Apply from a pushed revision with
`-e longhorn_webhook_recovery_apply=true` only for that failure. Deletion uses
UID and resource-version preconditions; manager pods must belong to the expected
DaemonSet. Longhorn admission is unenforced until recreation: avoid concurrent
Longhorn changes. The operation waits for matching trust, an endpoint and a
server-side admission request. On partial failure stop and investigate; do not
roll back the manager. Verify workloads and protected data separately.

### Serial Longhorn 1.10 to 1.11 engine upgrade

`longhorn-engine-111.yml` selects exactly one attached V1 volume by name and
UID. Run `--check` with `-e longhorn_volume=... -e longhorn_volume_uid=...`,
then apply with `-e longhorn_engine_apply=true` from a pushed revision under the
shared maintenance lock. It requires manager 1.11.3, automatic engine upgrades
turned off, and three running RW replicas on distinct nodes. A resource-version
precondition rejects concurrent volume changes. It waits for the upgraded engine
and three RW replicas; on timeout stop and inspect rather than retry blindly.
Verify the application and its recovery evidence independently before and after
each volume. Detached volumes and degraded volumes are deliberately excluded.
