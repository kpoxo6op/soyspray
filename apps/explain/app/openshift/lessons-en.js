export const englishLessons = [
  {
    id: 'placement',
    title: 'Eight spare cores',
    question: 'Parcel prints shipping labels. Why is its new pod still Pending?',
    steps: [
      { label: 'Request', value: '4 CPU', detail: 'The pod requests four CPU cores. The scheduler looks for one eligible node with room for that request.' },
      { label: 'Pool', value: '2 + 2 + 2 + 2', detail: 'After accounting for existing requests, each of four eligible workers has two cores left. That adds up to eight.' },
      { label: 'Event', value: 'FailedScheduling', detail: 'The pod events say Insufficient cpu. Check which nodes it can use given its zone, labels and taints. Then look at spare capacity on each one.' },
    ],
    experiment: { prompt: 'Which change gives the pod a place to run, assuming all other requirements are met?', choices: [
      { label: 'Free one more CPU on each node', result: 'There are twelve spare cores now, three per node. The pod still has to wait.' },
      { label: 'Free two more CPUs on one node', result: 'That node now has four cores available. The whole request fits.' },
    ] },
    spoken: 'I’d read the scheduling event first. Eight spare cores across four machines can still leave us with nowhere to put a four-core pod.',
  },
  {
    id: 'telemetry',
    title: 'A quiet week',
    question: 'Parcel has another worker that hardly uses any CPU. Can we retire it?',
    steps: [
      { label: 'CPU', value: '25m of 1 CPU', detail: 'In Observe → Metrics, take the rate of container_cpu_usage_seconds_total. Compare it with the CPU request from kube-state-metrics. 25m means 0.025 of a core.' },
      { label: 'Memory', value: '140 MiB', detail: 'container_memory_working_set_bytes measures the memory working set. Check individual replicas for peaks, out-of-memory kills and restarts over the same period.' },
      { label: 'History', value: '7 days', detail: 'Prometheus has a fresh sample, but the local store only goes back a week. The busiest run for this reporting worker happens at month-end.' },
    ],
    experiment: { prompt: 'Where would you look for evidence of real work?', choices: [
      { label: 'Incoming HTTP requests', result: 'The chart reads zero. This worker picks up jobs from a queue. Even a full month of HTTP data would miss those jobs.' },
      { label: 'Queue and job history over a month', result: 'The monitoring archive shows the month-end queue growing. Completed jobs show reports were delivered. Keep the worker and check its size during that peak.' },
    ] },
    spoken: 'I’d check how this thing gets its work. A monthly job can sit quiet for weeks. I’d want to see a month-end run before changing it.',
  },
  {
    id: 'controller',
    title: 'The replica that came back',
    question: 'You removed a Parcel pod. Who brought it back, and where would you change its settings?',
    steps: [
      { label: 'Pod', value: 'ownerReferences', detail: 'The pod YAML points to a ReplicaSet. Its owner reference points to a Deployment. This chain tells you what keeps the replica count steady.' },
      { label: 'Deployment', value: 'Argo CD', detail: 'A label or annotation gives you a clue. In the Argo application tree, match the name, namespace and cluster. Open its repository, source path and synced commit.' },
      { label: 'Team', value: 'Change history', detail: 'Find out who maintains the service today. If the trail runs cold, Kubernetes API audit logs may identify the service account that made the request. Match that account and timestamp to a pipeline run.' },
    ],
    experiment: { prompt: 'Where would you change a Deployment managed by Argo with self-heal enabled?', choices: [
      { label: 'Edit the live Deployment', result: 'The edit takes effect in the cluster. When Argo compares it with Git, it can restore the previous value.' },
      { label: 'Edit the manifest in the application repo', result: 'Once approved and synced, check the deployed commit and actual replica count. For a workload managed by an Operator, find the custom resource it watches first.' },
    ] },
    spoken: 'I’d follow the pod back to its Deployment. If Argo manages it, I’d open the app in Argo and find the file in Git that sets the replica count.',
  },
  {
    id: 'autoscaling',
    title: 'Half the request',
    question: 'Each Parcel API replica requests one core. What happens if you halve that request?',
    steps: [
      { label: 'Before', value: '0.5 / 1 = 50%', detail: 'Two replicas each use half a core. The Horizontal Pod Autoscaler targets 50% CPU utilisation relative to the request. Both replicas are ready and both report metrics.' },
      { label: 'After', value: '0.5 / 0.5 = 100%', detail: 'At the first reading, demand is unchanged. The denominator has halved. CPU utilisation now reads twice the target.' },
      { label: 'HPA calculation', value: '2 × 100 / 50 = 4', detail: 'In this simple example the HPA asks for four replicas. With traffic evenly split, each would use a quarter core. HPA settings and rollout delays affect the real result.' },
    ],
    experiment: { prompt: 'After scaling up, how much CPU request have you freed?', choices: [
      { label: 'One core', result: 'That would be true with two replicas. Try the calculation with four.' },
      { label: 'Zero', result: 'Before, 2 × 1 = 2 cores. Afterwards, 4 × 0.5 = 2 cores. Two extra copies may also use more memory. Check replica count, latency and total requests after the peak.' },
    ] },
    spoken: 'We halved the request and the autoscaler doubled the number of pods. Four pods asking for half a core each still reserve two cores.',
  },
  {
    id: 'storage',
    title: 'A disk with no pod',
    question: 'The old print service is stopped. When can you release the disk holding its labels?',
    steps: [
      { label: 'PVC', value: '80 GiB', detail: 'Nothing mounts this claim today. Check mount history, the reprint schedule and how long customers can request old labels.' },
      { label: 'PV', value: 'Delete', detail: 'The bound PersistentVolume has the Delete reclaim policy. Deleting the claim can cause the storage system to delete the disk.' },
      { label: 'Check', value: 'Test restore', detail: 'Agree retention and the required recovery point with the data owner. Restore a copy in isolation and read a known label.' },
    ],
    experiment: { prompt: 'Operators still promise reprints for last month. What would you do?', choices: [
      { label: 'Delete the claim once the Git change merges', result: 'Git holds the manifest. The disk holds the labels. Restoring YAML alone will not bring back a label.' },
      { label: 'Trace a reprint request', result: 'The trace leads to the old disk. Keep it while the owner validates a replacement and decides how long the data needs to stay.' },
    ] },
    spoken: 'Before deleting that volume, I’d restore a copy and ask the team to open an old shipping label. That checks we can actually get their data back.',
  },
  {
    id: 'findings',
    title: 'Forty copies of one alert',
    question: 'A scanner flags one package in forty Parcel pods. How many fixes do you need to investigate?',
    steps: [
      { label: 'Build', value: 'One digest', detail: 'Match the image digest, package build and CVE. Group alerts with the same cause and keep the list of environments exposed to it.' },
      { label: 'Applicability', value: 'Advisory + VEX', detail: 'For a Red Hat package, compare the installed build with the vendor advisory and affected-product status. A build can contain a backported fix while keeping an older upstream version.' },
      { label: 'Priority', value: 'A live service', detail: 'Check reachability, process privileges, service impact and evidence of exploitation in the wild. Take evidence of a local incident to the incident response team.' },
    ],
    experiment: { prompt: 'An agent says fewer findings remain. What would you check first?', choices: [
      { label: 'Scan freshness and coverage', result: 'Only eighty out of a hundred running digests have fresh results. The other twenty are unknown. Check which affected builds were actually replaced.' },
      { label: 'The number of closed tickets', result: 'All duplicate tickets can close while the affected image still runs. Check which digest is deployed and get a fresh scan.' },
    ] },
    spoken: 'I’d give the image owner one issue with every affected deployment attached. When they ship a fix, I’d check which digest is actually running.',
  },
  {
    id: 'config',
    title: 'Metrics at a public address',
    question: 'A scanner finds an external Route to Parcel’s metrics. How would you confirm the finding?',
    steps: [
      { label: 'Route', value: 'metrics → Service', detail: 'Read the live Route and its ingress status. Find the target Service. Verify where the address is reachable and whether access is protected.' },
      { label: 'Consumer', value: 'Internal scraper', detail: 'Read the monitoring configuration and check with the service owner. In this example only the internal scraper needs the endpoint.' },
      { label: 'Change', value: 'Remove external access', detail: 'An agent can collect object references and Git history and draft a change. An engineer checks the evidence. The owner agrees on a window and a monitoring check.' },
    ],
    experiment: { prompt: 'How would you verify the approved change?', choices: [
      { label: 'Check that the PR merged', result: 'The repository changed. You still need to establish whether the cluster picked it up and monitoring still receives data.' },
      { label: 'Check both paths', result: 'The external address no longer serves metrics. The internal scraper collected fresh samples. Their timestamps fall after the change.' },
    ] },
    spoken: 'I’d check who really uses that endpoint. After the change I want to see the external path closed and fresh samples still coming in.',
  },
  {
    id: 'patch',
    title: 'Two separate updates',
    question: 'The worker has been updated. Why is Parcel still running a vulnerable library?',
    steps: [
      { label: 'Node', value: 'RHCOS', detail: 'On self-managed OpenShift the platform team selects a supported release. The Cluster Version Operator coordinates the update. The Machine Config Operator rolls it out to CoreOS nodes in pools.' },
      { label: 'Container', value: 'Application image', detail: 'Parcel loads the library from its own image. The image owner rebuilds it with the fixed dependency and deploys the new digest.' },
      { label: 'Add-ons', value: 'Separate Operator', detail: 'An installed add-on can have its own update channel and compatibility requirements. Establish who handles any RHEL workers and the underlying infrastructure.' },
    ],
    experiment: { prompt: 'The first worker is waiting for a pod to be evicted. What would you check?', choices: [
      { label: 'Remove the disruption budget', result: 'The budget may be protecting the last healthy replica. First find out why the replacement has not become Ready.' },
      { label: 'Check pod events and spare capacity', result: 'The PodDisruptionBudget protects the last ready replica. There is no room for its replacement in the required zone. Hold further rollouts and resolve the cause. After the update, verify the release and service health.' },
    ] },
    spoken: 'The worker update fixes the host. The library ships inside our app image. We need a new build and we need to see that build running.',
  },
  {
    id: 'decision',
    title: 'One service, one pilot',
    question: 'What would convince you the Parcel change helped and you can repeat it?',
    steps: [
      { label: 'Before the window', value: 'Agree when to stop', detail: 'The Parcel owner and on-call engineer pick a signal they already trust. Here they use label delivery time and queue depth during a normal peak. Record the baseline and agree when to stop.' },
      { label: 'First rollout', value: 'One worker group', detail: 'Compare similar traffic before and after. If delivery time exceeds the agreed threshold, hold further changes. For a request change, restore the previous setting in Git.' },
      { label: 'Report', value: 'Requests + service health', detail: 'Show how much capacity became available for scheduling, how the service handled peak traffic and how many running digests still need attention. To claim cash savings, identify a machine removed or a purchase deferred.' },
    ],
    experiment: { prompt: 'What helps the team repeat this next month?', choices: [
      { label: 'A list of deleted objects', result: 'The list cannot show what came back or what happened to new resources. Add measurements and the people responsible for checking them.' },
      { label: 'Repeat the checks with the owners', result: 'Hand over the queries, next review date and open decisions. Give new temporary environments an owner and review date. Have the team run the next cycle.' },
    ] },
    spoken: 'Before the change, this pod was waiting for space. Now it runs, and customers still get their labels on time. Those are the two graphs I’d show the team.',
  },
]
