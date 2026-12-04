# Small application files on Seagate

Six specific node-0 claims use the existing digest-pinned Restic 0.18.1 image
in a local container without networking. Each daily job validates the original
Longhorn handle and UID, Bound PVC/PV, healthy volume, ready owning pod, node
and exact CSI device mount. It opens the mount by directory descriptor.
It stages a bounded PAX tar in RAM and rejects changes to any entry's inode,
type, owner, permission bits, size, nanosecond mtime or ctime during the read.
A directory descriptor and no-follow opens bound every source operation.
The root filesystem lost+found is excluded. Other mounts, links, unexpected
devices, xattrs or oversized trees stop admission. An active qBittorrent Unix
socket is represented by its type, owner, mode, path and mtime in the root PAX
header. Its transient messages cannot be restored, and qBittorrent recreates
the socket on startup.

Original claims and area verified by the current jobs:

| Original claim | Recovered input exercised |
| --- | --- |
| qbittorrent-config | Complete preferences and session files. Reopens actual preferences, records transient socket metadata. Downloaded content lives elsewhere. |
| lazylibrarian-config | Reopens config.ini and the actual SQLite database. Checks schema, integrity and foreign-key constraints. |
| lazylibrarian-books | Records all library files present for this separate claim. An empty recovered tree remains an empty library. |
| booklore-config | Reproduces the separate configuration PVC including an empty tree. |
| booklore-data | Reproduces all files on the asset PVC. BookLore's MariaDB and the separate books/downloads volume need their own evidence. |
| zigbee2mqtt-data | Reopens real configuration YAML, coordinator backup and network-key structure, JSONL device database and persistent state. Coordinator hardware and an actual radio re-pairing require a separate exercise. |

The LUKS identity and backing inode checks guard the shared Seagate lane.
Inside it a private Restic repository uses a locally generated opaque password
in the same encrypted filesystem. Independent LUKS recovery material unlocks
both. Every verification reopens the repository read-only, matches the tag,
retrieves the exact snapshot, checks the complete source tar hash, reconstructs
files in private RAM and performs the source-specific checks. The archive
preserves original PAX permissions and timestamps. The verifier deliberately
extracts with private permissions. No payload, temporary copy, keys, cache or
scheduler resides on the operator's computer.

Use the normal operator rollout:

```sh
ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu -b \
  playbooks/operations/recovery/small-app-points/rollout.yml -e small_action=activate
```

Separate timers run on node-0 at 06:03, 06:11, 06:19, 06:27, 06:35 and 06:43
UTC in the playbook source order. Failed dates have two hourly retry
opportunities. A committed Restic point can be reverified with no new backup.
Each successful readback records a durable receipt and a source-age Lease.
Individual age alerts fire at 26 hours. Query the per-source receipt on node-0
with `sudo python3 -EsB /opt/soyspray-small-app-points/points.py status CLAIM`.

Admission allows 32 concurrent daily points per source. Admission caps each source at
16 MiB of regular files, each tar at 24 MiB, each tree at 2,048 entries and
the entire repository including overhead at 512 MiB, with an extra 48 MiB
margin at admission. Existing receiver writers, Redis and Vaultwarden retain
their reserved headroom. A moved pod, altered identity, unsupported filesystem,
capacity limit or changed data fails closed. The receiver's separate home-retention timer maintains 30 verified UTC daily points. A failed attempt that recorded a source intent, lost
the snapshot and saw a changed source stays visible as a gap for that date.
Pause an individual timer to end enrollment without deleting its snapshots.

For a lost cluster, unlock the surviving Seagate LUKS volume with the
independently held recovery material, and mount ext4 read-only with journal
replay disabled on a private recovery host. Under .soyspray-small-app-restic-v1
mount the repo directory read-only as /repo and its access file as /key in
the pinned, offline Restic container. Run `restic --no-cache --no-lock -r
/repo --password-file /key snapshots --json --host node-0-small-apps --tag
CLAIM-YYYYMMDD` and match the single snapshot ID against the per-date receipt.
Use the same options and `dump SNAPSHOT /point.tar` to a bounded private
destination on the recovery host. Its SHA-256 must equal the corresponding
intent's digest. Extract with fileset.extract and run checks.check in empty
private scratch before restoring any application. Preserve the original media.
Historical AWS protection and the other PVCs are separate cutover decisions.
