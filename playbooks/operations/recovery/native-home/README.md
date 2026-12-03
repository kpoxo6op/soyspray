# Bounded native Seagate pilots

The existing 16 GiB Immich Restic receiver on port 9443 is a prerequisite. Each native service uses another preallocated LUKS2 file on the same verified One Touch filesystem, a separate device mapper, service account, backend process, bucket and TLS listener. Only the selected service is provisioned. Caps include filesystem and SeaweedFS overhead.

| Profile | LAN HTTPS port | File cap | Exclusive bucket |
| --- | ---: | ---: | --- |
| longhorn | 9444 | 16 GiB | longhorn-home |
| authentik | 9445 | 24 GiB | cnpg-authentik-home |
| immich-cnpg | 9446 | 24 GiB | cnpg-immich-home |

A source can exhaust only its own file. The same disk, host and power remain a single failure domain. These limits cover staged verification. Production approval needs measurements across the retention window, available capacity during restore and proof that the recovery credentials survive a cluster loss.

From the repo root in its Ansible environment, the following preflight reserves the unallocated part of the 64 GiB staging plan and, as an example, 64 GiB more for media growth. An existing file earns capacity credit only when its physical allocation, root ownership, Seagate device, authenticated ownership marker and LUKS UUID match the expected profile. It additionally requires 20% of the filesystem to remain available and checks room for receiver memory limits.

```sh
ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu -b \
  playbooks/operations/recovery/native-home/provision.yml --check \
  -e native_lane=longhorn -e native_media_growth_gib=64
```

After reviewing the measured headroom, run that command without `--check` for the selected profile. Each service has a 1 GiB memory cap. The output reports available RAM, active receiver usage and startup memory. Before enabling another lane review measured idle and active backup usage and the health of existing workloads. Run the native pilots sequentially.

The backend uses the stage-one verified SeaweedFS binary. Each service binds in its own private network namespace. On startup the policy test checks bucket metadata, positive read/write and byte-range access, reader denial, multipart initiation and abort, and anonymous denial before its LAN socket opens. The LAN probe checks a 60-second presigned marker GET using the advertised host and port, rejects a modified signature, and checks other active receiver endpoints reject this lane's credentials. URLs and keys stay in node memory. Probe objects carry fixed, non-secret marker text under a reserved control prefix. The Longhorn writer can delete **any object under its own `longhorn/` pilot prefix**, including backup data. Native Longhorn needs object deletion for its backupstore operations, including lock release. Possession of that writer key puts the entire pilot history in scope. Native client accounts can enumerate their exclusive bucket. Object access is constrained to the native prefix. CNPG roles have no object-delete permission.

Use `playbooks/operations/recovery/longhorn-home/pilot.yml` after provisioning Longhorn. CNPG records are root-only `cnpg-writer.json` and `cnpg-reader.json` under `/etc/soyspray-seagate-<profile>/`. Each contains `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION` and `ca.crt`. The CNPG pilot owner installs them into the scoped namespaces. No production backup target or AWS policy is changed by this playbook.

For recovery from surviving media, read the stage-one escrow instructions. Each lane's `.soyspray-seagate-<profile>-v1/native.luks` has its own operator envelope beside it. Unwrap the original seed on a trusted recovery machine. Derive the lane seed using the common helper's HMAC with label `native/<profile>`. Derive `disk-key`, `writer-id`, `reader-id`, `writer-secret`, and `reader-secret` from that lane seed. Client IDs use the first 20 hex characters. Rebuild the pinned service against the recovered store and use the dedicated read role. A dry run or a reachable endpoint alone does not qualify as a successful application restore.
