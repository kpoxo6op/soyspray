# Envoy Gateway

The Envoy Gateway Application installs the eight extension CRDs from v1.10.1
alongside Gateway API v1.6.3. After the extensions are Established, Argo CD deploys the checked-in official controller chart into `envoy-gateway-system`. The chart was extracted from OCI v1.10.1 digest `sha256:5f9c690878489c3560d841a73a9d1228ed6616bbb4e40844aee9a853e0fdee9a`; review chart changes with each upgrade.
The chart uses the inventory DNS domain and separately owned schemas. The
existing ingress controller continues serving traffic until route cutover.

Render and check the candidate against the cluster:

```sh
kubectl kustomize apps/envoy-gateway/manifests |
  kubectl apply --server-side --dry-run=server -f -
```

Before promotion, verify the Gateway API standard schemas and admission policy
and take a fresh etcd snapshot. After sync, each extension must be Established
and discoverable under `gateway.envoyproxy.io`. Check the Application is Synced
and Healthy. Automatic pruning and cascading deletion are disabled. Keep CRDs
and their stored objects when rolling back a controller.


Verify the controller rollout and its namespace-scoped admission webhook:

```sh
kubectl -n envoy-gateway-system rollout status deployment/envoy-gateway
kubectl -n envoy-gateway-system get service envoy-gateway
kubectl get gatewayclasses.gateway.networking.k8s.io
```

This stage creates no GatewayClass or Gateway. Verify the original ingress
addresses, TLS and redirects before adding a Gateway on a separate address.
The chart's certgen hook manages controller certificates inside its namespace.
Keep generated Secrets through any rollback.
