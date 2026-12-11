# Project ownership

Argo CD reconciles the three exercise projects from `desired/`. Each contains an idle deployment. The namespace and deployment both carry the accountable team, current contact, next review date and escalation queue. Boris is the initial contact. Repository maintainers own the queue and can change the contact in a pull request. The exercise grants no user permissions.

Use `python3 apps/explain/ownership-lab/audit.py --live` to check the cluster, or omit `--live` to check Git. The Project ownership review workflow checks PRs and runs every Monday. Inspect the failing run for the affected resource. A missing contact or overdue review opens a question for the maintainers. Review dates need a fresh owner confirmation before renewal.

For an unclaimed workload, inspect callers, traffic over a full business cycle, scheduled jobs, secrets and volumes with the service team. Record the last known contact, replacement or retirement decision in a PR. Stop traffic and scale down during an agreed window. Keep the rollback revision and watch for returning users. Retiring a stateful workload requires a tested restore, an agreed retention period and a person responsible for the retained data. Remove the workload through Git after review. Leave persistent data and namespaces under separate retention decisions.

To register the lab, run `ansible-playbook apps/explain/ownership-lab/projects.yml`. This installs its scoped Argo project and application. An isolated review can be replayed with `--as-of YYYY-MM-DD`, which only changes the audit clock.
