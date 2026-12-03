# Vaultwarden recovery with the Kubernetes API unavailable

This drill recovers one recorded Vaultwarden archive from the encrypted Seagate on node-0. Node-1 needs its independent RSA envelope and private CA, the staged native receiver helper, containerd/nerdctl, and the two preloaded OCI digests. The verifier uses neither the Kubernetes API nor a Longhorn replica. A replacement machine would need those prerequisites supplied and verified independently. The existing node-1 envelope can derive other roles; only trusted host root may run this procedure.

From the selected Soyspray checkout, after reserving node-1's recovery window:

```sh
ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu -b \
  playbooks/operations/recovery/longhorn-home/vaultwarden-blank-host.yml \
  -e vaultwarden_blank_backup=backup-lh-home-vw-first-r2
```

The actual v1.10 engine writes a restore lock and later deletes that lock. The node-1 reader therefore copies just the unchanged volume config, the named backup config, and its referenced blocks into a private VFS directory in RAM. It permits at most 57 HTTPS GETs and 128 MiB, without remote locks, listing or S3 writes. It pins the CA, checks source and snapshot UIDs, the captured tree digest, the 1 GiB volume size, 55 aligned 2 MiB native extents, and each block name. Longhorn's released restore-to-file command verifies block checksums and decompresses them while rebuilding the raw image. All native locks and engine writes go to the private VFS directory. [Longhorn v1.10 recovery procedure](https://longhorn.io/docs/1.10.0/advanced-resources/data-recovery/recover-without-system/) · [Released command implementation](https://github.com/longhorn/longhorn-engine/blob/v1.10.0/app/cmd/restore_to_file.go)

Node-1 needs swap disabled and at least 10 GiB available RAM at admission. The data mount is a 2,304 MiB temporary filesystem shared only with the two restricted containers while each runs. The raw image is mounted read-only with journal replay disabled. The verifier hashes the frozen filesystem and compares the receipt for all 64 files. SQLite and encrypted attachment checks and the pinned Vaultwarden readiness test use a separate throwaway copy. The server binds loopback in a network namespace with no external interface. Only aggregate counts, byte counts and the tree hash are reported. The test does not attempt human unlock or attachment decryption. The script removes its containers, then its loop mount and tmpfs. Host shutdown loses its scratch data. On interruption, inspect any remaining root-only `/run/soyspray-vw-r2.*` mount and its matching container names before repeating.
