# Daily secondary recovery on the Seagate

The node-0 receiver has a separate 8 GiB encrypted filesystem for node-backup and a 2 GiB filesystem for Obsidian. Node-1 runs the pinned writer and independent reader. Node-backup takes one immutable Restic point and verifies hashes, link targets and the restored Jellyfin SQLite database. Obsidian takes one bounded CouchDB export and serves the restored attachment bytes from a scratch CouchDB instance. For LiveSync binaries stored as chunk documents it verifies the decoded restored bytes through CouchDB. A snapshot with zero verifiable attachment bytes fails the Obsidian proof.

The mode keeps every completed payload. The two hard limits bound expenditure and prevent either source from consuming its sibling's capacity. Before each write, node-1 requires a sample under ten minutes old from the exact mapped filesystem on node-0. Admission reserves 20% of image size plus a full next write allowance (2.75 GiB node, including 256 MiB of overhead above its 2.5 GiB application limit, 80 MiB Obsidian) and at least 10% or 4,096 free inodes. Capacity pressure stops future writes and alerts. Historical restores can still run. The lifetime of the volume depends on actual daily growth. An interrupted write may consume space until an operator investigates. This stage supplies no expiry, forget, prune, payload removal or automatic enlargement.

## Rollout

Use the repository's operator Ansible environment and normal inventory. Deliver the changes to the public repository, then use the approved full commit from the controller checkout. Node-1 requires the previously prepared home-executor tools (Python 3.13, uv, Restic and make), kubectl, nerdctl and enough independent disk scratch for node restore (5 GiB free). The existing native receiver and scoped root-only identities must already be enrolled. Both hosts must reach the same accepted kube-system UID. The node writer requires an approved immutable image containing the opt-in home branch. The node image is not the default AWS image selected merely by cronjob tag.

```bash
play=playbooks/operations/recovery/secondary-steady/rollout.yml
ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu -b "$play" \
  -e secondary_stage=prepare -e "secondary_revision=$REV"
```

Prepare installs a separate root-owned release and environment on node-1. Package versions are pinned, installation validates botocore's conditional PutObject operation and both Makefile routes. It leaves the existing executor and its runtime in place. Set the lane to `obsidian` or `node`. Set the UID to the independently confirmed cluster ID. Supply `-e "secondary_node_image=$DIGEST"` for node. Install stages the receiver sampler and the two restore-executor units. For Obsidian it caches the exact enrolled CouchDB digest in nerdctl namespace `soyspray-secondary-home`; a cache in `k8s.io` alone is insufficient. No application payload moves during install.

```bash
args=(-i inventory/soycluster/hosts.yml -u ubuntu -b "$play"
      -e "secondary_revision=$REV" -e "secondary_cluster_uid=$CLUSTER_UID"
      -e "secondary_lane=$LANE")
if [[ $LANE == node ]]; then args+=(-e "secondary_node_image=$DIGEST"); fi
ansible-playbook "${args[@]}" -e secondary_stage=install
ansible-playbook "${args[@]}" -e secondary_stage=activate
```

Activate samples actual receiver space, runs the full normal write and restore plus an independent reader audit, then enables the schedules. It stops before enabling recurring writes on a failed proof, including zero verified CouchDB attachment bytes. A second invocation resumes the same daily point. Its recovery-only status objects live in `monitoring` under the lane-specific names `secondary-{lane}-status` and `secondary-{lane}-{proof,capacity,audit}`. The status pod has no Kubernetes token. It checks only projected aggregate reports. Existing Prometheus/Alertmanager routing handles failed status Jobs. The separate missing-watch alert covers an absent or unscheduled watchdog and a lack of recent successful watch Jobs. Confirm routing and inspect one actual status Job before treating monitoring as proven.

To run the first manual pilot separately, use a root shell **on node-1**, the prepared tools, and the original app entry points. Replace the run ID with a fresh protected identifier. The Obsidian backup and restore both use that same ID. The node backup returns a full snapshot ID that must be supplied to its restore.

```bash
root=/var/lib/soyspray-secondary-steady
cd "$root/releases/$REV"
export HOME="$root/home" PATH="/var/lib/soyspray-home-executor/bin:$PATH"
export SOYSPRAY_SECONDARY_ESCROW=1 SOYSPRAY_RECOVERY_KUBECONFIG=/etc/kubernetes/admin.conf
export RUN_ID="$PILOT_ID"
python="$root/runtimes/$REV/bin/python"
make -s -f apps/obsidian-offsite-backup/Makefile PROFILE=home-pilot PYTHON="$python" home-backup
make -s restore-check APP=obsidian-offsite-backup PROFILE=home-pilot PYTHON="$python"
```

For manual node tests supply the approved `NODE_HOME_IMAGE`, the enrolled certificate fingerprint `NODE_HOME_CA_SHA256`, and the returned `SNAPSHOT`. Manual tests and scheduled writes share the pinned Job `media/node-home-pilot`. Allow an earlier standalone pilot to finish and expire before activation. A different owner, changed input fingerprint, failed or active Job will block reuse. After the daily restore receipt and directory have been fsynced, the routine can retire only the exact completed Job using server-side UID and resourceVersion preconditions. Kubernetes cleans up its dependent ephemeral Pod; Restic snapshots persist.

## Operating evidence

All times are UTC. Node writes at 02:13, with retries at 05:13 and 08:13. Obsidian writes at 03:37, with retries at 06:37 and 09:37. Each lane takes at most one completed point per UTC date. A restore failure retries the reader on its exact saved point. The node-1 lock prevents same-lane writer/audit overlap. Each attempt has a deadline and the state records at most three attempts per day. For an ambiguous immutable Obsidian upload the checked reader reconciles the original run before another export. Daily historical audits run at 13:13 (node) and 14:37 (Obsidian) and rotate through prior completed receipts. On the first date the only existing point receives a second independent read. Historical audits still run when new writes are paused or capacity-blocked.

The private ledger on node-1 is at `/var/lib/soyspray-secondary-steady/records/{lane}`, alongside revision-scoped runtimes under `runtimes/` and code under `releases/`. The receipts report the lower bound of the recovery point (Obsidian export start or the node manifest's source timestamp), verified counts and bytes, and completion time. Estimate RTO from actual independent drill durations under load. Recovery after loss of node-1 additionally needs escrowed keys, pinned source/tools and a replacement restore executor. Losing the only Seagate loses its local payload. Node-0 books and Jellyfin on that same disk continue to depend on the separate AWS copy for disk-loss protection.

Watchdog thresholds are ten minutes for the receiver sample, 26 hours for a verified source point and 30 hours for the historical reader. Failed reserve, missing data and failed proofs also alarm. Inspect a lane locally with `systemctl list-timers 'soyspray-secondary-*'` and its `journalctl -u soyspray-secondary-LANE-cycle.service`. Estimate usable runway from the change in sampled free bytes over several completed days, explicitly allowing for deduplication and growth variance. The daily home lanes don't prove the separate 30-minute application backup RPO or CNPG PITR.

```bash
ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu -b "$play" \
  -e secondary_stage=pause -e "secondary_lane=$LANE"
```

Pause disables future home writes and lets an active attempt finish. Historical checks, alerting and every AWS writer continue. A deliberately paused lane eventually reports a stale source point. The [secondary retention workers](../home-retention/README.md#secondary-archives-and-barman) maintain the new local archives using separate root-only identities.
