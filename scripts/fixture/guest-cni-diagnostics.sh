#!/bin/sh
# Read-only diagnostics inside an already authenticated disposable guest.
set -eu
for module in br_netfilter vxlan; do
  if modprobe -n "$module" >/dev/null 2>&1; then
    echo "cni_module_${module}=available"
  else
    echo "cni_module_${module}=unavailable"
  fi
done
for setting in net.ipv4.ip_forward net.bridge.bridge-nf-call-iptables; do
  value=$(sysctl -n "$setting" 2>/dev/null || printf unavailable)
  case "$value" in 0|1|unavailable) ;; *) value=unexpected ;; esac
  printf 'cni_sysctl_%s=%s\n' "$setting" "$value"
done
sudo containerd config dump | python3 -c '
import sys, tomllib
runtime = tomllib.loads(sys.stdin.read())["plugins"]["io.containerd.cri.v1.runtime"]
cni = runtime["cni"]
print("cni_bin_dir=" + cni["bin_dir"])
print("cni_conf_dir=" + cni["conf_dir"])
'
