# Node removal and readd

Use native Kubespray for node-0, node-1 or node-2, one at a time. All drills
are complete; no repeat is required. This procedure retains the OS and
filesystems. Disk replacement and total-cluster recovery are outside its scope.

## 1. Prepare

Use merged `main`, its upstream Kubespray pin and the complete three-node
inventory. Keep the cert-manager addon disabled and preserve the existing
Authentik OIDC inputs. No node-only limits, tags, `scale.yml` or check-mode drill.

- Start with three Ready/schedulable nodes and healthy etcd. Save the target UID,
  filesystem identities, application/storage state and known exceptions.
- If the target is first in `kube_control_plane` or `etcd`, move it last in the
  inventory groups, with a healthy survivor first. Merge the Soyspray inventory change, verify the resolved order, then run full `cluster.yml` while
  all nodes are present. Keep the new order.
- **Before removal**, use a private kubeconfig pointing to a healthy survivor
  with CA verification. Check API access and `kube-public/cluster-info`.
  Correct a discovery endpoint that names the target; preserve the CA and other
  fields. Run `set-discovery-endpoint.yml -e node=<target>` through the inventory
  while all three control planes are online. It verifies authenticated access to
  the inventory VIP from each host and checks the public CA. Use `--check` to
  submit the patch as a server-side dry run.
- Identify completed backups, accessible off-cluster credentials and existing
  restore evidence. Repeat a restore only for recovery or a relevant gap.

For node-0, preserve `/`, `/storage` and `/srv/media` UUIDs, local PV/PVC bindings,
Zigbee identity and GPU access. Allow local workloads to be unavailable until
it returns. No formatting, storage initialization or media migration.
[Node-local backups](../../../apps/node-backup/README.md) cover selected Jellyfin
data and books; large media trees are excluded.

### December 2026 protected-workload maintenance scope

For the authorized Ubuntu and Kubespray rollout, independently preserve and
restore-check Authentik (including signing and recovery inputs), Obsidian notes
and attachments, and Home Assistant (including secrets, registries and Zigbee
coordinator/pairing state). Compare recovery points with current production and
retain private escrow. Keep three-node quorum, identity, storage and system
integrity checks. An unavailable disposable media mount or its dependent apps
is not a gate for this rollout; report their actual state and prevent writes to
an absent mount from falling through to the root filesystem. Do not delete PVCs,
format disks or remove existing backups. If the mount cannot safely be restored,
leave affected disposable services offline and record the exception. Verify the
same Zigbee coordinator and protected application access after node-0 returns.

From the repository root:

```bash
set -euo pipefail
git submodule update --init --recursive
source soyspray-venv/bin/activate
target=node-0  # select the one authorized target
case "$target" in node-0|node-1|node-2) ;; *) exit 2 ;; esac
inventory="$PWD/inventory/soycluster/hosts.yml"
ansible_cmd=(ansible-playbook -i "$inventory" --become --become-user=root --user ubuntu)
session="$(date -u +%Y%m%dT%H%M%SZ)-$(git rev-parse --short HEAD)"
evidence="$HOME/.local/state/soyspray/node-operations/$session"
umask 077
mkdir -p "$evidence"
record() { bash playbooks/operations/nodes/record.sh "$evidence" "$@"; }
record revision git rev-parse HEAD
record kubespray-revision git -C kubespray rev-parse HEAD
record longhorn-backups kubectl -n longhorn-system get backups.longhorn.io -o json
record database-backups kubectl get backups.postgresql.cnpg.io -A -o json
record etcd-snapshot "${ansible_cmd[@]}" playbooks/operations/nodes/snapshot-etcd.yml \
  -e "etcd_snapshot_label=$session" -e "etcd_snapshot_controller_dir=$evidence/etcd"
```

Verify the laptop snapshot copy before removing node-0, where it was created.
Read native backup completion and errors; exit zero is not backup proof. Keep credentials private.

## 2. Remove, then readd

Attempt normal drain once, with Kubespray's interactive confirmation:

```bash
remove_args='{"node":"'"$target"'","reset_nodes":true,"flush_iptables":false,"reset_restart_network":false,"drain_retries":0,"allow_ungraceful_removal":false}'
"${ansible_cmd[@]}" kubespray/remove-node.yml -e "$remove_args"
```

For an authorized unattended operation, use this command instead:

```bash
record "$target-remove" "${ansible_cmd[@]}" kubespray/remove-node.yml \
  -e "$remove_args" -e '{"skip_confirmation":true}'
```

If drain fails, record the blocker and keep PDBs/storage policy unchanged.
Only an explicitly authorized disruptive operation may use this fallback:

```bash
record "$target-remove-disruptive" "${ansible_cmd[@]}" kubespray/remove-node.yml \
  -e "$remove_args" -e '{"allow_ungraceful_removal":true,"skip_confirmation":true}'
```

Inspect partial reset/etcd changes before continuing. Past drill approval does
not authorize future disruption. Confirm the target Node and etcd member are
absent, then run full reconciliation:

```bash
record "$target-readd" "${ansible_cmd[@]}" kubespray/cluster.yml
```

## 3. Recover and finish

Wait while native recovery progresses. Verify the new Node UID, three
Ready/schedulable nodes, healthy three-member etcd, active Longhorn RW replicas
and usable applications with expected data. Verify actual filesystem mounts;
an empty directory on the root disk is not a restored media mount.

| Observation | Action |
| --- | --- |
| Interrupted removal/readd | Inspect membership, host state and logs; continue the identified native operation. |
| Longhorn rebuild is progressing | Wait. Do not add evacuation or replica-policy steps. |
| Ignored Calico cleanup warning | Check the actual readd result; do not add cleanup for the warning alone. |
| Persistent CSI/mount or multipath blocker | Identify the affected volume, LUN and users before a scoped repair. Preserve PVCs; do not flush maps or force-delete pods as a routine step. |
| Dependent workload failed during the outage | Restore its upstream first, then retry only the affected workload. |
| Missing or corrupt data | Preserve the original volume and use the affected app's existing restore procedure. |

For node-0, check Jellyfin data/GPU, the same Zigbee coordinator without
re-pairing, and Home Assistant/GI configuration. Physical playback/actuation,
zero write loss and full-media backup recovery remain unproven by these drills.

Finish recovery before another member's maintenance. Keep one private handoff
with revisions, identities, failures, assistance and restore results. Use
[existing app recovery](../recovery/README.md); no new runner or drill is needed.

## Upstream reconciliation and upgrades

For the next Kubernetes and OS maintenance, use the
[upgrade readiness runbook](../../../docs/upgrade-readiness.md). It records
the required component upgrades, v2.32 inventory migration and the separate
Ubuntu 24.04 removal/OS-upgrade/readd sequence with console access.

Argo owns its pinned runtime and cert-manager; both Kubespray addons stay
disabled. Normal Authentik bootstrap never rewrites Argo's admin credential.
The private recovery Vault and guarded security operation maintain its valid
UTC session cutoff. Full reconciliation and upgrades use the health and snapshot
gates in the [inventory guide](../../../inventory/soycluster/README.md).

Kubespray is pinned to upstream v2.32.0. Argo owns cert-manager v1.17.1; never
re-enable the Kubespray addon because upstream deletes its namespace. The
existing DNS autoscaler ConfigMap is retained. Future ConfigMap changes need
an explicit operation; upstream does not reconcile the old fork's template.
The pinned upstream kube-vip hostPath omits its type, with existing `admin.conf`
on every control plane. The old drill and check-mode patches are retired.

Before full reconciliation, require three Ready nodes, healthy three-member
etcd, all Applications Synced and Healthy, and healthy attached Longhorn
volumes. The intentionally retained detached `media/jellyfin-config` volume
reports unknown robustness; require its identity, spec and detached state to
stay unchanged. Preserve it without forcing attachment. Take the native etcd
snapshot above and verify the laptop copy, then run full `cluster.yml` with the
same inventory alone, without limits, tags or extra-vars files.

Follow the [pinned upstream upgrade guide](https://github.com/kubernetes-sigs/kubespray/blob/v2.32.0/docs/operations/upgrades.md):

1. Move one Kubespray tag at a time; never skip a minor release.
2. Read its release notes and diff our `group_vars` against that tag's `inventory/sample`.
3. Install that tag's `requirements.txt` (`make setup` also installs compatible repository tooling).
4. Set inventory `kube_version` within that tag's supported range.
5. Take an etcd snapshot and verify its private laptop copy after the native health gates.
6. Run full `kubespray/upgrade-cluster.yml` with the inventory alone, no extra-vars files, limits or tags.

A control-plane flag change also uses `upgrade-cluster.yml`; do not force restarts
with `upgrade_cluster_setup` on a normal `cluster.yml` run. Upstream's upgrade
playbook sets that internal flag itself. OIDC lives in inventory alongside the
other API settings, so a stock upstream invocation preserves authentication.

See the
[inventory guide](../../../inventory/soycluster/README.md) for commands and
source rollback. Keep the fork repository untouched as that rollback reference.

For an Ubuntu LTS hop, run `upgrade-ubuntu.yml` after native removal with
`node`, `ubuntu_target_release`, `ubuntu_root_uuid` and `ubuntu_storage_uuid`
from the pre-removal capture. The play requires the original physical volumes
and the two survivor etcd endpoints. It patches and reboots the current release
if needed, then starts Canonical's interactive upgrader. Connect over SSH and
attach with `sudo tmux attach -t soyspray-ubuntu-24-04` (or `26-04` for the
second hop). Review package and configuration prompts. After the release reboot
verify SSH, Ubuntu, storage UUIDs, networking and drivers before stock readd.


The Ubuntu release operation verifies a second key-based SSH login on the
target LAN address, port 1022, before launching the upgrader. This transient
listener ends at reboot. Ubuntu stops the regular SSH listener during package
replacement. Its own recovery listener depends on detecting an SSH ancestor,
which a detached tmux session does not preserve.

If power or SSH was lost while packages were being installed, inspect the
installed release, the upgrader log and `dpkg --audit` on the removed node.
When it already identifies as the target LTS, pass the same target release and
original filesystem UUIDs with `-e '{"ubuntu_repair_interrupted":true}'`.
The play verifies the independent SSH listener, finishes package configuration
while retaining local configuration files, and checks the kernel, initramfs and
SSH configuration before reboot. Verify the boot and disk identities before readd.

### Orphan snapshot attachment tickets

A stale Longhorn `snapshot-controller` ticket can prevent detachment after its
snapshot object has disappeared. Inspect the affected volume and snapshot
history first. For one confirmed orphan during an authorized cordoned-node
operation, run `release-orphan-snapshot-ticket.yml` with explicit
`orphan_volume`, `orphan_ticket`, `orphan_target` and `orphan_apply=true`.
The operation requires no CSI attachment, no matching snapshot, a sole ticket,
and running RW replicas on both survivors. After a reset, it instead requires
a stopped engine, inactive kubelet and containerd on the target, and running,
previously healthy survivor replicas with no recorded failure. This does not
prove current writes; verify recovery after release. It uses a resource-version test and
removes only the specified ticket. Verify Longhorn detachment and workload
recovery; it does not delete a volume, claim or snapshot.

## CNPG preparation for the remaining December node hops

The planned `cnpg-maintenance.yml` operation prepares node-1 or node-0 only
after the preceding node's private acceptance evidence exists. Node-1 also
requires the monitoring route to be restored; node-0 requires rotation
reconciliation. The CNPG
Barman plugin must be Ready on accepted node-2, and the operator must be Ready
on a survivor and able to connect to the Barman Service. Before node-0
maintenance the operator must also be on node-2. Merge and verify each
separate placement change at its documented gate. The operation requires all three nodes and
both production clusters healthy, one instance per node, two synchronous
streaming standbys replayed through a fixed primary flush watermark, fresh completed scheduled backups, actual primary
identity and a matching Ready RW endpoint. It also requires the Authentik and
Immich applications and their Argo Applications healthy.

The operator's `kubectl-cnpg` 1.27.0 archive must be present at
`/dev/shm/cnpg-plugin-127/plugin.tar.gz`, with its binary at
`/dev/shm/cnpg-plugin-127/kubectl-cnpg`. The operation verifies the pinned
archive SHA-256 and compares the executable with the archive member before use.
With the repository inventory and `node-2` accepted, inspect first:

```sh
ansible-playbook -i inventory/soycluster/hosts.yml \
  playbooks/operations/nodes/cnpg-maintenance.yml \
  -e cnpg_target=node-1 --check
```

Omit `--check` and add `-e cnpg_action=apply` only during the authorized
maintenance sequence. The operation holds the shared live-maintenance lock,
uses the native planned `promote` once for each cluster whose primary is on
the target, and waits for a settled primary, matching RW endpoint, and two
streaming replicas before continuing. A persistent issue marker precedes each
native call. If the call's outcome is uncertain, inspect the native cluster
and the issue marker; never remove it or repeat the request blindly. No
switchover is requested when the primary already resides on a survivor.

On success, the operation writes a private `node1-cnpg-ready` or
`node0-cnpg-ready` JSON receipt. The node runner must call the same script with
`check node-1` or `check node-0` **after acquiring the maintenance lock** and
before drain. That read-only check expires the receipt after ten minutes and
revalidates pod and controller UIDs, primary placement, endpoints, application
health, quorum and backups. A stale receipt or any changed state stops the hop.
The apply action can refresh a matching receipt only after all live gates pass
and both primaries remain on survivors. This evidence does not
replace the existing etcd, Longhorn, application and node acceptance gates.
## Ubuntu 26.04 containerd AppArmor compatibility

Containerd 2.3.5's generated enforced AppArmor profile does not allow its own
stacked `//&unconfined` peers to exchange signals on Ubuntu 26.04. This can
stall PostgreSQL recovery. The pinned baseline in this directory compiled
byte-for-byte to the original node-2 kernel policy. The temporary preload adds
only the upstream stacked-peer signal and ptrace rules; it preserves the
remaining profile in enforce mode and leaves the kernel restriction enabled.

After normal node removal, while the host is still reachable, install the
preload with the normal inventory and privilege flags:

```sh
ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu -b \
  playbooks/operations/nodes/containerd-apparmor-preload.yml \
  -e target_node=node-1 -e apparmor_preload_action=install
```

The root-owned early-boot oneshot uses the pinned baseline even when Kubespray
reset removed containerd. It is ordered after AppArmor and local filesystems
and before containerd and kubelet. Installation enables it without starting it
or restarting any runtime. It also removes the exact older ExecStartPost hook
if present, avoiding competing preload mechanisms. On the real Ubuntu 26.04
boot it installs or verifies the exact enforced policy and records the boot ID.
Unexpected state fails without changing a different loaded policy.

After reboot and host identity checks, but before stock rejoin, run the same
play with `-e apparmor_preload_action=verify_boot`; it requires the current
boot's proof, the enabled active unit, and the exact enforced patched policy.
After stock rejoin, run `-e apparmor_preload_action=verify_runtime` to check
the actual containerd and nerdctl binary digests and running runtime. Use
`target_node=node-0` for the other host. The previously used
`containerd-apparmor-compat.yml` can inspect or apply the in-place policy on a
joined 26.04 host; its older `install` hook is superseded by the preload unit.
Verify actual workloads exchange signals and recover after each node returns.

Retain the root-only original baseline under
`/var/lib/soyspray-apparmor-compat` for guarded rollback. Retire the temporary
unit only after an independently verified runtime upgrade includes the upstream
fix. [Containerd issue 14485](https://github.com/containerd/containerd/issues/14485)
and [stacked-peer fix 14487](https://github.com/containerd/containerd/pull/14487)
document the underlying regression and intended rules.

If Argo reports Barman synced while its old maintenance selector and affinity
remain stale, `barman-reconcile-placement.yml` compares the exact synced Git
revision's Kustomize render with the live Deployment, then atomically removes
only the old selector and installs the rendered affinity. Pass
`barman_placement_uid` and `barman_placement_revision`, inspect with `--check`,
and use `-e barman_placement_action=apply` under the maintenance lock. Verify
rollout, operator-to-Barman connectivity, database replication and Argo health.

After removing the temporary CNPG operator selector from Git, server-side apply
may retain the old field while Argo reports the Application synced. The guarded
`cnpg-clear-stale-selector.yml` operation checks the current root revision,
chart, desired values, Deployment UID, exact selector and ready operator and
Barman before atomically removing only that stale selector with a resourceVersion
test. Pass `cnpg_selector_uid` and `cnpg_selector_revision`, inspect with
`--check`, then use `-e cnpg_selector_action=apply` under the maintenance lock.
Verify the rollout, operator-to-Barman connectivity, database replication and
Argo health. An unexpected selector or changed object fails closed.
