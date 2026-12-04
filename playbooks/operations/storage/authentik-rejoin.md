# Replace the diverged Authentik standby

This operation applies only to Authentik serial 5 from timeline 27. Its replay passed the timeline 28 fork at `75/BD0000A0`. Kubernetes readiness alone cannot distinguish that standby from a working replica. The read-only SQL gates check the three database identities, the fork, the current primary and the surviving synchronous streaming quorum. Recovery evidence includes a completed native base within 26 hours, recent primary WAL archival and an independent source-matched home PITR in the preceding week.

Run the following from the approved, pushed revision with the inventory, repository Ansible environment and existing operator access. Keep other storage and PostgreSQL operators idle for the short replacement. The upstream CLI reads the Pod and issues the deletion in separate API calls. A simultaneous promotion or another operator replacing the target would invalidate its preflight.

```sh
ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu -b playbooks/operations/storage/authentik-rejoin.yml -e rejoin_action=plan
ansible-playbook playbooks/operations/storage/reserve-replica-capacity.yml -e authentik_rejoin_reserve=true --check
ansible-playbook playbooks/operations/storage/reserve-replica-capacity.yml -e authentik_rejoin_reserve=true
ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu -b playbooks/operations/storage/authentik-rejoin.yml -e rejoin_action=ready
ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu -b playbooks/operations/storage/authentik-rejoin.yml -e rejoin_action=replace
ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu -b playbooks/operations/storage/authentik-rejoin.yml -e rejoin_action=verify
```

Each dedicated SSD grants an additional 6 GiB of scheduling space to the replacement. All three original 6 GiB PGDATA volumes remain allocated. Each disk must retain more than 1 GiB of schedulable space and more than 50% physical free after the extra claim. The existing reservation playbook preserves this allocation on subsequent runs. The reservation step uses its existing operator kubeconfig. Stop if either a preflight or the checksum-verified CLI download fails.

The operation pins all three original PVC/PV identities, sets the retained serial 5 PV reclaim policy to `Retain` with an identity and version check, rechecks the target and records the attempt on node-1. The official CNPG 1.27.0 CLI removes the old Pod and detaches its PVC. The controller can join serial 6 on node-0 once the other two instances report status. Verification requires the original bound detached claim and retained PV, the healthy replacement's distinct claim, three active members and real streaming from primary 3 to both replicas. The original serial 5 data remains available for separately authorized forensic use. Never run the generic PVC-deleting standby rebuild for this case.

If interrupted, inspect the node-1 issue marker, the exact Pod/PVC and PV identities, membership and join status before considering any further operation. Verify can be rerun independently. A completed retirement cannot be reversed by reusing the old serial. Restoring the prior per-disk reservation would require enough scheduling room with both PGDATA volumes present.

[CNPG 1.27.0 keep-PVC implementation](https://github.com/cloudnative-pg/cloudnative-pg/blob/8b442dcc3d2390e891ec4a53fe576fe9936dfa08/internal/cmd/plugin/destroy/destroy.go#L39-L92) · [Controller join and serial allocation](https://github.com/cloudnative-pg/cloudnative-pg/blob/8b442dcc3d2390e891ec4a53fe576fe9936dfa08/internal/controller/cluster_controller.go#L996-L1003)
