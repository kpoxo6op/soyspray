# Envoy Gateway

The Envoy Gateway Application installs the eight extension CRDs from v1.10.0
after the standard Gateway API reaches v1.6.1. Its AppProject grants only CRD
ownership. The existing ingress controller continues serving traffic during
this step.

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
