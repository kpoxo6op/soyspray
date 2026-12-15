#!/bin/sh
# Fail closed on the runtime prerequisites for the guarded fixture install.
set -eu
for module in br_netfilter vxlan; do
  modprobe -n "$module" >/dev/null 2>&1
  echo "cni_module_${module}=available"
done
for setting in net.ipv4.ip_forward net.bridge.bridge-nf-call-iptables; do
  value=$(sysctl -n "$setting")
  test "$value" = 1 || { echo "cni_sysctl_${setting}=failed" >&2; exit 1; }
  printf 'cni_sysctl_%s=verified\n' "$setting"
done
sudo containerd config dump > /tmp/fixture-cni-effective.toml
python3 /tmp/check-cni-runtime.py /tmp/fixture-cni-effective.toml
