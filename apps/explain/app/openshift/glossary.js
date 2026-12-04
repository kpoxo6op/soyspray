// Short definitions scoped to the current example.
export const glossary = {
  placement: {
    en: 'A CPU request reserves room in the scheduler’s calculation. Zone, labels and taints determine which machines the pod can use.',
    ru: 'CPU request — сколько ядер планировщик учитывает при размещении. Зона, метки и ограничения нод (taints) определяют, какие машины подходят.',
  },
  telemetry: {
    en: 'CPU usage comes from the rate of container_cpu_usage_seconds_total. kube-state-metrics reports requests. container_memory_working_set_bytes tracks the memory working set.',
    ru: 'Расход CPU — скорость роста container_cpu_usage_seconds_total. Запросы отдаёт kube-state-metrics. Рабочий набор памяти показывает container_memory_working_set_bytes.',
  },
  controller: {
    en: 'ownerReferences point to the controlling Kubernetes object. In Argo CD, the synced commit identifies the version of the manifests applied from Git.',
    ru: 'ownerReferences связывают объект Kubernetes с управляющим объектом. Synced commit в Argo CD указывает на применённую версию манифестов из Git.',
  },
  autoscaling: {
    en: 'A replica is one running copy. Here the HPA adjusts the replica count to keep average CPU usage at half of each request. The example assumes ready replicas, fresh metrics and no scaling cap.',
    ru: 'Реплика — одна копия приложения. Здесь HPA меняет число копий, чтобы средний расход CPU составлял половину запроса. В примере все копии готовы, метрики свежие, предел масштабирования ещё не достигнут.',
  },
  storage: {
    en: 'A PVC is the application’s storage claim. A PV represents the volume it gets. The PV’s reclaim policy controls what happens when that claim is released.',
    ru: 'PVC — заявка приложения на хранение. PV — выделенный том. Его reclaim policy определяет судьбу тома после освобождения заявки.',
  },
  findings: {
    en: 'An image digest identifies exact image content. A CVE names a vulnerability. A VEX statement records whether a particular product or build is affected.',
    ru: 'Digest идентифицирует точное содержимое образа. CVE — номер уязвимости. Запись VEX сообщает, затронута ли конкретная сборка или продукт.',
  },
  config: {
    en: 'A Route gives a Service a hostname. The ingress setup determines who can reach it. A scraper periodically reads the metrics endpoint.',
    ru: 'Route задаёт имя хоста для Service. Доступность адреса зависит от ingress. Сборщик периодически читает метрики по этому адресу.',
  },
  patch: {
    en: 'CVO coordinates the OpenShift release. MCO applies host changes to CoreOS node pools. A disruption budget protects ready replicas during a voluntary drain.',
    ru: 'CVO координирует релиз OpenShift. MCO применяет изменения ОС к группам CoreOS-нод. Бюджет доступности ограничивает добровольное выселение реплик во время drain.',
  },
  decision: {
    en: 'A baseline is a measurement taken before a change. Compare it with another busy period at similar traffic. Spare requested CPU lets the scheduler place more work.',
    ru: 'Исходный замер делают до изменения. Для сравнения берут следующий пик при сходной нагрузке. Освобождённый резерв CPU позволяет разместить новые pod.',
  },
  retirement: {
    en: 'A trial stop scales the old worker to zero while keeping the means to restart it. Its image, manifests and data each need to survive that window.',
    ru: 'При пробной остановке старый обработчик имеет ноль реплик. Для возврата должны сохраниться его образ, манифесты и данные.',
  },
  governance: {
    en: 'Maintenance headroom is the room left while a worker is unavailable. A review date tells the team when to recheck a temporary environment’s purpose.',
    ru: 'Резерв на обслуживание — место, оставшееся при недоступной ноде. Дата пересмотра подсказывает команде, когда снова проверить назначение временного окружения.',
  },
  'platform-cve': {
    en: 'A z-stream patch stays on the same minor release. The OpenShift release carries core components. Add-on Operators follow their own channels. App image fixes go to the team that rebuilds that image.',
    ru: 'Z-stream — исправление в рамках одной минорной версии. Основные компоненты идут с релизом OpenShift. У дополнительных Operators отдельные каналы. Образ приложения обновляет команда, которая его собирает.',
  },
}
