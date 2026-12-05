# Home Assistant frozen daily source and verified Restic recovery

A separate native Longhorn snapshot job runs at 05:40 UTC on the original healthy,
UID-bound Home Assistant volume. It retains two of its own snapshots and reserves
space for the original AWS writer. The node-0 systemd worker runs at minutes 14
and 44 UTC and resumes interrupted operations from one immutable active ticket.

For a new captured snapshot the worker creates one 1-GiB full-copy scratch volume.
Only this disposable volume has a single replica, disabled data locality, the
local backup target and no recurring jobs. While Authentik is impaired admission
requires that node-2 cannot accept the volume and that the original runs on a
different node. The read-only attachment is on node-0. The outer disk is attested
by model, USB transport, exact ext4 UUID and root. Existing LUKS image/inode and
device chain checks protect the separate private key directory. Restic writes
the full frozen filesystem from a read-only bind into its own encrypted repository
on the Seagate with a 24-GiB limit, a two-GiB admission margin and protected
outer free space. This avoids resizing or interrupting the shared Longhorn lane.

The worker releases only the exact disposable clone by UID, verifies its deletion,
then independently restores the complete Restic snapshot with content verification
into private unswapped RAM. The repository and credential are read-only to this
isolated restore. It runs the maintained home_assistant_state function used by
make restore-check, checks the restored recorder SQLite database and queries its
actual states and events. No automation actions or physical devices are actuated.
The raw source, payload and integration credentials never enter the laptop.

Use the normal operator inventory and playbook with ha_action=seed, then enroll.
The seed uses a local source snapshot that previously fed the existing AWS
schedule. The independently scheduled source starts only after this restore
passes. The native cycle and its source Lease certify independent scheduled points.
Use the node-0 status command:

```sh
sudo python3 -EsB /opt/soyspray-ha-points/points.py status
```

On a separate private recovery machine attach only the surviving Seagate. Mount
the outer ext4 read-only without journal replay and unlock the original LUKS
receiver through the independently held recovery material. With the sealed inner
ext4 also read-only, the Restic repository is in .soyspray-home-assistant-restic-v1/repo
on the outer filesystem. Its opaque password and source receipts are in
.soyspray-home-assistant-registration-v1 on the sealed filesystem. Mount the
repository and password file read-only into the digest-pinned Restic container,
with networking disabled. Match the receipt to the immutable snapshot ID, run
restic restore --verify to empty private scratch, and use the maintained
application and recorder checks before pointing any real service at recovered data.

The scheduled cycle waits for the shared recovery lock within the existing 35-minute service timeout.
