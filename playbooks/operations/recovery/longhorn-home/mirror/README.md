# Manifest-bounded Longhorn mirror

Three completed AWS backup points are admitted by exact Longhorn volume and Backup CR UIDs, original snapshot names/times, mapped extents, source/target, PVC and native URL. The complete native block map in each Longhorn v1.10 incremental manifest includes unchanged extents. V1 LZ4 blocks carry the first 64 hex characters of SHA-512 of the decompressed 2 MiB extent. Sparse holes restore as zeros. Each point records both original configs and their SHA-256. Each unique verified compressed block is cached once per volume. The bridge rejects single-file backups, backing images, other block sizes and other compression schemes. The source archive is independent of its parent's manifest on this format. [Released backupstore implementation](https://github.com/longhorn/backupstore/blob/794abf817297/deltablock.go) · [Native checksums](https://github.com/longhorn/backupstore/blob/794abf817297/util/util.go)

| Approved point, observed 2026-12-03 04:11 UTC | Native mapped bytes | Mapped blocks | Maximum GETs | Maximum response bytes |
|---|---:|---:|---:|---:|
| Obsidian, backup-6c543c7adbaa4cfe | 532,676,608 | 254 | 256 | 551,419,904 |
| Dispatcharr, backup-5a33ae6672af4af3 | 515,899,392 | 246 | 248 | 534,118,400 |
| LazyLibrarian books, backup-e5e51be049794f2f | 291,504,128 | 139 | 141 | 302,710,784 |
| Total | 1,340,080,128 | 639 | 645 | 1,388,249,088 |

Each config is capped at 1 MiB and each compressed block at 2 MiB + 64 KiB. The hard total includes failures, attempted GETs and restarts. An interrupted attempt can consume the remaining budget and prevent completion. At the posted Sydney first paid egress tier of US$0.114/GB and S3 Standard GET rate US$0.00000044/request, the one-time upper estimate is US$0.159 before GST or US$0.183 with 15% GST, assuming decimal GB and excluding currency conversion. Free-tier availability and actual compression can reduce the charge. [Sydney S3 rate card](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonS3/current/ap-southeast-2/index.json) · [Sydney data transfer rate card](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AWSDataTransfer/current/ap-southeast-2/index.json)

## Entry points

From the checkout root, the synthetic rehearsal uses only local source files and the existing pinned image on node-1.

```sh
dir=playbooks/operations/recovery/longhorn-home/mirror
(cd "$dir" && python3 -B -m unittest -q test_issuer)
bash "$dir/run-smoke.sh"
```

The rehearsal restores two independently checked 8 MiB images, including an incremental with one new block, an unchanged repeated block and a hole. It checks each entire restored raw digest and releases its dedicated 64 MiB tmpfs and isolated containers.

The real one-time run requires the reviewed receiver, bridge and anchor sources in root-owned /opt/soyspray-longhorn-bridge on node-0. The issuer checks their hashes against the exact source checkout over pinned SSH. The source operator resolves the existing Longhorn Ansible Vault credentials using the existing encrypted file and password-file paths documented in the recovery README. Only the operator process receives the writer credential. The encrypted SSH stream carries a 120-second SigV4 GET URL for each authorized key and public opaque key names/digests in the opposite direction. Keep shell tracing, Ansible debug and protocol recording disabled. No URL or credential belongs in a ticket, argv, returned error or receipt.

```sh
bash "$dir/run-issuer.sh" --run-approved-three-anchors
```

The destination is the root-owned 0700 sibling `.soyspray-aws-longhorn-bridge-v1` on node-0's existing encrypted Longhorn filesystem. The receiver must validate the physical Seagate, mapper and inner filesystem identity, existing writer reservations, and durable cumulative attempt ledger. This sibling is outside the S3 service's `store/` and both registered Longhorn backup targets. A native restore must use an independently verified disposable view, with new native VFS lock files restricted to scratch. A successful copy or a synthetic restore does not demonstrate recovery of the three production workloads.

## Continued history and cost

The live AWS writers uploaded 21,273,254 compressed bytes across the three sources in the preceding 24 hours. Individual historic uploads are a proxy for likely misses. Exact future mirror traffic depends on each verified manifest and the set of cached blocks. For cost comparison, 128 MiB plus 300 GET per UTC day across all three would cost up to US$0.0155/day or US$0.47/30 days before GST. Only the three listed one-time transfers are approved. Ongoing history requires a distinct, validated local source schedule and a per-source decision. The operator laptop has no recurring signer or scheduler.

The single Seagate remains a single on-site failure domain. Recovery after node-0 loss needs the physical disk, its decryptable lane envelope and a trusted host with the pinned native reader. Verify the encrypted filesystem UUID, point receipts and whole block maps before the native restore. Recovery after loss of all cluster nodes additionally requires independent possession of the original operator recovery key; node-1/2 escrow alone does not establish that capability.
