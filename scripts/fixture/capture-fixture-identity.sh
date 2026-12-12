#!/usr/bin/env bash
# Read identity over the independently pinned fixture-1 SSH channel.
set -euo pipefail
[ "$#" -eq 3 ] || { echo 'usage: capture-fixture-identity.sh SSH_KEY KNOWN_HOSTS OUTPUT' >&2; exit 2; }
key=$1 known=$2 output=$3
umask 077
tmp=$(mktemp "${output}.tmp.XXXXXX")
trap 'rm -f "$tmp"' EXIT
timeout 30 ssh -i "$key" -o BatchMode=yes -o StrictHostKeyChecking=yes -o GlobalKnownHostsFile=/dev/null -o "UserKnownHostsFile=$known" -o ConnectTimeout=5 -p 22231 fixture@127.0.0.1 'sudo kubectl --kubeconfig /etc/kubernetes/admin.conf get namespace kube-system -o json' > "$tmp"
python3 - "$tmp" <<'PY'
import json, pathlib, sys, uuid
p = pathlib.Path(sys.argv[1])
o = json.loads(p.read_text())
assert o['kind'] == 'Namespace' and o['metadata']['name'] == 'kube-system'
s = o['metadata']['uid']
u = uuid.UUID(s)
assert u.int and str(u) == s.lower()
p.write_text(str(u) + '\n')
PY
mv -f "$tmp" "$output"
trap - EXIT
