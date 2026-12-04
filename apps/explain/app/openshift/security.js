// All counts, builds and scores below belong to the fictional Parcel cluster.
export const securityEn = [
  {
    id: 'inventory',
    title: 'The twenty missing scans',
    question: 'The dashboard looks quieter today. How much of Parcel can the scanner still see?',
    steps: [
      { label: 'Running builds', value: '100 digests', detail: 'Start with the image IDs reported by running containers. Count each digest once and keep the namespaces and workloads using it. A registry also holds old builds that may never have run.' },
      { label: 'Fresh results', value: '80 of 100', detail: 'In this example the team wants results under 24 hours old. Join the scanner records to those exact digests. Check both the scan time and the age of the vulnerability data used.' },
      { label: 'Missing evidence', value: '12 stale + 8 missing', detail: 'Twelve builds have old results. Eight have none. Check scanner health, supported image formats and access to the affected registries. List those twenty builds as unknown.' },
    ],
    experiment: { prompt: 'The dashboard now has half as many alerts. What can you report?', choices: [
      { label: 'Risk fell by half', result: 'A broken registry integration could produce the same chart. Compare the same set of builds across both dates and check whether an affected digest was actually replaced.' },
      { label: 'Coverage is 80% for running digests', result: 'You can name the twenty gaps and who will investigate them. Assess platform release and node findings separately. Check configuration findings against live settings. An image scan covers only one part of the cluster.' },
    ] },
    terms: 'A digest identifies image content. A tag such as stable can point to a different build tomorrow. Red Hat Advanced Cluster Security (RHACS) provides workload, node and platform vulnerability views. Configuration alerts need the current object and its effective settings.',
    spoken: 'I’d start by counting what we actually run. If twenty images have no fresh result, I want that written down before we claim things got better.',
  },
  {
    id: 'applicability',
    title: 'One version, two builds',
    question: 'The scanner flags library 2.4 in two images. Why might only one need a fix?',
    steps: [
      { label: 'Package inventory', value: '2.4 in both', detail: 'Read the package identity from each exact image. For an RPM, record its name, epoch, version, release and architecture. Check who supplied it and which product stream it belongs to.' },
      { label: 'Vendor record', value: '2.4-7 → 2.4-8', detail: 'In this fictional stream the vendor fixed the bug in release 8 while keeping version 2.4. Its advisory names that build. A backport brings a fix to an older supported version.' },
      { label: 'Decision', value: 'Build 7 affected', detail: 'Attach the advisory and exact product match to the affected build. Record build 8 as fixed for this issue. If the vendor is still investigating, leave that case open and check again when its statement changes.' },
    ],
    experiment: { prompt: 'Parcel also bundles a separate copy of the library. Can you use the RPM advisory to clear that copy?', choices: [
      { label: 'Yes, both are version 2.4', result: 'They can have different source, build flags or patches. The RPM advisory only establishes status for the products it identifies.' },
      { label: 'Check the bundled copy separately', result: 'Find the component in the image’s software inventory, identify its supplier and track its own advisory. If the application team built it, send them the digest and the unresolved evidence.' },
    ] },
    terms: 'A Red Hat Security Advisory (RHSA) lists fixes for named products. VEX records a supplier’s assessment for a particular product and vulnerability. Look for affected, fixed, not affected or under investigation. An absent statement leaves a question open.',
    spoken: 'I’d check the whole build number. Two packages can both say 2.4 when only one contains the vendor’s fix.',
  },
  {
    id: 'priority',
    title: 'Which fix goes first?',
    question: 'The release team has one change window. Which of these two fictional findings would you take to them?',
    steps: [
      { label: 'Severity', value: 'A 9.8 · B 8.1', detail: 'Finding A affects a stored image. Check that it has no running copies and whether a pipeline plans to deploy it. Finding B affects a component currently serving production traffic.' },
      { label: 'Threat evidence', value: 'A: EPSS 60% · B: KEV', detail: 'A has a high estimated chance of exploitation somewhere in the wild in the next 30 days. B is already on CISA’s list of vulnerabilities known to have been exploited.' },
      { label: 'Local impact', value: 'B serves Parcel', detail: 'For B the installed build and required settings match the advisory. The affected endpoint is reachable and handles sensitive requests. Confirm the supported fix and propose B for the window.' },
    ],
    experiment: { prompt: 'What would you do with A while the platform team works on B?', choices: [
      { label: 'Mark it resolved', result: 'The affected image still exists. A scheduled deployment could move it into production tomorrow. Closing the ticket loses that dependency.' },
      { label: 'Ask the image owner to replace it before rollout', result: 'Give the owner the digest and next deployment date. Revisit the priority if someone deploys it. Evidence of compromise in your own cluster goes to incident response immediately.' },
    ] },
    terms: 'CVSS describes technical severity. EPSS estimates the chance of exploitation in the wild in a 30-day window. KEV records known exploitation. For the local decision also check affectedness, reachability, privileges, business impact and whether a mitigation actually works.',
    spoken: 'I’d take B first. We know it affects a service we run, and people are already exploiting it elsewhere. I’d also check who plans to ship image A.',
  },
  {
    id: 'remediation',
    title: 'One Route setting',
    question: 'Parcel’s platform-owned status page should serve its content over HTTPS. Why does ordinary HTTP still return the page?',
    steps: [
      { label: 'Read the live Route', value: 'Allow', detail: 'This Route terminates TLS at the router. Its spec.tls.insecureEdgeTerminationPolicy is Allow, so an HTTP request can receive page content. Find the Git manifest or custom resource that manages it.' },
      { label: 'Approve one change', value: 'Redirect', detail: 'Check that clients can follow redirects and trust the HTTPS certificate. The platform owner approves a small change to Redirect. Save the previous config and agree what to do if probes start failing.' },
      { label: 'Check both paths', value: 'HTTP 3xx · HTTPS 200', detail: 'After sync, confirm the HTTP response points to the intended HTTPS host. Validate the certificate, status and expected page over HTTPS. Keep watching the callers and error rate through the agreed window.' },
    ],
    experiment: { prompt: 'Does that redirect also encrypt the connection from the router to the pod?', choices: [
      { label: 'Yes, the outside URL is HTTPS', result: 'The router terminates TLS on an edge Route. The redirect changes how the client reaches the router. The backend connection still has its own transport settings.' },
      { label: 'Check the backend requirement separately', result: 'If policy requires that second hop to be encrypted, review a re-encrypt Route and backend trust with the service owner. That is a separate change. An application image fix still belongs with the team that builds the image.' },
    ] },
    terms: 'A configuration finding can exist without a CVE. For OpenShift release components use a supported release update. Add-on Operators have their own supported upgrade paths. A major upgrade, hardware fix or application rebuild needs the team authorised to deliver it.',
    spoken: 'I’d try the old HTTP address after the change. I want to see the redirect, follow it, and check it takes me to the right page with a valid certificate.',
  },
  {
    id: 'verification',
    title: 'One replica left',
    question: 'The fixed build has shipped. What would convince you that the exposure is gone?',
    steps: [
      { label: 'Baseline', value: '6 affected replicas', detail: 'The initial record names two production Deployments and all six running replicas. Keep that view so a completed rollout on the first Deployment cannot hide an old pod on the second.' },
      { label: 'After rollout', value: '5 fixed · 1 old', detail: 'Read current image IDs from the live pods. The sixth pod still serves traffic from the old image. Find which controller owns it and why its replacement has not become Ready.' },
      { label: 'Closure', value: '6 of 6 replaced', detail: 'Verify both Deployments point to the approved digest and all six replicas are healthy. Recheck the affected package with current security data. Record the live result, exposure window and service checks.' },
    ],
    experiment: { prompt: 'A different confirmed finding has no supported fix yet. How would you handle it?', choices: [
      { label: 'Suppress the alert and mark it fixed', result: 'The underlying exposure survives the dashboard change. The next reviewer needs to know which builds still run, what protects them and how long that decision lasts.' },
      { label: 'Record a time-limited exception', result: 'Document the residual risk, the person authorised to accept it, the working mitigation and a review date. Reopen sooner if the advisory changes, the service becomes reachable, or a supported fix ships.' },
    ] },
    terms: 'For twenty teams, group duplicate scanner records by affected component and build, keeping every live deployment attached. Compare new confirmed issues, verified fixes, overdue high-risk exposures and scan coverage week by week. Give one person each cross-team dependency to chase.',
    spoken: 'Five pods are fixed. One is still serving the old image. I’d keep the issue open until we can account for that last pod too.',
  },
];

export const securityRu = [
  {
    id: 'inventory',
    title: 'Двадцать пропущенных сканов',
    question: 'Алертов стало меньше. Какую часть работающего Parcel сканер вообще видит?',
    steps: [
      { label: 'Работающие сборки', value: '100 digest', detail: 'Возьми идентификаторы образов из статуса работающих контейнеров. Каждый digest посчитай один раз и сохрани список сервисов и namespace, где он запущен. В реестре останутся и давно забытые образы.' },
      { label: 'Свежие результаты', value: '80 из 100', detail: 'В этом примере команда договорилась считать свежим результат за последние сутки. Сопоставь сканы с точными digest. Проверь время сканирования и дату базы уязвимостей, по которой его провели.' },
      { label: 'Пробелы', value: '12 старых + 8 без скана', detail: 'По двенадцати сборкам данные устарели, ещё восемь вообще отсутствуют. Проверь состояние сканера, поддерживаемые форматы и доступ к реестрам этих образов. Статус всех двадцати пока неизвестен.' },
    ],
    experiment: { prompt: 'Число алертов упало вдвое. Какой вывод уже можно сделать?', choices: [
      { label: 'Риск снизился вдвое', result: 'Тот же график получится, если сканер потерял доступ к реестру. Сравни одинаковый набор сборок на обе даты и посмотри, какие уязвимые digest действительно заменили.' },
      { label: 'Свежими сканами покрыто 80% digest', result: 'Можно назвать двадцать пробелов и назначить ответственных за проверку. Для версии платформы и нод нужна отдельная сверка. Для конфигурации смотри действующие настройки. Скан образов покрывает лишь часть кластера.' },
    ] },
    terms: 'Digest идентифицирует содержимое образа. Тег stable завтра может указывать на другую сборку. Red Hat Advanced Cluster Security (RHACS) отдельно показывает находки по приложениям, нодам и платформе. Для ошибки конфигурации проверь сам объект и настройку в кластере.',
    spoken: securityEn[0].spoken,
  },
  {
    id: 'applicability',
    title: 'Одна версия, две сборки',
    question: 'Сканер нашёл библиотеку 2.4 в двух образах. Почему исправление может понадобиться только одному?',
    steps: [
      { label: 'Состав образа', value: 'В обоих 2.4', detail: 'Сверь данные пакета внутри каждого образа. Для RPM нужны имя, epoch, версия, выпуск и архитектура. Узнай, кто поставил пакет и к какой ветке продукта он относится.' },
      { label: 'Данные поставщика', value: '2.4-7 → 2.4-8', detail: 'В нашей вымышленной ветке поставщик исправил ошибку в выпуске 8 и сохранил номер версии 2.4. В его бюллетене указан исправленный выпуск. Такой перенос исправления в старую поддерживаемую версию называют backport.' },
      { label: 'Вывод', value: 'Уязвим выпуск 7', detail: 'Приложи бюллетень и точное совпадение продукта к сборке 7. Для сборки 8 укажи, что исправление уже включено. Если поставщик ещё разбирается, оставь вопрос открытым и вернись к нему при обновлении бюллетеня.' },
    ],
    experiment: { prompt: 'В приложении Parcel лежит ещё одна копия этой библиотеки. Достаточно бюллетеня про RPM?', choices: [
      { label: 'Да, версия тоже 2.4', result: 'У копий могут отличаться исходники, параметры сборки и патчи. Бюллетень RPM даёт основание для вывода только по указанным в нём продуктам.' },
      { label: 'Проверить вторую копию отдельно', result: 'Найди компонент в списке зависимостей образа, определи его поставщика и сверь его бюллетень. Если библиотеку собрала команда приложения, передай ей digest и то, что ещё нужно выяснить.' },
    ] },
    terms: 'RHSA — бюллетень безопасности Red Hat с исправлениями для названных продуктов. VEX — заключение поставщика о конкретной уязвимости в конкретном продукте. Возможные ответы включают «затронут», «исправлен», «не затронут», «исследуется». Без заключения вопрос остаётся открытым.',
    spoken: securityEn[1].spoken,
  },
  {
    id: 'priority',
    title: 'Что исправлять первым?',
    question: 'У команды одно окно изменений. С какой из двух вымышленных находок ты к ней придёшь?',
    steps: [
      { label: 'Тяжесть', value: 'A 9,8 · B 8,1', detail: 'A нашли в образе из реестра. Убедись, что его сейчас нигде не запустили, и проверь ближайшие релизы. B касается компонента, который обслуживает запросы в production.' },
      { label: 'Сведения об эксплуатации', value: 'A: EPSS 60% · B: KEV', detail: 'Для A модель оценивает высокую вероятность эксплуатации где-либо в ближайшие 30 дней. Для B уже есть свидетельства эксплуатации в реальных системах: CISA включила её в каталог KEV.' },
      { label: 'Последствия здесь', value: 'B обслуживает Parcel', detail: 'У B установленная сборка и нужные настройки совпали с бюллетенем. Уязвимый endpoint доступен и обрабатывает чувствительные запросы. Уточни поддерживаемое исправление и предложи B на ближайшее окно.' },
    ],
    experiment: { prompt: 'Что сделать с A, пока платформа занимается B?', choices: [
      { label: 'Пометить как исправленную', result: 'Образ остался в реестре. Завтрашний деплой может принести его в production. Закрытый тикет скроет эту зависимость.' },
      { label: 'Попросить владельца заменить образ до релиза', result: 'Передай digest и дату ближайшего деплоя. Если образ запустят раньше, пересмотри приоритет. Признаки компрометации собственного кластера сразу передай команде реагирования.' },
    ] },
    terms: 'CVSS описывает техническую тяжесть. EPSS оценивает вероятность эксплуатации где-либо в течение 30 дней. KEV фиксирует известные случаи эксплуатации. Для решения в своём кластере учитывай затронутую сборку, доступность сервиса, привилегии, цену отказа и действие защитных мер.',
    spoken: securityEn[2].spoken,
  },
  {
    id: 'remediation',
    title: 'Одна настройка Route',
    question: 'Страницу статуса Parcel ведёт команда платформы. По правилам содержимое должно передаваться по HTTPS. Почему оно открывается по HTTP?',
    steps: [
      { label: 'Действующий Route', value: 'Allow', detail: 'TLS на этом Route завершается на маршрутизаторе. В spec.tls.insecureEdgeTerminationPolicy стоит Allow. Поэтому на HTTP-запрос приходит содержимое страницы. Найди манифест в Git или управляющий custom resource.' },
      { label: 'Согласованное изменение', value: 'Redirect', detail: 'Проверь, что клиенты умеют следовать перенаправлению и доверяют сертификату HTTPS. Владелец согласует переход на Redirect. Сохрани прежние настройки и договорись, что делать при ошибках проверок доступности.' },
      { label: 'Проверка обоих путей', value: 'HTTP 3xx · HTTPS 200', detail: 'После sync проверь адрес назначения в HTTP-ответе. Затем по HTTPS проверь сертификат, статус и саму страницу. Наблюдай за клиентами и частотой ошибок в согласованное окно.' },
    ],
    experiment: { prompt: 'Зашифрует ли этот redirect соединение между маршрутизатором и pod?', choices: [
      { label: 'Да, ведь внешний адрес уже HTTPS', result: 'У edge Route TLS завершается на маршрутизаторе. Перенаправление меняет путь клиента до маршрутизатора. Дальше действуют настройки соединения до backend.' },
      { label: 'Отдельно проверить требования к backend', result: 'Если второй участок тоже нужно шифровать, обсуди с владельцем re-encrypt Route и проверку сертификата backend. Это отдельное изменение. Если исправление нужно в образе приложения, его берёт команда, которая собирает образ.' },
    ] },
    terms: 'Ошибка в настройке может обходиться без номера CVE. Для компонентов релиза OpenShift есть поддерживаемое обновление платформы. У дополнительных Operators свои пути обновления. Крупный переход между версиями, ремонт железа и пересборка приложения требуют участия соответствующих владельцев.',
    spoken: securityEn[3].spoken,
  },
  {
    id: 'verification',
    title: 'Осталась одна реплика',
    question: 'Исправленная сборка вышла. Как убедиться, что уязвимый образ действительно исчез из production?',
    steps: [
      { label: 'До обновления', value: '6 затронутых реплик', detail: 'В начальной записи перечислены два Deployment и все шесть их реплик в production. Сохрани этот список: успешное обновление первого Deployment легко скрывает старый pod во втором.' },
      { label: 'После выкладки', value: '5 новых · 1 старая', detail: 'Сверь идентификаторы образов в статусах работающих pod. Шестой ещё отвечает со старой сборки. Найди его контроллер и выясни, почему замена всё ещё не Ready.' },
      { label: 'Закрытие', value: 'Заменены 6 из 6', detail: 'Оба Deployment указывают на согласованный digest, все шесть реплик работают. Сверь пакет со свежими данными безопасности и запиши результат вместе с периодом уязвимости и проверками сервиса.' },
    ],
    experiment: { prompt: 'По другой подтверждённой находке поставщик пока не выпустил исправление. Что с ней делать?', choices: [
      { label: 'Скрыть алерт и закрыть как исправленную', result: 'Изменился экран. Риск остался. Следующему инженеру понадобятся список затронутых сборок, действующая защита и срок принятого решения.' },
      { label: 'Оформить временное исключение', result: 'Запиши остаточный риск, кто вправе его принять, проверенную меру защиты и дату пересмотра. Вернись раньше, если изменится бюллетень, откроется доступ к сервису или появится поддерживаемое исправление.' },
    ] },
    terms: 'Для работы с двадцатью командами объедини дубли по уязвимости, компоненту и сборке, сохранив все места запуска. Еженедельно сравнивай новые подтверждённые находки, проверенные исправления, просроченные риски и покрытие сканами. По каждой общей зависимости назначь человека, который доведёт её до решения.',
    spoken: securityEn[4].spoken,
  },
];
