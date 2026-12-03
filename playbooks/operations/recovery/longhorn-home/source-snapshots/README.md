# Independently scheduled Boys source snapshots

The UID-bound production claim is `boys/boys-data`. Its native Longhorn `critical-s3` jobs remain enabled. This operation adds one volume group label and a separate `snapshot-force-create` job at **:10 and :40**. It makes a fresh source point even when file contents are unchanged. The job uses no S3 backup operation. The existing AWS jobs and their charges continue until a separate cutover. Each new capture adds a brief filesystem freeze, replica metadata writes and eventual local snapshot coalescing. Measure application availability and Longhorn latency during qualification.

The group's native `retain: 2` applies to source snapshots owned by that exact job. It retains two successive points for cloning. No home backup or AWS archive expires through this operation. The observed Boys engine had two snapshots, three RW replicas and a ten-snapshot limit. The guard counts hidden or removed engine snapshots, reserves three positions for the new job and two for coincident AWS activity and requires headroom above the configured disk minimum for three whole volumes on **every actual replica disk**. Native retention and the source's current retention settings remain independent. [Longhorn v1.10 recurring snapshot implementation](https://github.com/longhorn/longhorn-manager/blob/v1.10.0/app/recurringjob/volume.go)

From the repository root using the project Ansible environment:

```sh
source_play=playbooks/operations/recovery/longhorn-home/source-snapshots/source.yml
boys_play=playbooks/operations/recovery/longhorn-home/boys.yml
ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu -b "$source_play" --check -e source_action=inspect
ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu -b "$source_play" -e source_action=stage
ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu -b "$source_play" -e source_action=enroll
# Once the first native independent source snapshot is Ready, select its stored UID/provenance.
ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu -b "$source_play" -e source_action=activate
ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu -b "$boys_play" -e boys_home_action=stream-prove
ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu -b "$boys_play" -e boys_home_action=stream-enable
ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu -b "$boys_play" -e boys_home_action=stream-status
```

Stage mounts the existing, UID-bound synthetic stage-a seed read-only and verifies its deterministic canary bytes. It runs three sequential Kubernetes Jobs using the generated native controller's template in a closed scratch-only group. Three distinct Ready captures and the first capture's retirement at retain two are required. On success it removes the scratch volume's group membership and its owned temporary reader. Native jobs, their evidence, seed and retained points remain. An interrupted run can resume the same attempt. If the historical points already rotated, run `stage-pause` to release the holder and start a new uniquely named attempt with `-e source_attempt=second`. A generated empty-group CronJob may still run locally after removal; it has no selected volume.

Enroll requires both the scratch qualification and a previously completed, app-verified Boys home archive. It compares the original PVC/PV UID, Longhorn volume, existing AWS group, health and actual replica headroom. Adding the sole new group uses JSON Patch preconditions on volume UID, spec and all labels. The node-1 native timer checks known source capacity every five minutes, including two minutes before each capture. A failed headroom check removes only Boys' new group when the API accepts the guarded update. A control-plane outage can prevent the guard from pausing generation. Investigate a stopped or unhealthy guard before re-enrollment.

Activate waits for an actual independent, Ready source point with the native job label and dedicated marker. It records the native job UID and selection in an immutable ConfigMap. Install the matching Boys consumer code through `boys.yml`. An already-pinned cycle finishes from its original point; the next independent cycle only accepts the selected job. A paused, unavailable or mismatched independent producer makes the consumer fail closed. It does not automatically use AWS-origin snapshots. Reopen and verify the independently sourced archive with its stored point, digest and original source timestamp.

The delivery target is **strictly less than one hour** with a half-hour source cadence. Each completed native home upload records an immutable API timestamp when completion was observed. The status command computes the maximum age of the previous recoverable source point until the next upload was observed, and includes the age of the latest point up through now. This includes gaps from polling or failed runs. It flags any interval at or above one hour. The first observation begins the measurable interval. Seven elapsed days with continuous evidence are required for the independent baseline; a newly started guard or timer proves no such history. Verify application availability separately. Keep the existing 32-day/1,536-point bounds, restore oldest/newest points, and confirm the 30-day retention floor before any AWS retirement decision.

To pause this producer, run the same source play with `-e source_action=pause`. The immutable selection, prior archives, active application storage and AWS schedules remain in place. To resume, repeat inspect and enroll. The previously recorded job UID must still match. A later source is added only after a separately reviewed exact namespace, claim, UID, replica count and workload-specific restore verifier are registered. The current allowlist contains **Boys alone**.
