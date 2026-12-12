#!/usr/bin/env bash
set -euxo pipefail
# Only a disposable GitHub-hosted runner may run this fixture.
test "${GITHUB_ACTIONS:-}" = true
test ! -e "$HOME/.kube/config"
sudo apt-get update -qq
sudo apt-get install -y -qq qemu-system-x86 qemu-utils cloud-image-utils openssh-client iptables
work="$RUNNER_TEMP/longhorn-guests"
mkdir -p "$work"
ssh-keygen -q -t ed25519 -N '' -f "$work/key"
curl -fL --retry 3 -o "$work/base.img" https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.img
sudo ip link add lhfixture type bridge
sudo ip addr add 192.168.77.1/24 dev lhfixture
sudo ip link set lhfixture up
sudo sysctl -w net.ipv4.ip_forward=1
out=$(ip route get 1.1.1.1 | awk '{for(i=1;i<=NF;i++) if($i=="dev") {print $(i+1);exit}}')
sudo iptables -t nat -A POSTROUTING -s 192.168.77.0/24 -o "$out" -j MASQUERADE
sudo iptables -A FORWARD -i lhfixture -j ACCEPT
sudo iptables -A FORWARD -o lhfixture -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
for n in 1 2 3; do
  qemu-img create -f qcow2 -F qcow2 -b "$work/base.img" "$work/node$n.img" 16G
  cat > "$work/user$n" <<USER
#cloud-config
hostname: fixture-$n
users:
  - name: ubuntu
    sudo: ALL=(ALL) NOPASSWD:ALL
    groups: sudo
    shell: /bin/bash
    ssh_authorized_keys:
      - $(cat "$work/key.pub")
package_update: true
packages: [open-iscsi, nfs-common, curl]
runcmd:
  - [systemctl, enable, --now, iscsid.socket, iscsid.service]
USER
  cat > "$work/network$n" <<NET
version: 2
ethernets:
  fixture:
    match: {macaddress: '52:54:00:12:34:0$n'}
    addresses: [192.168.77.$((n+10))/24]
    routes: [{to: default, via: 192.168.77.1}]
    nameservers: {addresses: [1.1.1.1, 8.8.8.8]}
NET
  cloud-localds --network-config="$work/network$n" "$work/seed$n.img" "$work/user$n"
  sudo ip tuntap add dev "lhtap$n" mode tap user "$(id -un)"
  sudo ip link set "lhtap$n" master lhfixture
  sudo ip link set "lhtap$n" up
  sudo qemu-system-x86_64 -enable-kvm -cpu host -smp 2 -m 3584 -display none -daemonize \
    -pidfile "$work/node$n.pid" -drive "file=$work/node$n.img,if=virtio" \
    -drive "file=$work/seed$n.img,format=raw,if=virtio" \
    -netdev "tap,id=net0,ifname=lhtap$n,script=no,downscript=no" \
    -device "virtio-net-pci,netdev=net0,mac=52:54:00:12:34:0$n"
done
sshargs=(-i "$work/key" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=3)
for n in 1 2 3; do
  deadline=$((SECONDS+600))
  until ssh "${sshargs[@]}" "ubuntu@192.168.77.$((n+10))" 'cloud-init status --wait' ; do
    (( SECONDS < deadline )) || exit 1
    sleep 5
  done
done
# Use the same pinned Kubernetes binary for all nodes.
curl -fsSL --retry 3 -o "$work/k3s" 'https://github.com/k3s-io/k3s/releases/download/v1.35.4%2Bk3s1/k3s'
echo '080498ece50acdaf23fe5d736f41c616e276a89a4e5605a3f274f39b0fcee85b  '"$work/k3s" | sha256sum -c
for n in 1 2 3; do
  scp "${sshargs[@]}" "$work/k3s" "ubuntu@192.168.77.$((n+10)):/tmp/k3s"
  ssh "${sshargs[@]}" "ubuntu@192.168.77.$((n+10))" 'sudo install -m 0755 /tmp/k3s /usr/local/bin/k3s'
done
ssh "${sshargs[@]}" ubuntu@192.168.77.11 'sudo systemd-run --unit=fixture-k3s /usr/local/bin/k3s server --token=fixture-only --tls-san=192.168.77.11 --disable=traefik --disable=servicelb --disable=metrics-server --write-kubeconfig-mode=0644'
for n in 2 3; do
  ssh "${sshargs[@]}" "ubuntu@192.168.77.$((n+10))" 'sudo systemd-run --unit=fixture-k3s /usr/local/bin/k3s agent --server=https://192.168.77.11:6443 --token=fixture-only'
done
for n in $(seq 1 120); do
  if ssh "${sshargs[@]}" ubuntu@192.168.77.11 'sudo test -s /etc/rancher/k3s/k3s.yaml'; then break; fi
  test "$n" != 120
  sleep 5
done
mkdir -p "$HOME/.kube"
ssh "${sshargs[@]}" ubuntu@192.168.77.11 'sudo cat /etc/rancher/k3s/k3s.yaml' | sed 's/127.0.0.1/192.168.77.11/' > "$HOME/.kube/config"
chmod 600 "$HOME/.kube/config"
for n in $(seq 1 120); do
  if [ "$(kubectl get nodes --no-headers 2>/dev/null | wc -l)" -eq 3 ]; then break; fi
  test "$n" != 120
  sleep 5
done
kubectl wait node --all --for=condition=Ready --timeout=600s
