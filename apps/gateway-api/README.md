# Gateway API

Argo CD owns the standard Gateway API CRDs from the upstream v1.6.1 release.
Kubespray's Gateway API addon stays disabled. The schema updates precede the ingress
migration. The existing controller continues serving traffic during adoption.

The v1.5 release adds the standard ListenerSet and TLSRoute APIs and the
upstream safe-upgrades admission policy and binding. Check for an accepted
policy and a binding with the Deny action after sync. The v1.6 release also adds standard TCPRoute and UDPRoute. Its policy prevents
unsupported channel changes and older bundle versions.

Before promotion, inventory Gateway API objects across all namespaces, inspect
the CRD UIDs, field managers and stored versions, and take the foundation etcd
snapshot. The initial inventory had five v1.3.0 CRDs and zero Gateway API
objects. In v1.4.1 BackendTLSPolicy joins the standard channel. Reassess
adoption if another controller has claimed any of these schemas.

Render and check the changes against the API server from the repository root.

```sh
kubectl kustomize apps/gateway-api/manifests > /tmp/soyspray-gateway-api.yaml
kubectl apply --server-side --force-conflicts --field-manager=argocd-controller \
  --dry-run=server -f /tmp/soyspray-gateway-api.yaml
```

Server-side apply transfers the upstream schema fields from the legacy
kubectl manager. After sync, check that all ten CRDs are Established, the
original UIDs and stored versions are intact, and the API server serves each
resource. Preserve the CRDs during rollback. Before reverting a schema, check
each stored version and object for compatibility. A route or storage migration
requires its own reviewed operation.
