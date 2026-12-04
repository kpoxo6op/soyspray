# Daily Redis application recovery on Seagate

Node-0 streams a stable view of the registered Redis multipart AOF over the normal
cluster API, directly into bounded RAM. The production pod performs sequential
reads, with a before/after inode, size and nanosecond ctime/mtime inventory. A
concurrent append or AOF rewrite cancels the capture. There is no BGSAVE,
replication client, password extraction, production pause or new Longhorn PVC.
The current manifest must name all active journal files and the archive can
contain only expected persistence files. Source reads are capped at 48 MiB,
with a 51 MiB tar bound.

Every date has one immutable gzip archive on the existing guarded, encrypted
Seagate filesystem. A protected eight-byte big-endian UTC capture timestamp
precedes each gzip stream. The independent reader verifies the complete object
digest and source identity, decompresses it, validates AOF manifest membership,
then opens the reconstructed data in the stock, digest-pinned Redis on node-1.
The test uses only RAM, a deny-all namespace, no account token, a Unix socket,
strict pre-start and post-start redis-check-aof and a nontruncating loader. It
checks all 16 databases and reads an existing value from each nonempty database,
reporting only aggregate counts. The restored test Pod is removed by UID.
A committed object is reused on retries, without rereading the source.

Run the normal operator entry point:

```sh
ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu -b \
  playbooks/operations/recovery/redis-points/rollout.yml -e redis_points_action=activate
```

The daily native timer runs at 05:05 UTC and retries at 05:20 and 05:35. The
source Lease advances only after a verified restore and has a 26-hour alert.
On node-0 use `sudo python3 -EsB /opt/soyspray-redis-points/points.py status` for
coverage. Admission allows 32 dates over 32 days, at most 16 MiB compressed per
date, preserving the existing lane reservations and the Vaultwarden allowance.
Retention exhaustion leaves existing points intact and the age alert fires.
Disable this one timer to stop new captures. Existing AWS historical points
and the separate migrated frozen Redis anchor remain usable.

If the cluster is lost, mount the surviving guarded LUKS image read-only on an
independent recovery machine per its runbook, using independent recovery keys.
In its private directory `.soyspray-redis-logical-v1`, check the registered
claim/volume/image identity, exact date's points/YYYYMMDD0000.json and SHA-256
of archives/YYYYMMDD0000.tar.gz (including the timestamp prefix). Compare that
prefix against the recorded Unix timestamp and decompress only the remainder
using the bounded verify.unpack function. Replay using the pinned Redis,
appendonly=yes and aof-load-truncated=no on disposable local RAM or private
scratch. Preserve the original archive and manifest.
