# Prove local CNPG point-in-time recovery

Run this deliberate Ansible operation from the Soyspray checkout. It tests one live database from a newly seeded home archive. Authentik and Immich keep their production AWS archive, schedules and 30-day and 60-day recovery windows throughout. A successful drill proves one post-base WAL replay point. Establishing recurring operation, the full recovery window and a measured five-minute recovery point objective requires separate deployment and observation.

```bash
source soyspray-venv/bin/activate
ansible-playbook -i inventory/soycluster/hosts.yml \
  --user ubuntu --become --become-user=root \
  playbooks/operations/recovery/cnpg-home/pilot.yml --check -e cnpg_database=authentik
```

Repeat with `cnpg_database=immich`. Check mode runs the source, scratch capacity and archive health checks on node-0. It reports aggregate PGDATA bytes. The operation sends no database rows, credentials or backups to the controller.

## Receiver prerequisites

Each source needs a separate 24 GiB physically capped, encrypted Seagate volume and S3 service on node-0. Before enabling a CNPG source, the receiver owner verifies the backing file, Seagate identity, disk reserve and independently recoverable decryption keys. The pilot checks the exact mapper, size and remaining filesystem space. The first 16 GiB Restic receiver remains separate.

| Source | Source namespace | Restore namespace | Dedicated bucket | HTTPS port | Receiver lane |
| --- | --- | --- | --- | ---: | --- |
| Authentik | authentik | cnpg-home-drill-authentik | cnpg-authentik-home | 9445 | authentik |
| Immich | postgresql | cnpg-home-drill-immich | cnpg-immich-home | 9446 | immich-cnpg |

The endpoint address is `192.168.20.10`. Each lane mounts `/dev/mapper/soyspray-seagate-<lane>` at `/run/soyspray-seagate-<lane>/data`. The receiver owner supplies immutable credentials in root-owned private files `/etc/soyspray-seagate-<lane>/cnpg-writer.json` and `cnpg-reader.json`. They contain `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION` and the PEM certificate bundle in `ca.crt`. Do not reuse the Immich Restic or AWS identity. If access checks pass, the play creates or verifies a dedicated drill namespace and scoped immutable Secrets directly on node-0. The writer is in the source namespace; the independent reader is in the drill namespace. A conflicting existing Secret or namespace stops the operation.

Grant each identity bucket location and the bucket/list operations its installed Barman client requires on the single dedicated bucket. Limit object actions to `archive/home-<source>-<run>/*`. Grant the reader GetObject only. The writer needs GetObject, PutObject and multipart support including listing parts and aborting incomplete uploads. Validate region discovery, bucket HEAD, list, multipart, range GET and policy enforcement with disposable synthetic objects using the same endpoint. Check read-only credentials reject writes, deletes and multipart starts, and check neither identity can read the other source. The proof checks TLS, distinct identities, scoped listing, a fresh server prefix, denial of a synthetic object GET from another bucket and the separate active Restic service on port 9443. The reader must receive HTTP 403 for a conditional zero-byte PUT in its own prefix. Each probe uses a fresh random name. If a misconfigured receiver accepts a probe, the proof stops and preserves the synthetic object for investigation. It has no retention job. Pilot archives remain for investigation and do not require DeleteObject for retention.

## Run a bounded proof

With the receiver prerequisites verified, omit `--check` from the invocation above and supply `-e cnpg_action=prove -e cnpg_run=<fresh-id> -e cnpg_verified_budget_gib=24`. The ID starts with a letter and uses up to twelve lowercase letters/digits. Never reuse an archive identity. Run after pushing the reviewed operation. Only one database pilot runs at a time.

1. The play checks the production PostgreSQL system identifier, Cluster UID, pinned archiver configuration, health and WAL sender headroom. It records the permanent replication-slot set, exact daily ScheduledBackup UID and spec, and latest completed schedule-owned AWS base. At the end, it compares those against the preserved slot set and schedule and requires a current, non-regressing success timestamp. It checks node-2's Longhorn SSD for a single disposable strict-local replica, using current reservations and over-provisioning. It rejects a default backup group that could enroll scratch PVCs.
2. A single native sibling streams a `pg_basebackup` and WAL from the local production primary using its existing managed TLS replication client identity. No permanent upstream slot is requested. The network policy permits the production PostgreSQL connection, cluster management and the local archive endpoint. No AWS archive is an input. Production incurs a local base read, WAL sender and disk/network load.
3. The designated primary must remain in recovery, stream without a permanent upstream slot, and report `archive_mode=always`. A named native Barman backup must finish on that instance, with the sibling's UID. The operation uses the matching PostgreSQL pg_waldump inside the standby to select an actual record starting strictly after the base end, fully contained in WAL already archived locally on the same timeline. It waits up to 30 minutes for a suitable sealed record. It does not create a restore point or switch WAL on the production database.
4. The operation measures the cloned PGDATA, removes its scratch sibling and waits for its PVC to be released. It sizes the restore from that measured clone using the same margin, prefers the independent node-1 SSD when it fits, and otherwise reuses the released node-2 SSD. It verifies the actual node and physical replica of both disposable PVCs. The isolated CNPG cluster is created in the drill namespace. The drill has a local-only external archive, reader credentials, a fixed base ID, LSN and timeline. A SQL probe requires completed recovery, replay through the target, the expected database system identifier and a nonempty application relation. No application rows appear in the output.
5. Cleanup runs after success or failure and checks resource labels and Kubernetes UID preconditions. It removes disposable objects and waits for scratch claims to disappear. Production objects, the receiver archive, provisioned identities and the drill namespace remain. If a process is killed or the API is unreachable, check existing scratch objects, then rerun with the same source and run ID and `-e cnpg_action=cleanup`. Each wait has a deadline; a deadline, remaining PVC or changed source timeline fails the proof. A disconnected and unslotted replica can fall behind the available source WAL; clean up and start a fresh proof in that case.

PGDATA includes on-disk WAL. The scratch PVC uses measured source PGDATA plus the larger of 25% or 1 GiB, rounded up to whole GiB with a 3 GiB floor. Only one strict-local scratch claim is needed at a time. The observed restored database size, allocated scratch size and verified host are saved in the PITR receipt. The archive stays on the separate node-0 Seagate. Confirm capacity again at execution. Each 24 GiB lane must have free filesystem space of at least twice the scratch size before a pilot. Size the ongoing archive using completed-base bytes, actual WAL/day, 30/60-day retention, an extra base before each retention boundary and maintenance headroom.

Before a production change, perform an isolated restore after a real timeline change as well as the ordinary post-base proof. Test archive-key recovery on another machine, observe repeated base/WAL completion and elapsed restore time, and check the recoverable time range and freshest replay point against both existing guarantees. A single attached Seagate shares the home's loss domain.

[CNPG 1.27 replica, backup and TLS behavior](https://cloudnative-pg.io/docs/1.27/replica_cluster/). [Replica archive mode in the installed controller](https://github.com/cloudnative-pg/cloudnative-pg/blob/v1.27.0/pkg/postgres/configuration.go#L723-L733). [Barman Cloud v0.15.0 selects its archive from the Cluster](https://github.com/cloudnative-pg/plugin-barman-cloud/blob/v0.15.0/internal/cnpgi/instance/backup.go). [CNPG recovery targets](https://cloudnative-pg.io/docs/1.27/recovery/).

## Isolated verification on node-1 memory

For a retained local base that fits the measured 3 GiB restore budget, use `ram-proof.yml` with the same inventory, connection flags, database, run and base. Start with `--check`. This route runs the native CNPG recovery job and SQL replay check on node-1's unswapped memory. It uses an empty private tmpfs and reserves a 4 GiB memory request and limit and a 750m CPU limit for PostgreSQL. It requires 16 GiB available both on the host and against scheduler requests, zero swap, a Ready node and no memory, disk or PID pressure. Production remains online. Archive traffic is read from the encrypted receiver.

```bash
ansible-playbook -i inventory/soycluster/hosts.yml --user ubuntu --become \
  playbooks/operations/recovery/cnpg-home/ram-proof.yml --check \
  -e cnpg_database=immich -e cnpg_run=decimma -e cnpg_base=20261203T021620
```

For a base in the running continuous archive, add
`-e '{"cnpg_continuous_archive":true}'` and use a fresh scratch run ID.
The reader uses the continuous Barman server name. Restore resources and cleanup
use the separate scratch identity. Supply the completed native backup ID as
`cnpg_base` and verify both the PostgreSQL recovery stop and scratch release.

The fixed root-owned directory `/run/soyspray-cnpg-ram-slot` is an atomic host-wide claim. An overlapping or interrupted invocation cannot reserve a second filesystem. PostgreSQL records the recovery stop in the promoted timeline history. The SQL gate verifies the source system, application row, exact parent timeline, the inclusive stop on the selected record and the later fork location. It also checks the transient replay LSN when PostgreSQL supplies it after restart. The PV and PVC prebind each other and select only node-1. The unique local PV subdirectory is created inside the tmpfs; its underlying mountpoint is empty. A reboot removes the only usable path. The bounded archive and isolated database check must succeed before the standard receipt can be recorded. The play verifies release of the cluster, pods, claim and exact PV, then checks the mount identity and absence of kubelet bind mounts before unmounting. If cleanup encounters a foreign resource or fails to establish release, it leaves the mount for inspection. After interruption, inspect the slot’s exact mount source, the run token and the Kubernetes resources. An unmounted, empty, root-owned slot left by interrupted preparation can be removed with `rmdir` only after confirming that the preparer exited and the slot has no workloads or bind references. A live mount requires the matching token and guarded release. Never recursively clear a slot. The static storage class has no provisioner. Continuous standbys and scheduled historical drills retain their own storage placement and eligibility gates.

## Missing first WAL on a streaming standby

A streaming clone can complete a native base before archiving the first WAL segment required to restore it. The pilot checks every local gzip key from the catalog's begin WAL through the selected post-base target, for up to 64 contiguous 16 MiB segments on the same timeline. It can bootstrap exactly one missing first segment. Any interior gap blocks the drill. A completed isolated PostgreSQL replay and application check are still required to earn a recovery receipt.

After checking whether an interrupted job already completed, inspect the matching retained base from the checkout. Use the normal inventory, SSH user and privilege flags above.

```bash
ansible-playbook -i inventory/soycluster/hosts.yml --user ubuntu --become \
  playbooks/operations/recovery/cnpg-home/pilot.yml --check \
  -e cnpg_database=authentik -e cnpg_run=decauthb -e cnpg_action=repair-first-wal \
  -e cnpg_base=20261203T023155 -e cnpg_wal=0000001C00000076000000AB
```

For Immich the matching values are `immich`, `decimma`, `20261203T021620` and `000000070000001A0000001B`. Check mode reads the live source, object metadata and the bounded native encoding. The source stays online. The original read-only restore job may still exist. A real repair uses the same arguments without `--check`. The controller only receives aggregate diagnostics.

The source must still have the exact closed segment on the same primary timeline. PostgreSQL validates every record from the first long header through the terminal SWITCH, and the program checks the binary header and whole-file SHA-256 against the native Barman gzip. The writer uses a single local TLS PUT with `If-None-Match: *`. A separate reader decompresses the stored object and validates that hash before recording the result under `/var/lib/soyspray-cnpg-home` on node-0. An already-present object must pass the same readback. WAL stays in the database pod and node-0 memory. The code requires the reviewed Barman sidecar image, 16 MiB geometry, a dedicated capped encrypted lane and free space. Recycled WAL, other segment layouts and changed timelines require a fresh pilot/archive or separate investigation.

For timelines greater than one, PostgreSQL also needs the exact native timeline history. Use `cnpg_action=repair-history` with the same source, run and base and `cnpg_history=0000001C.history` for Authentik or `00000007.history` for Immich. Check mode verifies the original system, current timeline, file digest, ordered ancestor timelines and fork positions through the base. The real operation conditionally creates the native gzip under the server's WAL prefix and compares the independent reader's bytes. Regular base coverage checks include this history. The first continuous base can bootstrap its verified history from the original healthy source.

After repair, check whether the earlier owned restore succeeded and whether its driver wrote a proof receipt. For a new drill on the same archive, use `cnpg_action=prove-existing` with the same database, run and base. First verify prior runner termination, collect its outcome and clean up only owned scratch resources if present. The drill namespace must be empty. The continuous worker admits a catalog only after checking the required first-to-last segment range for each new, source-owned completed base. Its inaugural base alone can bootstrap a missing first segment. A failed verification leaves a local service failure for the next guard tick to recheck. Historical drills recheck the selected base at restore time. For an older timeline, the drill also requires the original root-protected history repair receipt for that exact base and system, validates the archived history again, and matches its digest to the earlier independent readback. Missing or altered evidence fails closed. This does not permit a target across a timeline transition or prove recovery without the isolated restore.

## Finish a restore from an existing pilot base

If a named local base completed but its scratch restore was interrupted, use the same source and original run ID with `-e cnpg_action=prove-existing -e cnpg_base=<YYYYMMDDTHHMMSS>`. Start with `--check`. That entrypoint uses the dedicated immutable local read identity, verifies the named base's Barman status, source PostgreSQL system identifier, timeline and end LSN, checks the local archived WAL object, and selects a complete post-base record. It reports the proposed target without starting a cluster. The selector looks in at most three adjacent gzip-compressed WAL segments starting with the base end. It requires matching recent source WAL still accessible for bounded decoding. A missing segment, a recycled WAL file or an invalid catalog fails the check.

Omit `--check` after validation to perform the isolated recovery from that exact base via the local reader, verify the restored PostgreSQL system and application table, release only its scratch resources, and record the receipt. The operation never creates a new source standby or uploads another base. Source and backup content stay on the nodes.

## Continuous parallel archive

After a successful source-specific canary, the optional continuous operation maintains one unslotted streaming standby per source, one immediate local base followed by daily Barman bases, local WAL archiving and a weekly isolated SQL recovery drill. Native CNPG controllers and node-0 systemd timers perform all recurring work. Successful canaries write a root-only receipt after cleanup and production invariants pass. A new activation requires a receipt for the same source UID, system identifier and receiver from the previous 24 hours.

```bash
source soyspray-venv/bin/activate
ansible-playbook -i inventory/soycluster/hosts.yml --user ubuntu --become \
  playbooks/operations/recovery/cnpg-home/steady.yml --check -e cnpg_database=authentik
```

Use `cnpg_database=immich` for the other source. Following a reviewed merge and the successful pilot, omit `--check` and add `-e cnpg_steady_action=activate` to opt in to a single source. `cnpg_steady_action=drill` runs an on-demand historical drill; it needs two completed local bases. `cnpg_steady_action=pause` suspends this source's local schedule and hibernates the owned standby, leaving its PVC and all archives intact. Activation refuses to restart a paused source. Investigate its recorded reason and validate the source timeline and physical capacity before planning resumption, especially after a streaming gap.

A dedicated single-replica strict-local Longhorn StorageClass uses node-2's SSD for the reproducible standby and node-1's SSD for the weekly restore. The Seagate disk stores the encrypted archives. At the first inspection the three nodes had 5.64, 5.64 and 9.64 GiB of allocatable Longhorn capacity respectively. A retained 1 GiB Longhorn canary subsequently reduced node-1 to 4.64 GiB. The measured standby claims were 5 GiB for Authentik and 3 GiB for Immich. Each activation checks logical scheduling headroom including physical free-space reserve. Each historical drill sizes its clean node-1 scratch against both the measured restore receipt and current database files outside the production WAL spool, with the same margin. If that quota does not fit, it stops rather than deleting another test or moving the restore to the receiver node. The worker verifies the actual PVC and physical replica placement at runtime. A node-2 outage interrupts new home capture until the local standby is recovered. AWS stays independent.

The every-minute guard records free space, exact source and archive WAL segments, sampled unarchived age and native catalog recovery times. On an idle server, a bounded local WAL decode can prove that the entire unarchived suffix contains only complete RUNNING_XACTS or CHECKPOINT_ONLINE records. The guard reports that state separately and preserves the actual archived frontier. Any gap, application or unknown record, recycled file or undecodable suffix remains unverified. An outstanding unverified source segment observed for five minutes, a failed first base after one hour, or no completed home base in 25 hours fails the local systemd service and leaves a journal entry. A full five-minute RPO remains an operational target. Sampling introduces up to one interval of uncertainty. A gap of five minutes between successful source samples records the unknown interval, alerts locally and restarts the observed-RPO window after recovery. An observed lag of five minutes also resets it. The window begins only after a verified base and a healthy sample. Check `systemctl --failed` and `journalctl -u soyspray-cnpg-home@authentik.service` on node-0. Monitoring does not send messages. A missing receiver, falling free space, changed timeline or an unexpected permanent replication slot latches the home standby into hibernation and suspends its home backup schedule. The receiver floor is the larger of 6 GiB and the standby PVC size plus 2 GiB. The worker also guards the standby's own PGDATA free space. The separate physical 24 GiB bound remains effective if the watchdog is unavailable.

The weekly drill uses a second completed base's WAL location as a historical target for its predecessor, restores onto a clean node-1 scratch PVC and verifies the expected application table and LSN. During ramp-up it selects the oldest available pair. When enough bases exist it chooses a target at or before the 30-day Authentik or 60-day Immich boundary. Inspect `/var/lib/soyspray-cnpg-home/<source>-continuous.json` for the native catalog and latest samples and `<source>-historical.json` for the successfully tested target age and restore time. A sampled age or one successful drill does not prove intervening WAL continuity after a timeline change. The writer and reader have no archive-delete capability. The separate local maintenance identity and guarded retirement of full bases and WAL are documented in [home retention](../home-retention/README.md#secondary-archives-and-barman). Source capacity and historical drill receipts gate AWS retirement.

The minute guard records the actual free bytes above the lane's stop reserve and freezes one summary per fully observed 24-hour interval. Each summary includes the peak additional physical allocation seen in that interval. A gap of five minutes discards the partial interval and starts a fresh observation sequence. The latest verified base gets one bounded local metadata LIST for its stored size. Capacity forecasts require seven complete consecutive days with positive growth and a qualified first recovery point. The guard divides current headroom by the highest rate observed in those seven days. It alerts when projected time to the physical floor falls below the remaining initial recovery window or seven days, whichever is longer. This projection triggers a local warning only. Real free space controls the protective stop. The bounded daily samples and per-base sizes are available in the source's continuous JSON state on node-0.


## Authentik source-offline recovery proof

Run the registered 3 December Authentik archive proof while production PostgreSQL
is unavailable. It uses the existing Kubernetes control plane, the independent
Seagate reader and the registered host escrow. From the operator checkout run
`ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu -b --check playbooks/operations/recovery/cnpg-home/offline.yml`.
Omitting `--check` performs the isolated restore on node-1, then releases the RAM slot.

This incident entry restores base `20261203T040912` through the terminal SWITCH
record in the E3 WAL segment of timeline 28. The later base provides a second
catalog record for the interval. The proof checks the base payload, timeline
history and all 36 closed segments through E3, decodes the terminal WAL with
the pinned PostgreSQL image, and requires the restored database to report
the exact replay stop and an Authentik application row. The receipt in
`/var/lib/soyspray-cnpg-home/authentik-offline-<token>.json` is published
after release of the disposable Kubernetes resources and the 3 GiB RAM mount.
Production service recovery, the 30-day policy window and subsequent
transactions each require separate evidence.

## Post-repair Authentik proof

After all production database instances are healthy and the existing home standby has resumed streaming and archiving, run the one-shot from the reviewed checkout. Supply the observed UTC readiness boundary and original source timeline. Check mode inspects the live source, the receiver reserve and the node-1 RAM slot.

```sh
ansible-playbook -i inventory/soycluster/hosts.yml playbooks/operations/recovery/cnpg-home/fresh.yml \
  -e cnpg_repaired_after=2026-12-04T08:03:31Z -e cnpg_expected_tli=28 --check
ansible-playbook -i inventory/soycluster/hosts.yml playbooks/operations/recovery/cnpg-home/fresh.yml \
  -e cnpg_repaired_after=2026-12-04T08:03:31Z -e cnpg_expected_tli=28
```

The proof selects a completed daily home backup started after the repair. It validates the current ScheduledBackup UID, the owning home standby and timeline, and pins that exact Backup UID. If a new point is pending, retry after the daily job completes. This command leaves all production schedules and retention policies in place.

After base completion the proof records a transaction boundary, waits for an ordinary committed Authentik task log row and selects a closed WAL record beyond it. It verifies local base and WAL coverage, the exact PostgreSQL recovery stop and the same task log row in a read-only query on the isolated restored database. The restore uses the home reader and an exclusive 3 GiB tmpfs on node-1. Evidence is written under `/var/lib/soyspray-cnpg-home/authentik-fresh-20261204-*` on node-0. The final root-owned receipt requires scratch cleanup. The row identifier and contents stay inside PostgreSQL. A real login or token exchange requires a separate application check.

For the December 4 Authentik incident, use `incident-resume.yml` only after the old primary and both replacement quorum members are healthy on timeline 28. Pass the independently recorded SHA-256 fingerprints of the uncompressed E3 and E4 WAL segments as `authentik_wal_e3` and `authentik_wal_e4`. Inspect in check mode, then set `authentik_incident_action=resume` to wake the preserved standby. The play checks source and receiver headroom, existing identities and closed WAL. It restores the schedule only after catch-up and records the actual gap.

After the node-2 OS upgrade, recover each deliberately paused standby with
`node-maintenance.yml`. Supply its `cnpg_database`, a unique short `cnpg_run`
and the private pre-removal `cnpg_maintenance_capture`. The helper checks the
registered source, physical slots, timeline, receiver reserve, PVC, volume and
schedule. It wakes the standby and waits for streaming catch-up before taking
a new base. A node-1 SQL restore of that base and post-base WAL must pass before
the schedule resumes. The minute guard records the observation gap. A failed
or timed-out proof leaves the existing standby paused for investigation.

For a maintenance promotion that outlasted the primary's WAL retention, add
`-e cnpg_archive_catchup=true` to the node-maintenance play. The receiver
copies the bounded range between the private capture and the latest archived
segment from the production archive into an isolated local Barman catalog.
It checks the live timeline history, system ID and segment address, and reads
each immutable object back using the independent local reader. Only the
receiver reads the offsite origin. The retained standby temporarily reads
the local catalog alongside its normal streaming connection. The play restores
the original upstream before taking the new home base and testing that base on
node-1. The private maintenance receipt identifies every staged object.

For the explicit node-maintenance proof, an idle primary may have no WAL
record after the backup end. The receiver checks native replay and the local
archive first. If necessary, it creates a named PostgreSQL restore point and
switches WAL on that primary. This adds a WAL record without changing an
application table. To retry just the independent restore while the registered
maintenance job is waiting, use `prove-maintenance.yml` with its original
`cnpg_database`, `cnpg_run`, `cnpg_base` and `cnpg_continuous_archive=true`.
