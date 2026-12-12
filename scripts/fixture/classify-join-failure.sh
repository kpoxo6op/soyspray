#!/bin/sh
# Emit only fixed labels: kubeadm diagnostics can contain bootstrap credentials.
set -eu
log=$1
for pair in 'NumCPU:cpu' 'Mem:memory' 'connection refused:connection_refused' 'context deadline exceeded:deadline' 'certificate:certificate' 'kubelet-start:kubelet_start' 'preflight:preflight' 'already exists:already_exists'; do
  pattern=${pair%%:*}; label=${pair#*:}
  if grep -Fqi -- "$pattern" "$log"; then printf 'join_diagnostic=%s\n' "$label"; fi
done
printf 'join_diagnostic_scan=complete\n'
