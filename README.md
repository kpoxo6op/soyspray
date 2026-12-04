# Soyspray

I'm Boris Khasanov, a platform engineering contractor in Auckland. I built
Soyspray on three Lenovo ThinkCentre M920q mini PCs. They run my home
Kubernetes cluster. Home Assistant turns on the lights when I ask, Jellyfin
streams films to my TV, and Immich hosts the photo library. [My CV and contact details](https://github.com/kpoxo6op/cv/blob/main/cv.md)

## How I run it

I use Kubespray and Ansible to set up the machines. When I change an app, I
test it in GitHub CI. For code I maintain, I build a container image, then use
a separate pull request to select the exact build to run. Argo CD deploys it
from `main`. I've also taken each node out of the cluster and brought it back,
one at a time, keeping its disks and checking the services after each drill.
[Applications](apps/) · [Node recovery procedure](playbooks/operations/nodes/)

## When sign-in stopped working

Sign-in was down for three days. The same storage fault that took out the
database replicas also knocked out Prometheus, so I missed the outage. The
kernel logs showed that one node had lost its storage connections. PostgreSQL
was waiting for a replica to confirm writes, and all 100 connections had
filled up. I rebuilt the two replicas, signed in to check the repair, and
set an external service to check every five minutes that monitoring was alive.
The old check ran once a day.
[Incident report](soydocs/incidents/2026-11-20-authentik-cnpg-node1-storage.md)

## The rack I designed

I kept the three ventilated trays from my old rack and designed a PETG frame
around them, with room for the drives, switch and power bricks. When I checked the
printer's toolpath, I found it would print a ring in mid-air around each
screw hole in the lid. I changed the recess to close in two shallow steps. Another part
passed those checks, but its supports fused to the shelf when I printed it.
I printed a revised shelf. Its fit and strength still need a physical test.
[Rack design, test pieces and assembly guide](apps/assembly-guide/)

## Working in this repo

Run `make setup` to install the tools, `make check` to run the checks and
`make help` to list commands. [Cluster inventory](inventory/soycluster/) ·
[Operations playbooks](playbooks/) · [Operator rules](AGENTS.md)
