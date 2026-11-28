#!/usr/bin/env bash
set -euo pipefail
lab=$(cd "$(dirname "$0")" && pwd)
case "${1:-}" in
    "") mode=guided ;;
    --check) mode=check ;;
    --experiment) mode=experiment ;;
    *) echo "Usage: $0 [--check|--experiment]" >&2; exit 2 ;;
esac
cache=${XDG_CACHE_HOME:-$HOME/.cache}/soyspray-env-guard
mkdir -p "$cache"
key=$(cat "$lab"/{build.sh,init,lesson.py} | sha256sum | cut -c1-16)
bundle="$cache/$(uname -r)-$key"
(
    flock 9
    if [[ ! -d "$bundle" ]]; then
        stage=$(mktemp -d "$cache/build.XXXXXX")
        trap 'rm -rf -- "$stage"' EXIT
        echo "Preparing the guest for the first run..."
        bash "$lab/build.sh" "$stage"
        mkdir "$stage/bundle"
        mv "$stage/linux" "$stage/guest.gz" "$stage/bundle/"
        mv "$stage/bundle" "$bundle"
    fi
) 9>"$cache/build.lock"
log=$(mktemp)
trap 'rm -f -- "$log"' EXIT
# Serial is the only guest interface. No network adapter, disks or shared folders.
qemu-system-x86_64 -enable-kvm -cpu host -m 512 -smp 2 -nodefaults \
    -no-reboot -display none -monitor none -serial stdio -nic none \
    -kernel "$bundle/linux" -initrd "$bundle/guest.gz" \
    -append "console=ttyS0 quiet loglevel=2 panic=-1 lsm=bpf rdinit=/init envguard=$mode" | tee "$log"
grep -Eq '^(ALL FOUR CHECKS PASSED|EXPERIMENT COMPLETE)' "$log"
