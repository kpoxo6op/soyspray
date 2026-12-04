export const englishLessons = [
  {
    id: 'placement',
    title: 'Eight spare cores',
    question: 'Parcel prints shipping labels. Why is its new pod still Pending?',
    steps: [
      { label: 'Request', value: '4 CPU', detail: 'The new pod needs four cores on a single machine.' },
      { label: 'Pool', value: '2 + 2 + 2 + 2', detail: 'Each of the four eligible machines has two cores left after existing requests.' },
      { label: 'Event', value: 'FailedScheduling', detail: 'The pod event says Insufficient cpu. Check how much room is left on each machine this pod can use.' },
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
      { label: 'CPU', value: '25m of 1 CPU', detail: 'Parcel uses 0.025 of a core. In Observe → Metrics, compare that with the full core it requests.' },
      { label: 'Memory', value: '140 MiB', detail: 'Check memory peaks for each replica. An OOMKilled restart points to a possible memory shortage.' },
      { label: 'History', value: '7 days', detail: 'Prometheus only shows the past week. Parcel runs its monthly report outside that window.' },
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
      { label: 'Pod', value: 'ownerReferences', detail: 'The pod YAML names its ReplicaSet. That ReplicaSet replaces missing pods. A Deployment manages it.' },
      { label: 'Deployment', value: 'Argo CD', detail: 'Find this Deployment in the Argo tree by name, namespace and cluster. Open the synced commit and source file.' },
      { label: 'Team', value: 'Change history', detail: 'Who looks after the service today? If Git gives few clues, match the account and time in the API audit log to a pipeline run.' },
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
      { label: 'Before', value: '0.5 / 1 = 50%', detail: 'Parcel has two replicas. Each uses half the core it requested. That puts both at the autoscaler’s 50% target.' },
      { label: 'After', value: '0.5 / 0.5 = 100%', detail: 'Halve each replica’s request. It still uses half a core. That now uses 100% of its request.' },
      { label: 'HPA calculation', value: '2 × 100 / 50 = 4', detail: 'The autoscaler calls for four replicas. Split the same work evenly and each uses a quarter core, back at 50% of its request.' },
    ],
    experiment: { prompt: 'Now cap the HPA at three replicas. If all three run and each requests half a core, how much CPU do they request in total?', choices: [
      { label: '2 cores', result: 'Two cores would need four half-core replicas. This HPA caps the count at three.' },
      { label: '1.5 cores', result: 'Three half-core requests add up to 1.5 cores, down from two. At the same total load, each replica now runs above the HPA target. Check peak latency and queue depth.' },
    ] },
    spoken: 'We halved the request and the autoscaler doubled the number of pods. Four pods asking for half a core each still reserve two cores.',
  },
  {
    id: 'storage',
    title: 'A disk with no pod',
    question: 'The old print service is stopped. When can you release the disk holding its labels?',
    steps: [
      { label: 'PVC', value: '80 GiB', detail: 'Nothing has this disk mounted today. Find out when it was last used and how far back customers can request reprints.' },
      { label: 'PV', value: 'Delete', detail: 'This volume’s policy is Delete. Removing the claim can cause the storage system to delete the disk too.' },
      { label: 'Check', value: 'Test restore', detail: 'Check which date the owner needs. Restore a separate copy from that point and try reading a known label.' },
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
      { label: 'Build', value: 'One digest', detail: 'Forty pods share the same image, package build and CVE. Open one issue and list every affected environment.' },
      { label: 'Applicability', value: 'Advisory + VEX', detail: 'Check the build against Red Hat’s advisory. An older version number can still carry the vendor’s fix.' },
      { label: 'Priority', value: 'A live service', detail: 'Who can reach the service? What can its process access? Weigh the impact and known exploitation. Report signs of a local incident to responders.' },
    ],
    experiment: { prompt: 'An agent says fewer findings remain. What would you check first?', choices: [
      { label: 'Scan freshness and coverage', result: 'Only eighty out of a hundred running digests have fresh results. The other twenty are unknown. Check which affected builds were actually replaced.' },
      { label: 'The number of closed tickets', result: 'All duplicate tickets can close while the affected image still runs. Check which digest is deployed and get a fresh scan.' },
    ] },
    spoken: 'I’d give the image owner one issue with every affected deployment attached. When they ship a fix, I’d check which digest is actually running.',
  },
  {
    id: 'platform-cve',
    title: 'A flaw in the OpenShift release',
    question: 'A vendor bulletin names a platform component. How do you know the fix reached the cluster running Parcel?',
    steps: [
      { label: 'Applicability', value: '4.y.7 → 4.y.9', detail: 'These are example versions. The bulletin identifies an affected build in 4.y.7 and a fix in 4.y.9. Match the cluster’s installed release and component build to the bulletin.' },
      { label: 'First cluster', value: 'Staging → production', detail: 'Check that OpenShift offers a supported path, the Operators are healthy and nodes can drain. Run the update in staging. Once the change window is approved, update one production cluster.' },
      { label: 'Verification', value: 'Release + pools + service', detail: 'Check release completion, Cluster Operators and every intended MachineConfigPool. Confirm Parcel still delivers labels and a fresh assessment finds the fixed build.' },
    ],
    experiment: { prompt: 'The first production cluster shows the target version. One worker pool says Degraded. Start the other clusters?', choices: [
      { label: 'Hold the remaining updates', result: 'Read the Degraded reason and the affected nodes’ events. Check their configuration and Parcel’s health. Work with Red Hat support if needed. Resume once recovered and verified.' },
      { label: 'Start them all on the version number alone', result: 'The version alone cannot tell you whether all intended workers finished. A shared cause could disrupt services on the other clusters too.' },
    ] },
    spoken: 'The advisory names a platform build. I’d check the running build, take the supported patch through staging, then watch one production cluster. I want the workers healthy and labels printing before the next cluster goes.',
  },
  {
    id: 'config',
    title: 'Metrics at a public address',
    question: 'A scanner finds an external Route to Parcel’s metrics. How would you confirm the finding?',
    steps: [
      { label: 'Route', value: 'metrics → Service', detail: 'Find the Service behind the live Route. Check where its address is reachable and who has access.' },
      { label: 'Consumer', value: 'Internal scraper', detail: 'Monitoring config shows the scraper using an internal address. Ask the owner whether anyone needs the external one.' },
      { label: 'Change', value: 'Remove external access', detail: 'The agent finds the manifest and drafts the edit. An engineer checks it. The owner agrees when to apply it and how to check monitoring.' },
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
      { label: 'Node', value: 'RHCOS', detail: 'For self-managed CoreOS nodes, the team selects a supported OpenShift release. The nodes update in groups.' },
      { label: 'Container', value: 'Application image', detail: 'The library shipped inside Parcel’s container. Its owner rebuilds the image with the fix and deploys the new digest.' },
      { label: 'Add-ons', value: 'Separate Operator', detail: 'The add-on has its own update channel. Check release compatibility and who updates separate RHEL workers and the infrastructure underneath.' },
    ],
    experiment: { prompt: 'The first worker is waiting for a pod to be evicted. What would you check?', choices: [
      { label: 'Remove the disruption budget', result: 'The budget may be protecting the last healthy replica. First find out why the replacement has not become Ready.' },
      { label: 'Check pod events and spare capacity', result: 'The PodDisruptionBudget protects the last ready replica. There is no room for its replacement in the required zone. Hold further rollouts and resolve the cause. After the update, verify the release and service health.' },
    ] },
    spoken: 'The worker update fixes the host. The library ships inside our app image. We need a new build and we need to see that build running.',
  },
  {
    id: 'retirement',
    title: 'The last old printer',
    question: 'The new worker is printing labels. When can you switch off the old one?',
    steps: [
      { label: 'Signal', value: '30 days without HTTP', detail: 'Nobody visited the old Route for a month. The queue history tells another story. Two days ago the old service handled a reprint.' },
      { label: 'Decision', value: 'Replay an old job', detail: 'The print owner checks that the new worker handles a saved example. The on-call engineer checks the queue. They agree on a window, an observation period and how to switch back.' },
      { label: 'Trial stop', value: '0 replicas', detail: 'Once approved, set the old replica count to zero in Git. Keep its disk and image through the agreed reprint cycle. If jobs pile up, the on-call engineer can bring the old worker back.' },
    ],
    experiment: { prompt: 'During the trial, an old-format label arrives. The new service leaves it in the queue. What now?', choices: [
      { label: 'Bring back the old worker under the agreed plan', result: 'Give that job to the old worker. Check that it printed exactly once. The print owner investigates the missed format before another retirement attempt.' },
      { label: 'Delete the old volume and retry', result: 'The volume may still hold old label data. Deleting it risks losing the fallback and does nothing to help the new service read that format.' },
    ] },
    spoken: 'The old printer still handled a reprint two days ago. I’d keep it available until the replacement can handle that job and we’ve seen a full reprint cycle.',
  },
  {
    id: 'decision',
    title: 'One service, one pilot',
    question: 'What would convince you the Parcel change helped and you can repeat it?',
    steps: [
      { label: 'Before the window', value: 'Agree when to stop', detail: 'Measure label delivery time and queue depth at a normal peak. Agree with the on-call engineer how much slowdown should stop the rollout.' },
      { label: 'First rollout', value: 'One worker group', detail: 'Compare delivery times at similar traffic levels. If the slowdown crosses the agreed threshold, hold the rollout and restore the old CPU request in Git.' },
      { label: 'Report', value: 'Requests + service health', detail: 'Show space freed in the pool, peak delivery time and remaining affected images. For cash savings, identify a machine removed or a purchase deferred.' },
    ],
    experiment: { prompt: 'What helps the team repeat this next month?', choices: [
      { label: 'A list of deleted objects', result: 'The list cannot show what came back or what happened to new resources. Add measurements and the people responsible for checking them.' },
      { label: 'Repeat the checks with the owners', result: 'Hand over the queries, next review date and open decisions. Give new temporary environments an owner and review date. Have the team run the next cycle.' },
    ] },
    spoken: 'Before the change, this pod was waiting for space. Now it runs, and customers still get their labels on time. Those are the two graphs I’d show the team.',
  },
  {
    id: 'governance',
    title: 'Who checks again next month?',
    question: 'Parcel has twelve temporary environments. How does the team keep room for maintenance?',
    steps: [
      { label: 'Inventory', value: '8 of 12', detail: 'Eight environments have a named team and a review date. For the other four, the platform team checks Git and the service catalogue and sets a date to follow up.' },
      { label: 'Maintenance headroom', value: '8 − 6 = 2 CPU', detail: 'With one worker down, eight cores remain. Running services request six. The next label batch needs three on one machine. Even the pool total is one core short.' },
      { label: 'Owner decision', value: 'Next window', detail: 'The platform owner decides whether to make space or move the batch. The team gets the calculation, a list of exceptions with expiry dates and a review before the next maintenance window.' },
    ],
    experiment: { prompt: 'An environment with no known owner requests two cores. Can you count them as spare yet?', choices: [
      { label: 'Count both now', result: 'While those pods run with those requests, the scheduler counts both cores as taken. The batch still has nowhere to go.' },
      { label: 'Confirm its purpose, then verify the space', result: 'Find the person responsible and check usage. After an approved change, read fresh requests on each eligible machine. The team can repeat the same calculation at its next review.' },
    ] },
    spoken: 'With a worker down, we’re already one core short for the next batch. I’d take that to the platform owner before maintenance. We can move the batch or make space and check where it fits.',
  },
]
