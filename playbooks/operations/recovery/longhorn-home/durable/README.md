# One native Longhorn recovery proof per durable-small source

The playbook accepts one of twelve existing claim names. It pins the Longhorn volume UID, PVC UID, namespace, PV, native volume handle, size, number of replicas, existing `critical-s3` target and enabled filesystem freeze. It selects an existing Ready `durable-small-daily` snapshot less than 24 hours old and records its UID and creation time. The freeze setting and Ready point are visible in the Kubernetes API. Per-point fsfreeze logs and application quiescence are outside this proof.

## Live admission sample

At 2026-12-03 02:33 UTC all twelve volumes had three healthy replicas and daily Ready points from 2026-12-02 15:45–15:48 UTC. The maximum eligible space on nodes 0, 1 and 2 was respectively 6,059,001,856, 4,716,824,576 and 4,985,260,032 bytes. A read-only run of the program’s inspect entry point accepted nine claims individually against the then-current scratch and free-space gates. Three exceeded the largest eligible disk at that time. The 16 GiB Longhorn receiver then reported 16,590,856,192 available of 16,780,226,560 filesystem bytes.

At 02:44 UTC the corrected estimator read two native Boys points, including one incremental sample of 45,572 transferred bytes. Its remaining forecast was 3,217,031,168 bytes, including the 2 MiB minimum per point. Maximum eligible scratch had risen to 10,353,969,152 bytes (9.64 GiB). The same nine claims passed the read-only source, scratch and receiver checks. Redis then fit scratch but exceeded the remaining receiver allowance. Both 10 GiB claims remained too large for scratch. The node-1 deployed helper checksum was still different from the corrected source. The publication gate therefore remained closed pending deployment.

| Claim | Maximum simultaneous Longhorn scratch | Admission | Application recovery still to demonstrate |
| --- | ---: | --- | --- |
| booklore-config | 100 MiB | Fits | Start BookLore with its matching config, data and MariaDB |
| qbittorrent-config | 100 MiB | Fits | Start isolated client and inspect expected resume state with original data paths |
| mosquitto-data | 100 MiB | Fits | Start isolated broker and validate retained messages and persistent sessions |
| lazylibrarian-config | 100 MiB | Fits | Open its database and match a sample book against the library |
| zigbee2mqtt-data | 500 MiB | Fits | Parse coordinator state, validate the radio backup and device pairing recovery |
| home-assistant-config | 1 GiB | Fits | Validate config and recorder database, boot isolated with device integrations disabled |
| booklore-mariadb | 1 GiB | Fits | Start compatible isolated MariaDB, check database consistency and application access |
| jellyfin-config-v2 | 1 GiB | Fits | Start isolated Jellyfin and validate database and separately stored library paths |
| booklore-data | 5 GiB | Fits | Check a sample library item against the independently timed database and config |
| redis-data-redis-master-0 | 8 GiB | Receiver blocked at 02:44 | Check RDB/AOF integrity and boot an isolated Redis instance |
| dispatcharr-data | 10 GiB | Scratch blocked | Start with source configuration and confirm database and channel relationships |
| lazylibrarian-books | 10 GiB | Scratch blocked | Validate catalog-to-book references with its separate configuration/DB |

Each proof consumes one full single-replica scratch volume at a time. It writes a separate persistent native backup to the bounded Seagate Longhorn receiver. Fit is assessed again for every source. The measured headroom cannot be totalled across nodes or reserved against concurrent unrelated Kubernetes activity. Planning all twelve accounts for 36.879 GiB of logical source capacity, before metadata or retained points. Actual written bytes need live measurement. Admission for nine individual volumes does not promise space for nine retained backups. The procedure leaves existing AWS schedules and retention in force.

## Entry point

From a checked-out Soyspray repository with its normal Ansible environment, run:

```sh
soyspray-venv/bin/ansible-playbook -i inventory/soycluster/hosts.yml \
  playbooks/operations/recovery/longhorn-home/durable.yml \
  -e durable_home_claim=mosquitto-data -e durable_home_action=inspect
```

The play installs the reviewed code in its own private directory on node-0. The Python `inspect` action only reads metadata and Prometheus space figures. `prove` runs one explicit acquisition after its preflight. The fixed proof name for each allowlisted UID permits only one retained point per claim. Retrying a completed proof verifies its immutable receipt and current local Backup identity. It does not qualify a new point or a daily cadence.

Before an import, the playbook reads the actual Boys helper checksum on node-1 and compares it with the reviewed source. The node-0 operator then requires the same checksum and the Boys-specific growth-policy marker. The earlier whole-lane growth estimate could misinterpret a single large unrelated import as a recurring Boys cost for the remaining rehearsal. Deploy the corrected Boys estimator to its existing node-1 service before the first shared-lane proof. The estimator tracks observed uploads for Boys' own completed points while total free bytes constrain every writer. No additional listener or separate receiver is needed for this coordination.

The writer takes a node-0 lock and rejects scratch StorageClasses for another durable source. It checks that one eligible, Ready Longhorn filesystem disk satisfies both the scheduling and physical-free limits. The receiver gate keeps the existing 20% reserve, Boys growth forecast, 256 MiB Boys buffer and 1 GiB Vaultwarden allowance, plus the candidate volume size and 10% + 64 MiB overhead. The outer Seagate check comes from the shared Boys capacity policy. Check capacity again before the native backup and before provisioning the restore. A native scheduler or receiver failure stops the proof.

1. Pin the production binding and frozen point. Full-copy clone the named existing snapshot onto a new single-replica volume targeted exclusively at `seagate-home`. A bounded read-only pod hashes the clone in a deny-ingress/egress namespace. It has no service-account token and exposes only aggregate evidence.
2. Require a healthy, attached single-replica clone. Observe the same active running engine and sole RW replica, native address and ownership continuously for at least 20 seconds, sampled every three seconds within a four-minute limit. The replica must already have been healthy for 60 seconds. A rebuild, backup in progress, replacement or sample gap interrupts qualification. Pin this topology before creating the scratch snapshot and check it again after Ready and immediately before the backup request.
3. Back up a native snapshot of that scratch clone to the dedicated local target. Pin successful native completion, exact URL, backup UID, source UID, point UID and tree digest. Release the owned clone, wait for its PVC, PV and Longhorn volume to disappear, then recheck local Backup identity.
4. Restore this archive into a different scratch PVC. Compare the complete tree evidence and retain an immutable receipt. Release the owned restored volume. The namespace, receipts and completed local backup remain for inspection. The operation never retargets production or deletes a Backup, backup version or source snapshot.

The hash includes the root, `lost+found`, names, entry type/mode, UID/GID, nanosecond mtime, visible extended attributes/ACLs, regular file contents, regular-file hard-link topology and symlink destinations. It does not follow symlinks. Unsupported special entries, inaccessible data, nested filesystems, more than 250,000 entries or logical file bytes exceeding the volume size fail the check. The verifier hashes allocated filesystem entries and contents. It does not validate filesystem block layout, unused blocks, inaccessible privileged xattrs, atime, ctime, application semantics or cross-volume transaction consistency. The tokenless verifier requests `DAC_READ_SEARCH` for read-only access to differently owned files. The helper process keeps the scratch volume attached with all capabilities dropped. A cluster admission denial must be surfaced.

Before submission, the operator writes an immutable attempt ID linked to the exact scratch snapshot UID, topology and clone. It pins the returned Backup UID. After an ambiguous reply, it may resume observation of an existing object only when the stored attempt ID, labels, native snapshot and source match. A disappeared object, a terminal error or a changed UID blocks automatic resubmission. Preserve the receiver object and scratch for reconciliation using the dedicated local reader. An incomplete object may still exist on the receiver even when a CR reports an error. This procedure never deletes an incomplete native object or starts a second attempt under the same name.

Interrupted runs reuse the recorded lineage. `release-scratch` has the same exact claim selector, namespace UID label and UID/resourceVersion deletion preconditions. It can release bound owned scratch after verifying origin. Unbound or replaced objects without a pinned identity and a clone with a recorded digest but incomplete archive require operator inspection. Keep old evidence and backups in place. No timer or new daily write is installed. Application drills, seven-day feed observation, retention and a later approved cutover remain separate.

## Independent Mosquitto daily qualification

This opt-in path covers only the 100 MiB `home-automation/mosquitto-data` source named in the inventory. The other eleven claims still need their own application acceptance and independently scheduled, verified history. BookLore and LazyLibrarian additionally span separately captured volumes.

From the repository root, after storage health and shared scratch are clear:

```bash
play=playbooks/operations/recovery/longhorn-home/durable.yml
args=(-i inventory/soycluster/hosts.yml -u ubuntu -b "$play" -e durable_home_claim=mosquitto-data)
ansible-playbook "${args[@]}" -e durable_home_action=mqtt-qualify
ansible-playbook "${args[@]}" -e durable_home_action=mqtt-enable
ansible-playbook "${args[@]}" -e durable_home_action=mqtt-status
```

Qualify reuses the existing native snapshot→full-copy clone→local backup→independent restore workflow. If a byte-verified archive exists, it reopens that archive without another upload. The broker runs nonroot, without an API token, in the isolated proof namespace. Its input PVC is read-only. A bounded RAM copy of the actual restored `mosquitto.db` opens in the deployed broker image pinned by its Ready image digest. The probe records whether an existing retained message was delivered, without exporting the topic or payload. It verifies queued QoS1 delivery to a synthetic persistent session and retained publication across a broker restart. An empty restored retained set is reported explicitly. Original client identities, live device reconnection and authentication remain untested. Source persistence flush delay can add to the age of the recovered application state.

Before planned cluster maintenance, `durable_home_action=mqtt-maintenance-point` requests one additional source snapshot from the enrolled Mosquitto CronJob. Run it outside 15:00–17:59 UTC. Repeat calls on the same UTC date return the existing Job. The normal worker imports the new point and tests an isolated broker restore. Check the verified source receipt before relying on it. The additional point counts toward the existing 32-point capacity limit.

Enable requires the immutable isolated broker receipt, the matching completed native Backup UID and tree digest, the native snapshot-only canary, the exact original PVC/volume UID and healthy replicas. It adds a separate Longhorn snapshot-only group at **16:05 UTC** alongside the existing 15:45 UTC AWS daily schedule. The new job retains two of its own source snapshots. The node-0 Linux timer checks at minute 12 each hour. Every new independent point gets a deterministic proof namespace, one fully restored and application-verified home archive, and immutable receipts. The timer shares the existing durable-proof lock. It uses no assistant scheduling or cloud reads.

This small source gets a separate full archive per day. Before enrollment, the program budgets **32 × 174 MiB = 5.44 GiB** for 32 bounded daily points. Each point includes the full 100 MiB source, 10% growth and 64 MiB metadata allowance. Each write rechecks the remaining points, the expected 16 GiB mapper, whole-lane 20% floor, Boys forecast, full-volume reserve and the 1 GiB Vaultwarden allowance. Other durable imports must also leave the remaining Mosquitto reservation available. Scratch use is at most one 100 MiB Longhorn volume at a time per proof. Cluster rebuilds and overlapping CNPG operations still require coordination.

Status reports original capture times, successful native broker receipts, distinct UTC dates and the worst observed age through the next verified point or the current time. Establish seven elapsed days of actual availability and the required 30-day history before considering retirement. A filesystem capture every 24 hours plus delivery latency does not guarantee a sub-24-hour end-to-end RPO. The 32-point cap bounds physical reservations. The dedicated [receiver retention worker](../../home-retention/README.md#native-longhorn-backups) rotates verified local history after its 30-day and restore gates pass. Before any AWS retirement, measure the retained bytes and daily changes through the full window, reserve continuing capacity jointly with Boys and Vaultwarden, perform oldest/newest and blank-cluster application restores, and review an operator-approved continuing schedule with capacity alerts and a defined retention owner. Keep AWS active through the independent retirement decision. To stop the dedicated worker and source membership, run the same play with `durable_home_action=mqtt-pause`. Production PVCs, AWS groups and archive objects remain intact. A failed probe or ambiguous native result stays available for diagnosis. A fresh control-plane recovery requires independent enrollment material and a separate restore drill.

For the initial Mosquitto qualification, a strict digest mismatch leaves the restored claim intact. Use `durable_home_action=mqtt-diagnose` only for the recorded December 3 case after checking that storage has room for a single additional 100 MiB clone. It verifies the exact source snapshot UID, completed archive UID and existing restore handle, then compares a new clone of that frozen point against the quarantined restore. Only field equality for the broker database, root and empty recovery directory is reported. This action releases its own diagnostic clone. It cannot qualify an archive, enroll a production source or waive any mismatch.

The CSI verifier now emits two independent SHA-256 values in one traversal. The original strict value still includes every timestamp. On the live Longhorn v1.10.0 CSI publisher with the exact observed image digest, mounting a claim creates and removes `.longhorn-volume-mount-point-test.tmp` in the staged root. An inotify watch on the isolated Mosquitto restore observed that create/delete pair, zero other entry changes, and an advancing root mtime on a read-only publication. The second digest substitutes a fixed marker only for the filesystem root's mtime. All file contents, role/paths, modes, ownership, xattrs, link topology, and every child's modification time stay protected. The receiver reports strict and CSI matches separately. With an unknown publisher, strict equality is required. [Longhorn v1.10.0 mount-point test](https://github.com/longhorn/longhorn-manager/blob/v1.10.0/csi/util.go#L269-L300)

New archives persist both original digests. A legacy strict mismatch requires independently pinned source replay before CSI compatibility can be credited. For the existing Mosquitto quarantine, re-run `mqtt-diagnose` to record a separate immutable replay receipt tying the freshly cloned original snapshot UID, the already retained backup UID, the old strict anchor and the field-tested normalized digest. Then re-run `mqtt-qualify`. Old strict receipts and backup objects are preserved.

The two UID-bound qBittorrent scratch roles also accept the single-link Unix socket inode at `qBittorrent/ipc-socket`. Both digests include its path, socket type, mode, ownership, mtime and attributes. The verifier never opens the socket. In-flight IPC messages have no filesystem representation. A different socket path, multiple links, FIFO, device node or other special entry still blocks the proof.

### Independent Jellyfin configuration feed

The registered claim is `media/jellyfin-config-v2`. Jellyfin mounts it as
`/config` and overlays its separate data volume at `/config/data`. This
workflow covers the configuration claim, including its plugins and XML.
Keep the separate database and media recovery routes and their independent
disk-loss protection.

Use `../jellyfin-config.yml` from this directory with the normal inventory and
`-e jf_action=seed` to qualify a fresh frozen point. The isolated reader checks
the full filesystem and parses the restored `ServerConfiguration` document.
`-e jf_action=enroll` registers the same source UID for a dedicated daily
snapshot at 04:35 UTC. The systemd reader on node-0 checks at minutes 08 and 38
and reuses the immutable pending-point record across interruptions. It preserves
the AWS writer and uses the shared durable-operation lock and capacity policy.
Every captured configuration has its own native backup and isolated readback.
The application-data overlay, full service startup and media playback are
separate tests. The first seven-day history is earned from successful scheduled
independent captures. A seed never counts toward it.

The writer has capacity for 32 points. The receiver worker rotates verified local points. A missed capture, low
reserve or failed read stops progress and is visible through the existing
Prometheus Lease collector. Resolve the cause and use the enrollment command
to re-enable the same extra group if the source guard paused it. Retiring AWS requires verified retention, independent
readback and a separate per-writer billing baseline.
