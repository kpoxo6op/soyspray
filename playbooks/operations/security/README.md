# Security Operations

Cluster security playbooks for maintenance tasks.

- `sync-certificates.yml` - Synchronize TLS certificates across namespaces

## Argo access operations

Use the isolated checkout at delivered `main`, its Ansible environment and
the current kubeconfig. These operations refuse unmerged live execution.
The server Ingress sends HTTPS to the existing TLS-enabled Argo server;
`repair-argocd-ingress.yml` changes only its backend protocol and port, with
atomic UID/resourceVersion tests. It refuses a route outside the reviewed shape.

`rotate-argocd-admin.yml` reads the private encrypted recovery Vault, requires
a cutoff less than two minutes old and atomically tests the Secret's reviewed
UID/resourceVersion before replacing only the two admin fields. All credential
tasks suppress output. Keep a new 0600 pre-change copy under the private plans
directory. Never restore an old exposed credential. Unexpected non-admin
changes trigger an identity/version guarded recovery of only those keys, then
stop the operation. Keep kubectl available as break-glass.

Create or regenerate the private Vault locally with a long random password,
a cost-12 bcrypt hash and a current RFC3339 UTC `password_mtime`, under
`argocd_admin`. Encrypt it with the existing recovery vault-password file.
Nothing else belongs in `~/.config/soyspray/recovery/argocd-admin.vault.yml`;
keep it mode 0600. The daily recovery-input collector covers the whole recovery
directory and verifies an isolated off-laptop content restore. Its independent
unlock material still needs the one human step in the recovery-input README.

Generate it with `python -m scripts.argocd_admin_vault`; a second generation
requires explicit `--replace`. Use `--refresh-cutoff` just before rotation to
keep the pending credential and renew its UTC timestamp. The helper writes only
encrypted mode-0600 input and prints no values. Losing the file is recoverable
with kubectl and a newly generated private credential through the same operation.

Prepare a private JSON variables file containing `rotate_argocd_admin: true`,
freshly observed `argocd_secret_uid` and `argocd_secret_version`, and a new
`argocd_prechange_path`. Never put credential values in that variables file.

```sh
source soyspray-venv/bin/activate
python -m scripts.argocd_admin_vault --refresh-cutoff
ansible-playbook playbooks/operations/security/rotate-argocd-admin.yml \
  --vault-password-file ~/.config/soyspray/recovery/vault-password \
  -e @/absolute/private/rotation-vars.json --check
# Refresh the Vault cutoff and observed resourceVersion before live execution.
python -m scripts.argocd_admin_vault --refresh-cutoff
ansible-playbook playbooks/operations/security/rotate-argocd-admin.yml \
  --vault-password-file ~/.config/soyspray/recovery/vault-password \
  -e @/absolute/private/rotation-vars.json
make argo-login
```

Check mode performs credential/scope validation and reads; it does not rotate.
Verify the old credential gets 401, the new login works, every non-admin Secret
key is unchanged, Applications are Synced/Healthy and no new warning fires.
Use a newly generated private credential for a required admin rollback.
Never re-enable Kubespray's Argo addon. Route rollback goes through a CI-green
PR and a scoped identity/version guarded operation; never apply a broad install.


## Unused Authentik Argo fields

Bootstrap no longer creates or requires the former Argo admin fields.
`retire-authentik-argo-keys.yml` removes exactly those two fields, after checking
consumers, with atomic UID/resourceVersion tests and a new private 0600 copy.
Every unrelated field and the Secret UID must remain unchanged. Supply reviewed
`authentik_runtime_uid`, `authentik_runtime_version`, `authentik_argo_copy` and
`authentik_argo_consumers_verified=true` after the consumer audit, in
a private variables file; run check mode first, then merged-main live execution.
For rollback, use `authentik_argo_action=restore` with that same private copy and
fresh identity/version. It refuses a replacement Secret or existing rollback
fields. This does not restore the old public Argo credential in `argocd-secret`.


Verified on 2026-10-07: exactly the two stale fields were removed; all 20 other
keys, the Secret UID, Argo Secret/configuration and Authentik provider configuration
were unchanged. Authentik and outpost workloads remained Ready with unchanged
specifications; all 38 Applications were Synced and Healthy. Installed source
and blueprints had no references to these fields; envFrom exposes them but no
runtime code consumes them.

## Control terminal certificate

Kubespray renews the control planes' kubeadm certificates. The control terminal
has a separate kubeconfig. Its daily user timer refreshes the existing admin
login when it has six months left. The replacement must match the existing CA
and identity and authenticate through the inventory VIP before the private
kubeconfig is atomically replaced. The source nodes require trusted SSH host
keys and the operator's existing SSH and sudo access. The terminal needs
Python 3 with PyYAML and cryptography 42 or later.

Install from merged main on the control terminal:

```sh
src=playbooks/operations/security/operator-client
install -Dm700 "$src/refresh.py" ~/.local/lib/soyspray-operator-client/refresh.py
mkdir -p ~/.config/systemd/user
install -m600 "$src"/soyspray-operator-client.{service,timer} ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now soyspray-operator-client.timer
systemctl --user start soyspray-operator-client.service
journalctl --user -u soyspray-operator-client.service -n 5
```

## Ubuntu 26.04 Mosquitto profile

The Ubuntu 26.04 host `mosquitto` AppArmor profile can attach to the container
executable and deny its LibreSSL configuration read. The guarded
`mosquitto-apparmor-local.yml` operation verifies the exact distro profile and
loaded enforced policy, then permits the observed `/etc/ssl/libressl.cnf`
read and the projected ConfigMap generation path
`/mosquitto/config/..*/mosquitto.conf`, and permits the isolated probe’s
observed database, temporary database, and log accesses at their exact paths. It
reloads the profile in enforce mode.
Run with the normal inventory and privilege flags, `-e target_node=node-2`
and `--check`; use `-e mosquitto_apparmor_action=apply` only after the check.
A changed existing local include or distro profile stops the operation.
Inspect any new denial separately; this rule does not authorize broader access.
The optional `mosquitto-apparmor-probe.yml` uses disposable files in a private
mount namespace to check the same read and write paths under the loaded profile;
it does not access the production volume or prove persistence rename behavior.
Verify the actual MQTT broker, retained data and Zigbee service after recovery.
After each other node upgrades to 26.04, check and apply the same operation
before scheduling this workload there. A future distro fix can supersede it
only after the local rule is removed through a guarded, verified rollback.
