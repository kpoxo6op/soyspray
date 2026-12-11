# Domain health

The exporter checks domain expiry, Cloudflare zone status, and authoritative
nameservers. Prometheus reads its metrics, and the existing Healthchecks identity
receives its scheduled result. Keep these checks independent of laptop diagnosis.

The native root owns the existing Application and a dedicated AppProject. The app
keeps its manifests in `manifests/` and source in `app/`. The exporter runs from
a pinned GHCR image. Source edits build an image and open a separate digest
promotion; they do not change the running exporter. Service, Deployment,
namespace, and provider identities are preserved.

```sh
make check APP=domain-health
make diff APP=domain-health
kubectl -n argocd get application domain-health -o yaml
```

Merge the pull request to deploy. Verify the `main` Argo comparison, running
image digest, resource identities, Secret hashes,
metrics scrape, recent successful checks, and the independent check identity.
Smoke and isolated recovery are unknown until maintained operations exist.

Bootstrap preserves the two existing Secrets. Matching inputs make no change;
conflicting or incomplete inputs stop before any writes. Missing Secrets use
native create, so a competing creation is not overwritten. Check mode validates
inputs and skips Secret creation. This path does not read `.env` or rotate tokens.

For missing identities, restore these values from an off-cluster Ansible Vault
file: `domain_health_cloudflare_api_token`, `domain_health_healthchecks_ping_url`,
and `domain_health_expected_nameservers`. The last value is a comma-separated
nameserver list. Keep the original provider and Healthchecks identities. Keep the
Vault password outside the cluster. Use the inventory and privilege options in
AGENTS.md with `apps/domain-health/bootstrap.yml --ask-vault-pass
-e @/private/domain-health.vault.yml`, first with `--check`, then without it.

The app has no persistent volume. Preserve its private bootstrap inputs for
recovery. A full recreation and independent delivery check remain unknown.
To roll back, revert the pull request; Argo CD reconciles. Do not delete the app, namespace, or identities as a rollback step.

## Build and promote the runtime

The Dockerfile uses the exact upstream Python base digest previously observed
on the live exporter. The image contains only the standard-library runtime,
runs as UID 1000, and installs no startup patches. GitHub checks the image without
external network access, including its real entrypoint and HTTP failure state.

A source merge publishes a tested GHCR image and opens a draft promotion. The
promotion changes only the digest. Runtime command or mount overrides stop the
promotion for a separate configuration review. Environment Secret references,
selectors, resources, ports, probes, and container restrictions stay unchanged.
Do not merge or deploy automatically.

Run `make check APP=domain-health` locally and review the image workflow result.
Docker is needed only for the native image checks; GitHub runs them when it is
unavailable locally. Roll back the digest and dependent configuration together.

The domain-health namespace enforces the Kubernetes v1.35 restricted pod
profile. Bootstrap reads the labels from `namespace.yaml`. To update an existing
namespace from the control laptop, select the Soyspray kubeconfig and run
`ansible-playbook apps/domain-health/namespace-policy.yml`. This updates the
namespace labels without restarting the exporter. Check a server-side dry run
of its current pod template before changing the policy version.
