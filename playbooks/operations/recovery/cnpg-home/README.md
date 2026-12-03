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

1. The play checks the production PostgreSQL system identifier, Cluster UID, pinned archiver configuration, health and WAL sender headroom. It records the permanent replication-slot set, exact daily ScheduledBackup UID and spec, and latest completed schedule-owned AWS base. At the end, it compares those against the preserved slot set and schedule and requires a current, non-regressing success timestamp. It checks free space and scheduled capacity on three eligible Longhorn disks, using current reservations and over-provisioning. It rejects a default backup group that could enroll scratch PVCs.
2. A single native sibling streams a `pg_basebackup` and WAL from the local production primary using its existing managed TLS replication client identity. No permanent upstream slot is requested. The network policy permits the production PostgreSQL connection, cluster management and the local archive endpoint. No AWS archive is an input. Production incurs a local base read, WAL sender and disk/network load.
3. The designated primary must remain in recovery, stream without a permanent upstream slot, and report `archive_mode=always`. A named native Barman backup must finish on that instance, with the sibling's UID. The operation captures a newer flush LSN on the original timeline and waits for that entire WAL segment to archive on Seagate.
4. The operation removes its scratch sibling and waits for its PVC to be released. It rechecks scheduling and creates one isolated CNPG cluster in the drill namespace. The drill has a local-only external archive, reader credentials, a fixed base ID, LSN and timeline. A SQL probe requires completed recovery, replay through the target, the expected database system identifier and a nonempty application relation. No application rows appear in the output.
5. Cleanup runs after success or failure and checks resource labels and Kubernetes UID preconditions. It removes disposable objects and waits for scratch claims to disappear. Production objects, the receiver archive, provisioned identities and the drill namespace remain. If a process is killed or the API is unreachable, check existing scratch objects, then rerun with the same source and run ID and `-e cnpg_action=cleanup`. Each wait has a deadline; a deadline, remaining PVC or changed source timeline fails the proof. A disconnected and unslotted replica can fall behind the available source WAL; clean up and start a fresh proof in that case.

PGDATA includes on-disk WAL. The scratch PVC uses measured source PGDATA plus the larger of 25% or 1 GiB, rounded up to whole GiB with a 3 GiB floor. Only one scratch claim at a time is needed on the independent existing Longhorn SSDs. Confirm capacity again at execution. Each 24 GiB lane must have free filesystem space of at least twice the scratch size before a pilot. Size the ongoing archive using completed-base bytes, actual WAL/day, 30/60-day retention, an extra base before each retention boundary and maintenance headroom.

Before a production change, perform an isolated restore after a real timeline change as well as the ordinary post-base proof. Test archive-key recovery on another machine, observe repeated base/WAL completion and elapsed restore time, and check the recoverable time range and freshest replay point against both existing guarantees. A single attached Seagate shares the home's loss domain.

[CNPG 1.27 replica, backup and TLS behavior](https://cloudnative-pg.io/docs/1.27/replica_cluster/). [Replica archive mode in the installed controller](https://github.com/cloudnative-pg/cloudnative-pg/blob/v1.27.0/pkg/postgres/configuration.go#L723-L733). [Barman Cloud v0.15.0 selects its archive from the Cluster](https://github.com/cloudnative-pg/plugin-barman-cloud/blob/v0.15.0/internal/cnpgi/instance/backup.go). [CNPG recovery targets](https://cloudnative-pg.io/docs/1.27/recovery/).
