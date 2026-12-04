# Soyspray

Soyspray is a home Kubernetes cluster that runs home automation, television
and a photo library on three Lenovo ThinkCentre M920q mini PCs. All three
machines run workloads and share the Kubernetes control plane.

## What runs here

- **Home automation.** Zigbee2MQTT sends device readings to Home Assistant
  through the Mosquitto message broker. Voice commands stay on the local
  network, where speech recognition and synthesis run alongside Home Assistant.
  [Voice pipeline](apps/voice-assistant/)
- **Television.** Jellyfin serves the media library and live channels to the
  TV. It runs on node-0 for access to the media disk and Intel hardware video
  transcoding. Dispatcharr supplies the live channel lineup. [Jellyfin setup](apps/jellyfin/)
- **Photos.** Immich keeps the original files on a persistent volume and photo
  metadata in PostgreSQL. Every 30 minutes a backup job saves a database
  snapshot together with the originals it references. [Photo storage and backups](apps/immich/)

The cluster also hosts Obsidian LiveSync, Vaultwarden and Authentik for
single sign-on. [Application catalog](apps/)

## Changes and operations

Kubespray provisions the nodes. Ansible handles private configuration and
recovery. Application changes go through GitHub CI, then Argo CD applies the
manifests from `main`. For locally developed services, a separate pull request
pins the tested container image by digest. [Cluster architecture](docs/architecture.md)

Prometheus evaluates alerts. Grafana shows metrics alongside pod logs and
Kubernetes events collected in Loki. An external watchdog detects when the
cluster stops sending alerts. [Monitoring and alert routing](apps/loki/)

Longhorn replicates persistent volumes across nodes. Restore drills check
whether applications can use their backups. The Immich drill starts a
separate copy of the service with a restored database and photo library.
[Restore procedures](playbooks/operations/recovery/)
