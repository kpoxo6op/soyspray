# Seven-day Immich home backup freshness check

Run from the repository checkout on platt. The script travels over the normal
inventory SSH connection, runs on node-0 and returns aggregate metadata. It
reads the Kubernetes API and existing in-cluster Prometheus. The live stack
reported a 60-second scrape interval and 15-day retention on 2026-12-03.

After Git promotion enables the 07/37 UTC schedule and the first scheduled
home Job has completed and been scraped, obtain a registration:

```sh
ssh -o BatchMode=yes ubuntu@192.168.20.10 'sudo -n python3 - register' \
  < playbooks/operations/recovery/home-feed/check.py
```

Keep the returned `registration` string in the pilot record. It contains only the
UTC minute, CronJob UID, Kubernetes generation and the first confirmed schedule
slot. The script checks the bootstrap Job's actual controlling UID. Preserve the
same registration across checks. A recreated or edited CronJob needs a new
registration and a new observation window.

```sh
ssh -o BatchMode=yes ubuntu@192.168.20.10 \
  "sudo -n python3 - inspect --registration '$registration'" \
  < playbooks/operations/recovery/home-feed/check.py
ssh -o BatchMode=yes ubuntu@192.168.20.10 \
  "sudo -n python3 - verify --registration '$registration'" \
  < playbooks/operations/recovery/home-feed/check.py
```

Set the shell variable to the exact metadata string emitted by `register`.
Run `verify` after exactly 168 elapsed hours and before Prometheus evicts the
start of the window. Later runs still check the original seven UTC days.
`inspect` reports interim evidence. A passing seven-day verdict requires all
10,081 UTC minute boundaries, including both endpoints. Missing metrics,
generation changes and insufficient elapsed time cannot produce a passing verdict.

The checker queries raw KSM samples in 12-hour chunks. It checks the active
CronJob schedule and source start metadata at every scrape. A new recovery
point requires start time, completion time, succeeded count, a true Complete
condition and the CronJob controller owner, all in the same exporter scrape.
Manual Jobs and unfinished Jobs cannot advance the point. The Job start
precedes the paired database dump and gives a conservative source time. A
previously observed success can cover later unfinished runs even when the
CronJob history limit deletes its Job.

The report includes the highest age bound in seconds across all scrape and
minute boundaries, including just before a newly completed backup was first
observed. The gate requires a bound strictly under 3,600 seconds. Scrape
intervals over 90 seconds or absent required samples make coverage unknown.
Expected 07/37 slots without an observed success are counted separately. A slot
still running at the end of the window is included in that count.

This measures scheduled paired Immich Job freshness. A separate exact-snapshot
restore with the independent reader proves recovery of the database and
originals. Measure receiver free space and growth at the receiver. This check
does not measure physical durability, RTO, capacity or coverage for Longhorn,
CNPG, node-local data or CouchDB.

## Unattended operation

Install the collector once on node-0 from the delivered revision. This uses
systemd, Python, the local Kubernetes API and Prometheus. Recurring checks run
without a model, an AI API, an external scheduler or AWS access.

```sh
ansible-playbook -i inventory/soycluster/hosts.yml --check playbooks/operations/recovery/home-feed/install.yml
ansible-playbook -i inventory/soycluster/hosts.yml playbooks/operations/recovery/home-feed/install.yml
```

Every five minutes the timer checks clock synchronization and measures the most
recent hour. Each observation attempt starts at a separately registered scheduled
success. Its due check measures that same 168-hour interval. The existing limits
still require every UTC minute boundary, raw scrape gaps of at most 90 seconds
and a conservative recovery-age bound strictly below one hour. A healthy latest
hour and a passing fixed week are both required for `week_ready`.

An interior scrape gap, invalid scrape, or measured age violation can close a
window early. The collector requires the same defect in a second successful
read of the exact interval at least ten minutes later. A temporary query or
network failure leaves the original registration in place. A corrected later
sample clears the original suspicion. After an offline interval the collector
can check one additional historical hour per tick to recover missed evidence.
A full-week query and historical confirmation do not run together on one tick.
An interval that exceeds the 15-day retention limit closes as inconclusive.

After closure the published health remains failed until a full recent hour has
recovered and a fresh scheduled Job passes registration. If the CronJob identity
or generation changed, registration instead requires a verified Job scheduled
after that change was detected. The new attempt starts at its observed UTC
minute with zero time credited from its predecessor. Readiness remains false
for at least seven more days. Capacity, clock and heartbeat checks still apply.
Native Job receipts alone cannot replace missing scrapes under this gate.

A closed attempt is retained root-only in `closed-window-N.json`, with its
registration, baseline, verdict and both historical measurements when applicable.
The collector never overwrites that receipt. The original `week.json` stays
available; later full-week results use `week-N.json`. The state file records the
active registration, pending confirmation and retry deadline across restarts.
The published report includes the active attempt number and due time, and
signals `retry_pending` while a closed attempt waits for a valid replacement.
The first successful window remains usable within its CronJob generation while
current health is good.

Node-0 keeps `state.json` and `week.json` root-only under
`/var/lib/soyspray-home-feed` and atomically publishes aggregate
`published.json` there. Before promotion, verify the file exists after a
timer tick and the node-1 restore installer has created
`/var/lib/soyspray-home-executor-public/restore-status.json`. The paired
writer's Git promotion enables both ten-minute status CronJobs. Each mounts
only its own node's aggregate file read-only and has no service account token.
They start no backups and cannot change the writer or receiver.

An expired node-0 heartbeat (15 minutes), a failed freshness check or a failed
week makes the feed status Job fail. The node-1 status Job checks the age of the
last independent restore (8 days), leaves 100 minutes after a failed attempt
for the scheduled retry, and allows eight days for the initial weekly restore.
The existing Job failure rule reports failed checks. Additional Prometheus
rules report a stale observed paired backup and missing status schedules after
promotion. Inspect the native service journal and private summaries on the
corresponding node. These jobs can never trigger an AWS cutover.

The same tick verifies the Seagate mount's UUID, model and USB transport,
the exact 16-GiB receiver file, its backing loop and LUKS mapper UUID, and the
mounted device IDs before publishing filesystem capacity. A missing or different
mount fails closed. The operator threshold is **20% available to non-root on
each filesystem**. The aggregate includes available, used and total bytes plus
the observed change since the previous daily reference. These are filesystem
measurements; the outer filesystem also contains the existing media and the
preallocated receiver file. Low space raises a native monitoring failure. The
checker never deletes objects, prunes the repository or changes retention.
