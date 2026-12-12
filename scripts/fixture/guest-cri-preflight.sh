#!/bin/sh
# Run only inside the disposable, network-restricted fixture guest.
set -eu
sudo install -d -m 0755 /etc/containerd
cat <<'CONFIG' | sudo tee /etc/containerd/config.toml >/dev/null
version = 2
[plugins."io.containerd.grpc.v1.cri"]
  sandbox_image = "registry.k8s.io/pause:3.10.1"
[plugins."io.containerd.grpc.v1.cri".containerd.runtimes.runc.options]
  SystemdCgroup = true
CONFIG
sudo systemctl restart containerd
sudo crictl --runtime-endpoint unix:///run/containerd/containerd.sock --image-endpoint unix:///run/containerd/containerd.sock info > /tmp/fixture-cri-info.json
sudo crictl --runtime-endpoint unix:///run/containerd/containerd.sock --image-endpoint unix:///run/containerd/containerd.sock inspecti registry.k8s.io/pause:3.10.1 > /tmp/fixture-cri-pause.json
sudo containerd config dump > /tmp/fixture-containerd-effective.toml
python3 - <<'PY'
import json
import tomllib
with open('/tmp/fixture-cri-info.json') as f:
    info = json.load(f)
conditions = info['status']['conditions']
assert any(c['type'] == 'RuntimeReady' and c['status'] is True for c in conditions), 'CRI runtime not ready'
with open('/tmp/fixture-containerd-effective.toml', 'rb') as f:
    config = tomllib.load(f)['plugins']['io.containerd.grpc.v1.cri']
assert config['sandbox_image'] == 'registry.k8s.io/pause:3.10.1', 'sandbox image mismatch'
runtime = config['containerd']['runtimes'][config['containerd']['default_runtime_name']]
assert runtime['options']['SystemdCgroup'] is True, 'runtime cgroup driver mismatch'
with open('/tmp/fixture-cri-pause.json') as f:
    assert json.load(f)['status']['id'], 'sandbox image absent from CRI'
print('cri_v1_runtime_sandbox_systemd=verified')
print('kubeadm must explicitly configure kubelet cgroupDriver=systemd at bootstrap')
PY
