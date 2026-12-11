# Project ownership exercise

Run `ansible-playbook apps/explain/ownership-lab/projects.yml` from the Soyspray checkout. Three dedicated namespaces each hold one deployment scaled to zero. The exercise uses no disks or running containers. List the projects with `kubectl get ns -l soyspray.vip/exercise=ownership -L soyspray.vip/owner`. Each workload has its own owner label so a deployment can be audited separately from its namespace.
