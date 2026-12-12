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
# kubeadm labels fatal checks as [ERROR <check>]; a preflight heading or a
# warning alone must not be presented as the cause. Never print the log line.
if grep -Eq '\[ERROR [^]]+\]' "$log"; then
  printf 'join_fatal_preflight=present\n'
  if grep -Eq '\[ERROR FileContent--proc-sys-net-ipv4-ip_forward\]' "$log"; then
    printf 'join_fatal_check=ipv4_forward\n'
  fi
  if grep -Eq '\[ERROR (NumCPU|Mem|Swap|CRI|Port-[0-9]+|FileAvailable--[^]]+)\]' "$log"; then
    printf 'join_fatal_check=host_prerequisite\n'
  fi
  if grep -E '\[ERROR [^]]+\]' "$log" | grep -Ev '\[ERROR (FileContent--proc-sys-net-ipv4-ip_forward|NumCPU|Mem|Swap|CRI|Port-[0-9]+|FileAvailable--[^]]+)\]' >/dev/null; then
    printf 'join_fatal_check=other\n'
  fi
else
  result=$?
  if [ "$result" -ne 1 ]; then
    printf 'join_diagnostic_scan=unavailable\n'
    exit 1
  fi
  printf 'join_fatal_preflight=not_observed\n'
fi
printf 'join_diagnostic_scan=complete\n'
