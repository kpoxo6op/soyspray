# Retiring the example media workload

The ownership exercise started this deployment at zero replicas. Boris is the named contact and platform is the accountable team. The project has no service, ingress, scheduled job, pod or volume claim. The deployment template mounts no volume. There is no user traffic to drain or application data to restore in this exercise.

Remove only the example deployment from Git. Argo prunes it. Keep the project, its owner and this decision. Check that the other two workloads and the three project records remain. Reverting this PR restores the zero-replica example. A real service with callers or persistent data follows the observation, restore and retention procedure in the ownership README.
