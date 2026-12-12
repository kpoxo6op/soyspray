#!/usr/bin/env bash
# Isolated rehearsal only. Both UID files must be independently captured evidence.
set -euo pipefail
if [ "$#" -ne 4 ]; then
  echo 'usage: guarded-longhorn-install.sh KUBECONFIG PRODUCTION_UID_FILE FIXTURE_UID_FILE CHART' >&2
  exit 2
fi
config=$1 production=$2 fixture=$3 chart=$4
here=$(cd -- "$(dirname -- "$0")" && pwd)
python3 "$here/check-cluster-identity.py" --kubeconfig "$config" --production-uid-file "$production" >/dev/null
expected=$(tr -d '\n' < "$fixture")
actual=$(kubectl --kubeconfig "$config" get namespace kube-system -o jsonpath='{.metadata.uid}')
test -n "$expected" && test "$actual" = "$expected" || { echo 'fixture UID mismatch' >&2; exit 1; }
printf '%s  %s\n' 2be9daa3a40db97e91fd6a32aed0a5cbd917bd41f0b00de1e68f0a98e6a3a80b "$chart" | sha256sum --check --status
# Exact guest membership and readiness are checked before any cluster write.
kubectl --kubeconfig "$config" get nodes -o json | python3 -c 'import json,sys; n=json.load(sys.stdin)["items"]; assert {x["metadata"]["name"] for x in n} == {"fixture-1","fixture-2","fixture-3"} and len(n)==3; assert all(any(c["type"]=="Ready" and c["status"]=="True" for c in x["status"]["conditions"]) for x in n)'
# Recheck identity at the write boundary; Helm must use the same explicit config.
python3 "$here/check-cluster-identity.py" --kubeconfig "$config" --production-uid-file "$production" >/dev/null
test "$(kubectl --kubeconfig "$config" get namespace kube-system -o jsonpath='{.metadata.uid}')" = "$expected"
helm --kubeconfig "$config" install longhorn "$chart" --namespace longhorn-system --create-namespace --wait --timeout 10m
kubectl --kubeconfig "$config" -n longhorn-system rollout status daemonset/longhorn-manager --timeout=5m
kubectl --kubeconfig "$config" -n longhorn-system get nodes.longhorn.io -o json | python3 -c 'import json,sys; n=json.load(sys.stdin)["items"]; assert {x["metadata"]["name"] for x in n} == {"fixture-1","fixture-2","fixture-3"} and len(n)==3; assert all(any(c["type"]=="Ready" and c["status"]=="True" for c in x["status"]["conditions"]) for x in n)'
echo isolated_longhorn_nodes_ready=verified
