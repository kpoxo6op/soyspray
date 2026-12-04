# Cert-manager controllers

Argo CD owns the existing cert-manager controller, webhook, cainjector and CRDs.
The Jetstack chart pins the controllers to `v1.20.5`, with release and namespace
`cert-manager`. The separate [certificate configuration](../cert-manager-config)
Application owns issuers, certificates and reflection. This chart cannot manage
Secrets, Issuers or Certificates through its AppProject.

```sh
make check APP=cert-manager
make diff APP=cert-manager
kubectl -n argocd get application cert-manager
kubectl get certificates -A
kubectl get clusterissuers
```

The comparison requires an already adopted Application and a clean pushed commit.
For initial adoption, render the exact chart and use a server-side dry run;
verify immutable selectors, preserved controller arguments, unchanged credential
and certificate identities, admission and CA injection, and trusted ingress TLS.
The Helm startup check is disabled because admission is verified directly.

Values preserve the existing DNS-01 arguments, pod DNS settings and leader
namespace. Version 1.20 requires the chart's ACME solver image name. The
chart selects its version-matched solver image. The controller keeps its
existing challenge concurrency default. The controller defaults to a new key at renewal. Existing certificates
use explicit `Never` policies for key reuse. Version 1.19.6
uses the ACME metrics label `action` and restricts direct writes to ACME
Order and Challenge resources in the aggregated edit role. The default history
limit is one CertificateRequest per Certificate. Check the etcd snapshot before rollout and validate admission, CA
injection, issuance and existing TLS keys after the controllers roll.

Automated pruning and empty-source deletion retain their false defaults; the
explicit `Prune=false,Delete=false` sync options prevent resource retirement.
Cascading Application deletion is disabled. CRDs use
`crds.keep: true`. Argo respects the CA bundles maintained by cainjector.
Server-side diff asks the API server to compare the live schema, avoiding the
older Argo controller schema for Kubernetes status fields.
The Kubespray cert-manager addon stays disabled. CI resolves the inventory
locally and requires that explicit false value on every host, preventing
upstream's namespace deletion. Never run its enabled addon here.

Rollback changes chart values through a CI-green PR. Keep the Application,
namespace, CRDs, issuers, certificates and Secrets during rollback. Returning
controller ownership to the old fork requires a deliberate reviewed transition;
leave its cert-manager namespace deletion protection intact.

For each controller upgrade, run the isolated issuance check against the
current release and again after Argo reports the new release Healthy.

```sh
ansible-playbook -i inventory/soycluster/hosts.yml -u ubuntu -b apps/cert-manager/verify-issuance.yml
```

It creates a uniquely named namespace, a self-signed issuer and a certificate
with an explicit `Never` private-key rotation policy. Changing the test DNS name
triggers reissuance. The check verifies the new name, increasing revision and
matching public key, then removes the namespace using its UID.
