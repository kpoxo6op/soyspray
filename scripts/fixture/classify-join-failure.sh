#!/bin/sh
# Emit only fixed labels: kubeadm diagnostics can contain bootstrap credentials.
set -eu
log=$1
if [ ! -f "$log" ] || [ ! -r "$log" ]; then
  printf 'join_diagnostic_scan=unavailable\n'
  exit 1
fi
for pair in 'FileContent--proc-sys-net-ipv4-ip_forward:ipv4_forward' 'NumCPU:cpu' 'Mem:memory' 'connection refused:connection_refused' 'context deadline exceeded:deadline' 'certificate:certificate' 'kubelet-start:kubelet_start' 'preflight:preflight' 'already exists:already_exists'; do
  pattern=${pair%%:*}; label=${pair#*:}
  if grep -Fqi -- "$pattern" "$log" 2>/dev/null; then
    printf 'join_diagnostic=%s\n' "$label"
  else
    result=$?
    if [ "$result" -ne 1 ]; then
      printf 'join_diagnostic_scan=unavailable\n'
      exit 1
    fi
  fi
done
printf 'join_diagnostic_scan=complete\n'
