Each enabled native recovery worker is observed on its own host every five minutes, using its installed code and the existing kube-state-metrics Lease collector. Only `soyspray-home-{boys,mqtt}-*` Leases in `monitoring` are written. An unavailable observer, failed/suspended source or worker, loss of fresh independent capture, and seven-day count/time runway each have a Prometheus alert. Existing local/AWS backups are never written by this monitor. The source Lease stores the real UTC source timestamp. Mosquitto has no source timestamp until its first independently scheduled, restored and broker-qualified point. The first missing-source alert becomes eligible 75 minutes after the first scheduled capture. A present daily point is evaluated against 24 hours. Physical-capacity refusal makes the worker fail; it does not silently renew scheduler health. The source freshness alert uses the retained last-known timestamp if the monitor stalls.

After both real streams are enrolled, install on their registered hosts and publish the GitOps rules from the same revision:

```sh
ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu -b \
  playbooks/operations/recovery/longhorn-home/monitor/enable.yml -e home_watch_enable=true
```

Check `kube_lease_renew_time{namespace="monitoring",lease=~"soyspray-home-.*"}` and `/api/v1/rules` in the existing Prometheus instance. No synthetic production alerts are fired during verification.
