# PiKVM HTTPS

The cert-manager configuration issues a dedicated certificate for
`pikvm.soyspray.vip` through the existing DNS-01 issuer. Renewal starts
30 days before expiry. Node-0 checks the certificate actually served by the
appliance at boot and every five minutes. An offline PiKVM receives the current
certificate after it comes back online.

## Install

From a merged-main worktree with the repository Ansible environment, use the
operator's previously trusted ED25519 SSH host key for the PiKVM hostname.
The initial installation also needs an authenticated root SSH connection to
PiKVM. A pre-authenticated OpenSSH control socket can be supplied via
`-e 'pikvm_ssh_options=-S /absolute/path/to/socket'`.

```sh
kubectl -n cert-manager wait --for=condition=Ready certificate/pikvm --timeout=10m
ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu \
  playbooks/operations/security/pikvm-tls/install.yml
```

The delivery key stays on node-0. The appliance restricts it to node-0's
address and one forced command. That command accepts only a matching key and
publicly trusted chain for the exact PiKVM hostname with ten days remaining.
It stages the pair, switches both files through one link, reloads nginx and
checks the certificate served on loopback. A failed reload or verification
switches back to the previous pair. The filesystem returns to its original
mount mode. Re-run installation to enroll a replacement controller or appliance
after confirming its SSH identity and removing the retired delivery key.

## Verify and recover

```sh
curl --fail --silent --show-error --output /dev/null https://pikvm.soyspray.vip/
kubectl -n cert-manager get certificate pikvm
kubectl -n cert-manager get lease pikvm-tls-delivery -o jsonpath='{.spec.renewTime}'
ssh ubuntu@192.168.20.10 sudo systemctl status soyspray-pikvm-tls.timer
ssh ubuntu@192.168.20.10 sudo journalctl -u soyspray-pikvm-tls.service -n 20
```

The controller records a Lease only after a fresh, trusted LAN handshake serves
the exact expected leaf. Prometheus warns when that evidence is missing or more
than a day old. The existing certificate-expiry alert also watches the issuer.
An intentionally disconnected appliance will trigger the delivery warning.
After repairing reachability or credentials, start the service on node-0 and
verify a new Lease timestamp and a successful HTTPS connection.

For manual rollback, stop the controller timer, retain the current generation,
and select the previous pair under `/etc/kvmd/nginx/ssl/soyspray` on the
appliance. Reload `kvmd-nginx.service` and check HTTPS. The original pair is
kept in the root-only `original` directory. Check its validity before choosing
it. Resume the timer after resolving the cause.
