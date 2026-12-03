#!/bin/bash
set -euo pipefail
umask 077
ulimit -c 0
[[ $EUID == 0 && $(hostname -s) == node-1 && $(wc -l </proc/swaps) == 1 ]]
exec 9>/run/lock/soyspray-cnpg-home-pilot.lock
flock -n 9 || { echo 'Recovery window occupied'; exit 1; }
engine=2a07655fbb4ebc8cd7a5949e97b7f35ffc23f7f9217ce34fb8da68f366021fcf
cli=(nerdctl --namespace k8s.io)
"${cli[@]}" image inspect --format '{{json .RepoDigests}}' "$engine" |
    python3 -I -c 'import json,sys; assert "longhornio/longhorn-engine@sha256:"+sys.argv[1] in json.load(sys.stdin)' "$engine"
work=$(mktemp -d /run/soyspray-mirror-fixture.XXXXXXXXXX)
name=soyspray-mirror-${work##*.}
cleanup() {
    local rc=$? c
    trap - EXIT INT TERM
    for c in "$name-1" "$name-2"; do
        if "${cli[@]}" container inspect "$c" >/dev/null 2>&1; then
            [[ $("${cli[@]}" inspect --format '{{index .Config.Labels "soyspray.fixture"}}' "$c") == "$name" ]]
            "${cli[@]}" rm -f "$c" >/dev/null || exit 1
        fi
    done
    if mountpoint -q "$work"; then umount "$work" || exit 1; fi
    rmdir "$work" || exit 1
    [[ ! -e $work ]] || exit 1
    echo 'Fixture tmpfs and both containers released'
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
mount -t tmpfs -o size=64M,mode=0700,nodev,nosuid,noexec tmpfs "$work"
tar --extract --file=- --directory="$work" --no-same-owner bridge.py fixture.py
install -d -m 0700 "$work/scratch"
python3 -B "$work/fixture.py" prepare "$work/scratch"
for n in 1 2; do
    src="$work/scratch/points/synthetic-bridge-volume/backup-synthetic-$n"
    # Give the native reader disposable volume.cfg/blocks/locks independent of the cache.
    install -d -m 0700 "$work/reader-$n"
    cp -r "$src/store" "$work/reader-$n/"
    chown -R 1000:1000 "$work/reader-$n"
    timeout 90 "${cli[@]}" run --name "$name-$n" --label "soyspray.fixture=$name" \
        --pull=never --network=none --read-only --user=1000:1000 --cap-drop=ALL \
        --security-opt=no-new-privileges --memory=256m --memory-swap=256m --pids-limit=128 \
        --ulimit core=0:0 --log-driver=none -w /work -v "$work/reader-$n:/work:rw" \
        --entrypoint /usr/local/bin/longhorn "$engine" backup restore-to-file \
        --output-file=/work/result.raw --output-format=raw --concurrent-limit=1 \
        "vfs:///work/store/?backup=backup-synthetic-$n&volume=synthetic-bridge-volume"
    mv "$work/reader-$n/result.raw" "$work/scratch/restored-$n.raw"
done
python3 -B "$work/fixture.py" check "$work/scratch"
