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

Every five minutes the timer checks clock synchronization, registers the first
observed scheduled success, and measures the most recent hour. At the first
due tick it checks the original 168-hour UTC window. Temporary query failures
retry at most hourly. A conclusive result survives reboots and later Prometheus
retention expiry. If the original interval expires without evidence, the gate
records an inconclusive result. It preserves the original baseline on failure
or CronJob generation change. A fresh current window and a passing original
week are both required for the published readiness flag.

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
