#!/bin/bash
# All archive bytes, locks, images produced by qemu and the writable app copy live on tmpfs.
set -euo pipefail
umask 077
ulimit -c 0
[[ $EUID == 0 && $(hostname -s) == node-1 ]]
exec 9>/run/lock/soyspray-cnpg-home-pilot.lock
flock -n 9 || { echo 'Another recovery operation owns the node-1 window'; exit 1; }
[[ $(wc -l </proc/swaps) == 1 ]]
awk '/^MemAvailable:/ { ok = ($2 >= 10*1024*1024) } END { exit !ok }' /proc/meminfo
here=$(cd -- "$(dirname -- "$0")" && pwd -P)
cli=(nerdctl --namespace k8s.io)
engine='docker.io/longhornio/longhorn-engine@sha256:2a07655fbb4ebc8cd7a5949e97b7f35ffc23f7f9217ce34fb8da68f366021fcf'
vault='ghcr.io/dani-garcia/vaultwarden@sha256:93a29083d81bab3b29a34252662cd50d8191eeb248e2d9f9573ba455b4367934'
# nerdctl 2.2.2 enumerates CRI repo@digest aliases but its name lookup
# rejects them. Resolve the full OCI index digest, then verify its repository.
for image in "$engine" "$vault"; do
    "${cli[@]}" image inspect --format '{{json .RepoDigests}}' "${image##*@sha256:}" |
        python3 -I -c 'import json,sys; assert sys.argv[1].removeprefix("docker.io/") in json.load(sys.stdin)' "$image"
done
engine=${engine##*@sha256:}
vault=${vault##*@sha256:}
work=$(mktemp -d /run/soyspray-vw-r2.XXXXXXXXXX)
name=vw-r2-${work##*.}
volume=pvc-814c6934-efcf-4ae3-94ab-2a5c575c9296
backup='backup-lh-home-vw-first-r2'
cleanup() {
    local rc=$?
    trap - EXIT INT TERM
    # Only these randomized names are created by this invocation; leave mounts in place
    # if container cleanup fails (an operator can retry after verifying ownership).
    for container in "$name-app" "$name-engine"; do
        if "${cli[@]}" container inspect "$container" >/dev/null 2>&1; then
            "${cli[@]}" rm -f "$container" >/dev/null || exit 1
        fi
    done
    if mountpoint -q "$work/fs"; then umount -d "$work/fs" || exit 1; fi
    if mountpoint -q "$work"; then umount "$work" || exit 1; fi
    rmdir "$work" || exit 1
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
mount -t tmpfs -o size=2304M,mode=0700,nosuid,nodev,noexec tmpfs "$work"
install -d -m 0700 "$work/native" "$work/fs"
timeout 240 python3 -B "$here/mirror.py" "$work/native/store"
# No cloud credentials or endpoint reach the engine. Its native restore locks exist in RAM.
chown -R 1000:1000 "$work/native"
opts=(--pull=never --network=none --read-only --user=1000:1000 --cap-drop=ALL
      --security-opt=no-new-privileges --memory=384m --memory-swap=384m
      --pids-limit=128 --ulimit core=0:0 --log-driver=none)
url="vfs:///work/store/?backup=$backup&volume=$volume"
timeout 300 "${cli[@]}" run --name "$name-engine" "${opts[@]}" -w /work \
    -v "$work/native:/work:rw" --entrypoint /usr/local/bin/longhorn "$engine" backup restore-to-file \
    --output-file=/work/result.raw --output-format=raw --concurrent-limit=1 "$url" >/dev/null 2>&1
[[ -f $work/native/result.raw && ! -L $work/native/result.raw && $(stat -c %s "$work/native/result.raw") == 1073741824 ]]
mount -t ext4 -o loop,ro,noload,nosuid,nodev,noexec "$work/native/result.raw" "$work/fs"
python3 -B "$here/app.py" "$work/fs" "$work/app"
umount -d "$work/fs"
"${cli[@]}" run -d --name "$name-app" "${opts[@]}" --tmpfs /tmp:rw,nosuid,nodev,noexec,size=16m \
    -v "$work/app:/data:rw" -e ROCKET_ADDRESS=127.0.0.1 -e ROCKET_PORT=8080 \
    -e DOMAIN=http://localhost:8080 -e SIGNUPS_ALLOWED=false -e INVITATIONS_ALLOWED=false \
    -e PUSH_ENABLED=false --entrypoint /bin/sh "$vault" -ec 'exec /vaultwarden >/dev/null 2>&1' >/dev/null
pid=$("${cli[@]}" inspect --format '{{.State.Pid}}' "$name-app")
[[ $pid =~ ^[1-9][0-9]*$ && $(readlink "/proc/$pid/ns/net") != "$(readlink /proc/self/ns/net)" ]]
nsenter -t "$pid" -n -- python3 -I -B - <<'PY'
import http.client
import time
for _ in range(45):
    conn = http.client.HTTPConnection("127.0.0.1", 8080, timeout=1)
    try:
        conn.request("GET", "/alive")
        if conn.getresponse().status == 200:
            break
    except OSError:
        pass
    finally:
        conn.close()
    time.sleep(1)
else:
    raise SystemExit("Pinned Vaultwarden did not become ready")
PY
[[ $(wc -l </proc/swaps) == 1 ]]
echo 'Pinned Vaultwarden /alive returned 200 in its isolated network namespace'
