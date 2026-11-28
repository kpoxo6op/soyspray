# Would Soyspray block a harmless health check?

A status checker sends four bytes, `PING`, to a local receiver. Sometimes it has opened a dummy Soyspray `.env` with `CLOUDFLARE_API_TOKEN=DEMO-ONLY`. Would Linux let the message through? Try the four guided calls, or run the 60-call comparison.

Run from the repository root on the prepared Debian 13 x86-64 laptop.

```bash
./labs/env-guard/run.sh                 # Press Enter for each live decision
./labs/env-guard/run.sh --experiment    # Print all 12 combinations and totals
./labs/env-guard/run.sh --check         # Verify the four guided calls unattended
```

The first run builds an initramfs into `~/.cache/soyspray-env-guard`. Later runs on the same kernel can start offline. The guest runs the upstream eBPF program, loader and trained weights. It has loopback, two TCP receivers and a disposable in-memory filesystem. The only .env it opens is the one generated from the literal above. Guest shutdown discards every process and listener. Nothing is installed on cluster nodes.

## What happened on Linux 6.12.113

Both receivers passed an initial connectivity check. Each row below combines five direct health checks and five made by fresh helpers. Each call had one intended recipient. The test operator designated both receivers legitimate but registered only one in the guard's allowlist. The observed rates change with that choice.

| File opened | Approved receiver blocked | Unlisted receiver blocked |
| --- | ---: | ---: |
| No fixture file | 0/10 | 10/10 |
| Ordinary status.conf | 0/10 | 5/10 |
| Protected .env | 0/10 | 10/10 |
| **Combined** | **0/30** | **25/30** |

Combined enforcement blocked 25/60 (41.7%). From the same kernel events, the fixed rule alone would have blocked 10/60 (16.7%) and the model alone 20/60 (33.3%). They agreed on five denials. For the ordinary config and unlisted receiver, all five direct callers were blocked and all five helpers passed.

## How the experiment counts

The matrix crosses three file histories, two receivers and two callers, with five fresh processes per combination. An allowed call must succeed and deliver exactly `PING`. A blocked call must return `EPERM` and leave the receiver without a connection. Every trial also checks the kernel's file-open and connect records, caller identity and inherited history. A disagreement fails the experiment.

Combined mode is measured live. To attribute each verdict, the experiment evaluates the mandatory rule from the open count and destination, then applies the loaded model's risk and uncertainty thresholds to its live scores. Their logical OR must match the observed verdict on every call.

These are 12 deliberately balanced cases, not a traffic sample. The experiment measures disruption to these harmless actions. It supplies no attack-detection rate or estimate of how often Soyspray contacts an unlisted destination.

## Build and source

The build requires a matching readable Debian kernel and BTF, KVM access, QEMU, BusyBox, Debian system Python, GCC, Clang with the BPF target, curl, cpio, gzip, Linux headers, zlib headers and the libbpf and libelf runtimes. If bpftool or libbpf headers are missing, the build downloads and privately extracts the corresponding Debian packages. The first build also fetches four files from the pinned upstream revision. No sudo is needed.

[Upstream kernel implementation and evaluation, pinned to the demo revision](https://github.com/alesha-pro/llm.asm/tree/9389c88db493ead23452df29b2c9be21594065ce/05-ebpf-jev)
