# Authentik

Authentik provides single sign-on for private cluster applications. The Ansible
input role preserves runtime credentials and publishes blueprints. Argo CD owns
the Authentik Application definitions.

The single worker uses `Recreate` to serialize blueprint processing. Its disruption
budget allows one unavailable worker, so node maintenance can briefly pause
background tasks while Kubernetes starts it on another node. The server budget
still keeps one login server available. Verify the worker returns Ready after
maintenance and investigate failed or delayed tasks; the budget does not
guarantee that an in-flight task completes.

## Normal use

The blueprints define two access groups:

- `media-users` can use Jellyfin.
- `cluster-admins` can use administrative applications and Jellyfin
  administration.

`manifests/blueprints/legacy-forward-auth.yaml` protects browser surfaces through the
Authentik proxy outpost. `manifests/blueprints/native-apps.yaml` defines OpenID Connect
(OIDC) clients for applications that support native sign-in. Jellyfin uses
native OIDC in a browser. Dispatcharr uses forward auth as an access gate and
still requires its local administrator login.

Jellyfin keeps its API outside forward auth so native clients can use Quick
Connect. LAN and Tailscale source restrictions remain separate from Authentik
authorization. Media Helper has no ingress or user interface. Its internal
service uses network rules instead of interactive SSO.

## Application launcher

Open `https://auth.soyspray.vip/if/user/`. Application cards are grouped under
Media, Home, and Cluster. Names describe their use and retain the product name.
Icons use Authentik's built-in [Font Awesome support](https://docs.goauthentik.io/customize/file-picker/).
No external icon host or uploaded asset is required.

The application `group` field is a display category. It does not grant access.
The separate policy bindings still control `media-users` and `cluster-admins`.
Keep application slugs, provider IDs, launch URLs, keys, and bindings unchanged
when changing presentation.

After pushing the reviewed branch and running `make check`, publish only the
blueprints with:

```bash
source soyspray-venv/bin/activate
ansible-playbook -i inventory/soycluster/hosts.yml \
  --become --become-user=root --user ubuntu playbooks/bootstrap-app-inputs.yml \
  --tags authentik-blueprints
```

The command waits for matching file hashes in the ready worker, then runs
Authentik's `apply_blueprint` command. This avoids the hourly discovery delay
when the file watcher misses a ConfigMap update. Check mode skips this step.
Check the launcher after application. Compare application IDs, provider links, and policy bindings
before and after. Check an existing signed-in session and an affected app.
This command does not retarget either Argo Application or configure native apps.
For rollback, use the same command from a pushed branch with the prior blueprints.

## Commands and checks

Run the local checks before deployment:

```bash
source soyspray-venv/bin/activate
pytest -q tests/test_sso.py tests/test_sso_headlamp.py tests/test_sso_legacy_proxy.py tests/test_sso_native_apps.py tests/test_live_tv.py
ansible-playbook -i inventory/soycluster/hosts.yml playbooks/bootstrap-app-inputs.yml --syntax-check --tags authentik
```

After checks pass, merge the pull request. Use this only for private inputs:

```bash
make check
source soyspray-venv/bin/activate
ansible-playbook -i inventory/soycluster/hosts.yml --become --become-user=root --user ubuntu playbooks/bootstrap-app-inputs.yml --tags authentik
```

Check the Argo CD application and workloads:

```bash
kubectl -n argocd get application authentik
kubectl -n authentik get deployment,pod
```

For live acceptance, confirm these results:

1. `https://tv.soyspray.vip` opens Jellyfin.
2. A Jellyfin browser user can sign in through Authentik.
3. A member of `media-users` can use Live TV but cannot open Dispatcharr administration.
4. A member of `cluster-admins` can open Dispatcharr administration.
5. Jellyfin native-client Quick Connect works.

## Limits

Forward auth protects access to an application. It does not add native OIDC to
an application that does not support it. Local recovery accounts remain enabled
for Argo CD, Jellyfin, and other applications that need them.

The role preserves generated client secrets. It updates a hashed pod annotation
to restart existing Authentik consumers when those secrets change. Do not edit
generated secrets in Git.

Argo's local admin credential belongs to the private recovery Vault and its
guarded security operation. Bootstrap updates only the Argo OIDC client input.
The existing `authentik-runtime` Argo admin keys are unused and retained to
preserve that shared Secret and existing consumers; remove them only through
a separate reviewed cleanup. See [Argo access](../argocd/README.md).

## Shutdown and rollback

Authentik has no application-specific shutdown switch. Do not stop identity
services during another application retirement.

To roll back, revert the applicable commit through GitHub. Argo applies the
revert from `main`. Preserve `authentik-runtime` and the PostgreSQL data.
