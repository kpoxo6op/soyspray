#!/usr/bin/env bash
# Install only on the independently identified disposable localhost guests.
set -euo pipefail
if [ "$#" -ne 7 ]; then
  echo 'usage: guarded-cni-install.sh KUBECONFIG PRODUCTION_UID FIXTURE_UID MANIFEST PLUGINS SSH_KEY KNOWN_HOSTS' >&2
  exit 2
fi
config=$1 production=$2 fixture=$3 manifest=$4 plugins=$5 key=$6 known=$7
here=$(cd -- "$(dirname -- "$0")" && pwd)
guard() {
  python3 "$here/check-cluster-identity.py" --kubeconfig "$config" --production-uid-file "$production" >/dev/null
  expected=$(tr -d '\n' < "$fixture")
  test -n "$expected" && test "$(kubectl --kubeconfig "$config" get namespace kube-system -o jsonpath='{.metadata.uid}')" = "$expected" || { echo 'fixture UID mismatch' >&2; exit 1; }
}
guard
python3 "$here/check-cni-artifacts.py" "$manifest" "$plugins"
kubectl --kubeconfig "$config" get nodes -o json | python3 "$here/check-node-addresses.py"
opts=(-i "$key" -o BatchMode=yes -o StrictHostKeyChecking=yes -o GlobalKnownHostsFile=/dev/null -o "UserKnownHostsFile=$known" -o ConnectTimeout=5)
# Preflight every endpoint before the first guest write.
for n in 1 2 3; do
  port=$((22230+n)); case $n in 1) ip=10.231.11.1;; 2) ip=10.231.11.2;; 3) ip=10.231.12.3;; esac
  timeout 20 ssh "${opts[@]}" -p "$port" fixture@127.0.0.1 "test \"\$(hostname)\" = fixture-$n && ip -o -4 address show | awk '{print \$4}' | cut -d/ -f1 | grep -Fxq '$ip'"
done
# Configure network prerequisites only after all fixture identity and SSH guards pass.
for n in 1 2 3; do
  port=$((22230+n))
  guard
  timeout 30 ssh "${opts[@]}" -p "$port" fixture@127.0.0.1 'set -eu; sudo modprobe br_netfilter; sudo modprobe vxlan; sudo sysctl -w net.ipv4.ip_forward=1 net.bridge.bridge-nf-call-iptables=1 >/dev/null; sh /tmp/guest-cni-diagnostics.sh'
  echo "guest${n}_cni_runtime=verified"
done
for n in 1 2 3; do
  guard
  port=$((22230+n))
  timeout 60 ssh "${opts[@]}" -p "$port" fixture@127.0.0.1 'umask 077; cat > /tmp/fixture-cni-plugins.tgz' < "$plugins"
  timeout 60 ssh "${opts[@]}" -p "$port" fixture@127.0.0.1 'set -eu; printf "%s  %s\n" 1a28a0506bfe5bcdc981caf1a49eeab7e72da8321f1119b7be85f22621013098 /tmp/fixture-cni-plugins.tgz | sha256sum -c; sudo install -d -m 0755 /opt/cni/bin; sudo tar -xzf /tmp/fixture-cni-plugins.tgz -C /opt/cni/bin; rm /tmp/fixture-cni-plugins.tgz'
done
patched=$(mktemp)
trap 'rm -f "$patched"' EXIT
python3 - "$manifest" "$patched" <<'PY'
import sys, yaml
with open(sys.argv[1]) as f:
    docs = list(yaml.safe_load_all(f))
ds = [d for d in docs if d and d.get('kind') == 'DaemonSet']
c = ds[0]['spec']['template']['spec']['containers']
assert len(c) == 1 and c[0]['name'] == 'kube-flannel'
c[0].setdefault('env', []).append({'name':'FIXTURE_NODE_IP','valueFrom':{'fieldRef':{'fieldPath':'status.hostIP'}}})
c[0]['args'].append('--iface=$(FIXTURE_NODE_IP)')
with open(sys.argv[2], 'w') as f:
    yaml.safe_dump_all(docs, f, sort_keys=False)
PY
guard
kubectl --kubeconfig "$config" apply -f "$patched"
echo fixture_cni_applied=verified
