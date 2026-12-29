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

The first shadow listener serves the reader at 192.168.20.38 for LAN
comparison. Its HTTPS listener references the reader's existing certificate
through a named ReferenceGrant. The reader permits traffic from this gateway's
labeled proxy pods. Its original ingress and Cloudflare Tunnel stay active.
Before promotion, check the temporary address is free, the existing ingress is
pinned at 192.168.20.20, and ExternalDNS watches only Ingress. The chart's
certgen hook manages internal controller certificates in its namespace.

Verify the two HTTP responses with the actual hostname before moving any route:

```sh
kubectl -n envoy-gateway-system wait --for=condition=Programmed gateway/shadow
kubectl -n reading get httproute shadow-redirect shadow-https -o yaml
curl --noproxy '*' --resolve reading.soyspray.vip:80:192.168.20.38 -I http://reading.soyspray.vip/
for addr in 192.168.20.20 192.168.20.38; do
  curl --noproxy '*' --fail --resolve reading.soyspray.vip:443:"$addr" https://reading.soyspray.vip/ | sha256sum
done
```

Require both routes to report Accepted and ResolvedRefs, the 308 HTTPS redirect
and matching reader content through both endpoints. Verify identical leaf
certificates and continued service through the original public tunnel.
