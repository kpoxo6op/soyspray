# Vaultwarden half-hour recovery on Seagate

Node-0 reads the single registered running Vaultwarden container. The pinned upstream
backup command opens SQLite read-only and makes a transaction-consistent snapshot in
the production container's private tmpfs. The worker captures every other ordinary
data file with a stable before/after inventory. WAL is included through SQLite's
snapshot. The original signing key and encrypted attachments stay in the guarded
recovery environment. The stock service and its AWS Longhorn jobs continue.

The independently mounted Seagate lane holds content-addressed 256 KiB chunks and
a write-once manifest per UTC half-hour. Each point is reconstructed, SHA-256
verified and checked for SQLite integrity, foreign keys, users, encrypted records,
the signing key and all encrypted attachments. The first point and daily rotating
oldest/newest audit start the pinned stock server in a dedicated deny-all namespace
on node-1, with no account token, external services, persistent volume or swap-backed
data directory, and require HTTP 200 from its loopback endpoint. This verifies
server startup and linked encrypted files. Human master-password unlock remains a
separate test. The isolated boot uses local connection settings, including a
private CONFIG_FILE, to prevent contact with production integrations.

Install or resume through the normal operator path:

```sh
ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu -b \
  playbooks/operations/recovery/vaultwarden-points/rollout.yml -e vw_action=activate
```

Systemd runs at minutes 06 and 36 UTC with two retry opportunities per half-hour
and a separate 17:21 UTC application audit. Immutable receipts allow the worker to
resume a stored manifest without a second production capture. The capture age and
application audit are published through Kubernetes Leases with Prometheus alerts.
On node-0, `sudo python3 -EsB /opt/soyspray-vaultwarden-points/points.py status`
shows the first and last measured slot, allocated bytes, largest conservative
recent recovery age and whether seven days have been observed below one hour.

Admission is bounded at 1,536 stored points, 16 MiB per input
and 1 GiB allocated to this archive. Admission also preserves existing Longhorn
writer reservations and the receiver's floor. Each slot is usable independently
from retained chunks. Reaching a limit stops admission and the age alert fires.
A separate home-retention timer keeps 30 daily boundaries, the latest 48 points
and the last seven days of continuous application proof. It removes only manifest-bound
chunks unreferenced by every remaining point. Capacity and freshness failures raise alerts. The operator can stop the two new timers
independently while retaining all points and the legacy AWS schedule.

For complete cluster loss use the existing independent Seagate LUKS recovery
material on a separate offline machine. Follow the native receiver recovery
procedure to unlock the original image read-only and mount its verified inner ext4
read-only with journal replay disabled. Stage this directory's `archive.py`,
`offline.py` and the existing Longhorn mirror's `bridge.py` on that host.
Disable swap and prepare an empty root-owned 0700 directory under /dev/shm. Run
`python3 -EsB offline.py MOUNT YYYYMMDDHHMM /dev/shm/PRIVATE-DIR` as root.
The utility verifies the read-only filesystem and source identities and every
content digest before unpacking. Use the normal reviewed blank-host application
procedure to check the database and start the pinned image on its disposable
copy. The approval to run the live rehearsal used an independently isolated
node-1 application, and the active source stayed on node-2. Physical loss of
the only Seagate removes this local copy.
