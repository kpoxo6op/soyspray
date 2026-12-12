#!/usr/bin/env bash
# Exercise both worker pod networks only after independent target validation.
set -euo pipefail
[ "$#" -eq 5 ] || exit 2
config=$1 production=$2 fixture=$3 key=$4 known=$5
here=$(cd -- "$(dirname -- "$0")" && pwd)
guard() {
  local actual expected
  timeout 15 python3 "$here/check-cluster-identity.py" --kubeconfig "$config" --production-uid-file "$production" >/dev/null || return 1
  actual=$(timeout 15 kubectl --kubeconfig "$config" get namespace kube-system -o jsonpath='{.metadata.uid}') || return 1
  expected=$(cat "$fixture") || return 1
  test -n "$actual" && test -n "$expected" && test "$actual" = "$expected" || return 1
  timeout 15 kubectl --kubeconfig "$config" get nodes -o json | python3 "$here/check-node-addresses.py" >/dev/null || return 1
}
# Preserve bounded, non-secret failure evidence before the disposable guests exit.
# Never query an unverified cluster, including when the initial guard fails.
diagnose() {
  rc=$?
  trap - ERR
  if guard >/dev/null 2>&1; then
    echo 'fixture_cni_failure_diagnostics=begin' >&2
    timeout 15 kubectl --kubeconfig "$config" -n kube-flannel get pods -o json 2>/dev/null | python3 -c '
import json, sys
try:
    pods = json.load(sys.stdin)["items"]
    print("flannel_pod_count=" + str(len(pods)))
    for pod in pods:
        phase = pod.get("status", {}).get("phase", "Unknown")
        print("flannel_pod_phase=" + (phase if phase in {"Pending", "Running", "Succeeded", "Failed", "Unknown"} else "Unknown"))
except (ValueError, KeyError, TypeError):
    print("flannel_pod_diagnostics=unavailable")
' >&2 || true
    echo 'fixture_cni_failure_diagnostics=end' >&2
  fi
  exit "$rc"
}
trap diagnose ERR
guard
opts=(-i "$key" -o BatchMode=yes -o StrictHostKeyChecking=yes -o GlobalKnownHostsFile=/dev/null -o "UserKnownHostsFile=$known" -o ConnectTimeout=5)
# Authenticate every guest before any test workload is created.
for n in 1 2 3; do
  timeout 20 ssh "${opts[@]}" -p "$((22230+n))" fixture@127.0.0.1 "test \"\$(hostname)\" = fixture-$n"
done
for n in 1 2 3; do
  timeout 300 kubectl --kubeconfig "$config" wait --for=condition=Ready "node/fixture-$n" --timeout=280s
done
echo fixture_three_nodes_ready=verified
# A pause sandbox is already digest-verified and available offline on every guest.
guard
for n in 2 3; do
  cat <<YAML | kubectl --kubeconfig "$config" apply -f -
apiVersion: v1
kind: Pod
metadata:
  name: fixture-traffic-$n
  namespace: default
spec:
  nodeName: fixture-$n
  restartPolicy: Never
  containers:
    - name: probe
      image: registry.k8s.io/pause:3.10.1
      imagePullPolicy: Never
YAML
done
for n in 2 3; do
  timeout 180 kubectl --kubeconfig "$config" wait --for=condition=Ready "pod/fixture-traffic-$n" --timeout=160s
done
for n in 2 3; do
  if [ "$n" = 2 ]; then peer=3; else peer=2; fi
  ip=$(kubectl --kubeconfig "$config" get pod "fixture-traffic-$peer" -o jsonpath='{.status.podIP}')
  python3 - "$ip" <<'PY'
import ipaddress, sys
assert ipaddress.ip_address(sys.argv[1]) in ipaddress.ip_network('10.244.0.0/16')
PY
  # Resolve exactly one ready sandbox; enter only its network namespace.
  timeout 45 ssh "${opts[@]}" -p "$((22230+n))" fixture@127.0.0.1 "set -eu; id=\$(sudo crictl pods --name '^fixture-traffic-$n$' --state Ready -q); test \$(printf '%s\\n' \"\$id\" | wc -l) -eq 1; test -n \"\$id\"; pid=\$(sudo crictl inspectp -o json \"\$id\" | python3 -c 'import json,sys; x=json.load(sys.stdin); p=x[\"info\"][\"pid\"]; assert isinstance(p,int) and p>1; print(p)'); sudo nsenter -t \"\$pid\" -n ping -c 2 -W 3 '$ip' >/dev/null"
  echo "fixture_worker_${n}_pod_to_worker_${peer}=verified"
done
