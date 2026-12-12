#!/usr/bin/env bash
# Transfer only after the runner and target filesystems pass explicit budgets.
set -euo pipefail
if [ "$#" -ne 12 ]; then
  echo 'usage: guard ARCHIVE SSH_KEY KNOWN_HOSTS PORT1 PORT2 PORT3 RUNNER_RESERVE CONTENT_DIR CONTENT_RESERVE DATA_DIR DATA_RESERVE ARCHIVE_RESERVE' >&2
  exit 2
fi
archive=$1 key=$2 pins=$3
ports=("$4" "$5" "$6")
runner_reserve=$7 content_dir=$8 content_reserve=$9 data_dir=${10} data_reserve=${11} archive_reserve=${12}
for n in "${ports[@]}" "$runner_reserve" "$content_reserve" "$data_reserve" "$archive_reserve"; do
  [[ "$n" =~ ^[1-9][0-9]*$ ]] || { echo 'invalid numeric budget' >&2; exit 2; }
done
[[ -f "$archive" && -s "$archive" && -f "$key" && -s "$pins" ]] || exit 2
for port in "${ports[@]}"; do [[ "$port" -le 65535 ]] || exit 2; done
[[ "${ports[0]}" != "${ports[1]}" && "${ports[0]}" != "${ports[2]}" && "${ports[1]}" != "${ports[2]}" ]] || exit 2
# Avoid shell interpretation of remote arguments; directories are fixed by the fixture.
[[ "$content_dir" = /var/lib/containerd && "$data_dir" = /var/lib/longhorn ]] || exit 2
script_dir=$(cd "$(dirname "$0")" && pwd)
archive_bytes=$(stat -c %s -- "$archive")
# Archive already occupies runner storage: reserve additional peak, not its size twice.
python3 "$script_dir/check-filesystem-budget.py" --archive "$archive" --require runner "$(dirname "$archive")" "$runner_reserve"
opts=(-i "$key" -o BatchMode=yes -o StrictHostKeyChecking=yes -o "UserKnownHostsFile=$pins" -o GlobalKnownHostsFile=/dev/null -o ConnectTimeout=5 -o LogLevel=ERROR)
# Recheck the actual guest filesystems immediately before payload copy; summed if shared.
for port in "${ports[@]}"; do
  ssh "${opts[@]}" -p "$port" fixture@127.0.0.1 \
    python3 - --require archive /tmp "$archive_bytes" --require import "$content_dir" "$content_reserve" \
    --require data "$data_dir" "$data_reserve" --require headroom /tmp "$archive_reserve" < "$script_dir/check-filesystem-budget.py"
done
for port in "${ports[@]}"; do
  scp "${opts[@]}" -P "$port" -- "$archive" fixture@127.0.0.1:/tmp/longhorn-images.tar
done
