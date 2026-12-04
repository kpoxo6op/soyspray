// Each drawing has its own height, so small comparisons take only the space they need.
const ink = 'var(--diagram-ink, #26251f)';
const muted = 'var(--diagram-muted, #646055)';
const rule = 'var(--diagram-rule, #c8c3b8)';
const accent = 'var(--diagram-accent, #a43e20)';
const paper = 'var(--diagram-paper, #f9f7f2)';

function escapeText(value) {
  return String(value).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;');
}
function text(x, y, value, color = ink, anchor = 'start', size = 14) {
  return `<text x="${x}" y="${y}" fill="${color}" text-anchor="${anchor}" font-size="${size}">${escapeText(value)}</text>`;
}
function stroke(d, color = rule, width = 1.5, dash = '') {
  return `<path d="${d}" fill="none" stroke="${color}" stroke-width="${width}" stroke-dasharray="${dash}" stroke-linecap="round" stroke-linejoin="round"/>`;
}
function block(x, y, w, h, fill) {
  return `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${fill}"/>`;
}
function dot(x, y, r, fill) {
  return `<circle cx="${x}" cy="${y}" r="${r}" fill="${fill}"/>`;
}
function placement(s, t, q) {
  const gaps = q === 0 ? [3,3,3,3] : q === 1 ? [2,4,2,2] : [2,2,2,2];
  const first = s === 0 && q === null;
  let art = text(12, 24, t('Запрос pod', 'Pod request'), muted);
  const unit = 37, start = 149;
  art += block(start, 11, 4 * unit - 3, 15, accent);
  for (let i = 1; i < 4; i++) art += block(start + i * unit - 3, 11, 2, 15, paper);
  art += text(347, 24, '4 CPU', accent, 'end');
  const desc = [t('Pod запрашивает четыре ядра.', 'The pod requests four cores.')];
  if (!first) {
    art += text(12, 57, t('Свободно на узле', 'Room on each node'), muted);
    for (let i = 0; i < 4; i++) {
      const y = 78 + i * 21;
      art += text(12, y + 8, 'worker ' + (i + 1), ink);
      const placed = q === 1 && i === 1;
      art += block(start, y - 1, gaps[i] * unit - 3, 10, placed ? accent : ink);
      art += text(347, y + 8, String(gaps[i]) + ' CPU', placed ? accent : muted, 'end', 13);
    }
    desc.push(t('Свободные ядра на четырёх узлах', 'Free cores on the four nodes') + ': ' + gaps.join(', '));
  }
  return { art, height: first ? 42 : 164, desc: desc.join(' ') };
}
function telemetry(s, t, q) {
  const archive = q === 1;
  const http = q === 0;
  const short = s === 2 && q === null;
  const caption = archive ? t('Задания в очереди', 'Queued jobs') : http ? 'HTTP' : s === 1 ? t('Память · MiB', 'Memory · MiB') : 'CPU';
  let art = text(12, 20, caption, muted);
  art += stroke('M12 94H346');
  let reading;
  if (archive) {
    art += stroke('M13 92H173Q197 92 215 87T250 72T285 28Q291 13 299 35T318 77T345 89', accent, 2.5);
    reading = t('Пик в конце месяца', 'Month-end peak');
  } else if (short) {
    art += stroke('M12 66H246', rule, 1.2, '2 5');
    art += text(129, 57, t('Нет измерений', 'No samples'), muted, 'middle');
    art += stroke('M256 90L282 89L302 90L324 87L346 89', accent, 2.5);
    reading = t('7 суток', '7 days');
  } else if (http) {
    art += stroke('M12 92H346', accent, 2.5);
    reading = '0';
  } else if (s === 1) {
    art += stroke('M12 55L53 51L91 54L130 48L169 55L209 50L250 53L291 49L346 53', ink, 2);
    reading = '140 MiB';
  } else {
    art += stroke('M12 89L50 88L97 90L143 86L180 89L222 87L266 89L304 86L346 89', ink, 2);
    reading = '25m';
  }
  art += text(346, 19, reading, accent, 'end');
  art += text(12, 116, archive || short || http ? t('Начало месяца', 'Month start') : t('Неделю назад', 'One week ago'), muted, 'start', 13);
  art += text(346, 116, archive || short || http ? t('Конец месяца', 'Month end') : t('Сегодня', 'Today'), muted, 'end', 13);
  return { art, height: 128, desc: caption + '. ' + reading };
}
function controller(s, t, q) {
  // The owner reference points from each dependent to its controller.
  const nodes = s === 0 ? ['Pod', 'ReplicaSet', 'Deployment'] : ['Git', 'Argo CD', 'Deployment', 'Pod'];
  const x = s === 0 ? [30,158,301] : [23,111,221,326];
  const traces = s === 0 ? [[55,111],[205,249]] : [[41,73],[148,168],[272,305]];
  let art = '';
  for (const [a,b] of traces) {
    art += stroke(`M${a} 42H${b}m-4 -3l4 3 -4 3`, muted);
  }
  nodes.forEach((node,i) => {
    art += text(x[i], 46, node, i === (q === 1 ? 0 : s === 0 ? 2 : 1) ? accent : ink, 'middle');
  });
  let note = s === 0 ? 'ownerReferences' : s === 1 ? 'repo · path · commit' : t('Git + журнал аудита', 'Git + audit log');
  if (q !== null) note = q === 1 ? t('Изменение сохранено в Git', 'Change recorded in Git') : 'self-heal';
  art += text(12, 18, note, muted, 'start', 13);
  return { art, height: 64, desc: note + '. ' + nodes.join(' → ') };
}
function autoscaling(s, t, q) {
  // Common scale across rows. Dividers show replicas; width shows CPU.
  const rows = [
    [t('До', 'Before'), 2, 1, 0.5],
    [t('После правки', 'After edit'), 2, 0.5, 0.5],
    [q === null ? t('После HPA', 'After HPA') : t('Лимит HPA', 'HPA limit'), q === null ? 4 : 3, 0.5, q === null ? 0.25 : 1/3]
  ];
  let art = block(12, 9, 12, 10, accent) + text(30, 19, t('Занято', 'Used'), ink, 'start', 13);
  art += block(120, 9, 12, 10, rule) + text(138, 19, t('Запас в request', 'Unused request'), ink, 'start', 13);
  const desc = [];
  for (let i = 0; i <= s; i++) {
    const [name, count, request, used] = rows[i];
    const y = 52 + 44 * i;
    art += text(12, y, name, i === s ? ink : muted, 'start', 13);
    art += text(12, y + 15, count + t(' репл.', ' pods'), muted, 'start', 12);
    const unit = 90;
    for (let p = 0; p < count; p++) {
      const x = 111 + p * unit * request;
      art += block(x, y - 4, unit * request - 2, 12, rule);
      art += block(x, y - 4, Math.min(unit * request - 2, unit * used), 12, accent);
    }
    art += text(347, y + 6, (request * count) + ' CPU', ink, 'end');
    desc.push(name + ': ' + count + t(' реплик, суммарный запрос ', ' replicas, total request ') + count * request + t(' CPU, используется 1 CPU.', ' CPU, using 1 CPU.'));
  }
  return { art, height: 79 + s * 44, desc: desc.join(' ') };
}
function storage(s, t, q) {
  const target = t('Диск', 'Disk');
  let art = text(13, 47, 'PVC') + text(142, 47, 'PV') + text(282, 47, target, accent);
  art += stroke('M50 42H124m-4 -3l4 3 -4 3 M171 42H264m-4 -3l4 3 -4 3', muted);
  art += text(282, 68, '80 GiB', muted, 'start', 13);
  if (s > 0) art += text(142, 25, 'Delete', accent, 'start', 13);
  if (s === 2) {
    const term = q === 1 ? t('Повторная печать', 'Reprint') : q === 0 ? t('Данные нужны отдельно', 'Data needs a backup') : t('Проверенная копия', 'Verified backup');
    art += stroke('M298 77v12h-97', muted);
    art += text(192, 94, term, ink, 'end');
  }
  return { art, height: s === 2 ? 110 : 83, desc: t('PVC связан с PV и диском на 80 GiB.', 'The PVC points to a PV backed by an 80 GiB disk.') };
}
function findings(s, t, q) {
  if (q === 0) {
    let art = block(12, 32, 267, 18, accent) + block(282, 32, 65, 18, rule);
    art += text(12, 72, t('80 свежих', '80 current'), ink) + text(347, 72, t('20 неизвестно', '20 unknown'), muted, 'end');
    return { art, height: 87, desc: t('У 80 из 100 образов свежий результат.', '80 of 100 images have a current result.') };
  }
  let art = '';
  for (let i = 0; i < 40; i++) art += dot(17 + i % 10 * 9, 27 + Math.floor(i / 10) * 9, 2.6, ink);
  art += stroke('M112 25q18 0 18 12t18 2 m-18 -1q0 16 -18 16', muted);
  art += text(162, 46, '1 digest', accent, 'start', 19);
  art += text(12, 79, '40 pods', muted, 'start', 13);
  const term = s === 1 ? 'advisory · VEX' : s === 2 ? t('Где запущен?', 'Where is it running?') : '';
  if (term) art += text(162, 73, term, muted, 'start', 13);
  return { art, height: 93, desc: t('Сорок pod используют один образ.', 'Forty pods run the same image.') + ' ' + term };
}
function config(s, t, q) {
  const closed = q === 1;
  let art = text(12, 33, t('Снаружи', 'External')) + text(150, 33, 'Route', closed ? muted : accent) + text(291, 61, 'Service');
  art += stroke('M83 29H138', closed ? rule : accent, 1.6, closed ? '3 5' : '');
  art += stroke('M200 29h50v28h28', closed ? rule : accent, 1.6, closed ? '3 5' : '');
  if (closed) art += stroke('M109 23l10 12m0 -12l-10 12', accent, 2);
  if (s > 0) {
    art += text(12, 84, t('Сборщик', 'Collector'));
    art += stroke('M87 80H250V62H278m-4 -3l4 3 -4 3', ink);
  }
  return { art, height: s ? 105 : 78, desc: closed ? t('Внешний путь закрыт; сборщик обращается к Service.', 'External access is closed. The collector can still reach the Service.') : t('Внешний Route ведёт к Service.', 'The external Route leads to the Service.') };
}
function patch(s, t, q) {
  if (q !== null) {
    const part = q === 0 ? 'PodDisruptionBudget' : t('Нет места в зоне', 'No room in zone');
    const art = text(12, 36, 'Ready') + text(347, 36, 'Pending', accent, 'end') + stroke('M73 31H264', rule, 1.5, '3 4') + text(348, 66, part, muted, 'end', 13);
    return { art, height: 82, desc: 'Ready → Pending. ' + part };
  }
  const steps = [['RHCOS', 'CVO / MCO'], [t('Образ приложения', 'Application image'), t('Новая сборка', 'New build')], ['Operator', t('Свой канал', 'Own channel')]];
  let art = '';
  for (let i = 0; i <= s; i++) {
    const y = 27 + i * 33;
    art += text(12, y, steps[i][0], i === s ? accent : ink) + text(347, y, steps[i][1], muted, 'end');
    if (i < s) art += stroke(`M12 ${y + 10}H347`, rule, 0.7);
  }
  return { art, height: 43 + s * 33, desc: steps.slice(0, s + 1).map(pair => pair.join(' → ')).join('. ') };
}
function decision(s, t, q) {
  const stages = [t('До окна', 'Before'), t('Одна группа', 'Pilot group'), t('После пика', 'After peak')];
  let art = '';
  for (let i = 0; i < 3; i++) {
    const x = 32 + 143 * i;
    art += dot(x, 29, 4.5, i <= s ? accent : rule);
    if (i < 2) art += stroke(`M${x+8} 29h127`, i < s ? ink : rule);
    art += text(x, 59, stages[i], i <= s ? ink : muted, i === 0 ? 'start' : i === 2 ? 'end' : 'middle', 14);
  }
  const evidence = [t('Очередь и задержка', 'Queue and latency'), t('Проверка под нагрузкой', 'Check under load'), t('Сравнить с исходным', 'Compare with baseline')];
  const current = q === 1 ? t('Следующий пересмотр', 'Next review') : evidence[s];
  art += text(12, 88, current, muted, 'start', 13);
  return { art, height: 103, desc: stages.slice(0, s+1).join(' → ') + '. ' + current };
}

function inventory(s,t) {
  const kinds = [
    [80, accent, t('Свежие', 'Fresh')],
    [12, muted, t('Устарели', 'Stale')],
    [8, rule, t('Нет скана', 'No scan')]
  ];
  let art = text(12, 22, t('100 работающих образов', '100 running images'), ink);
  let x = 12;
  kinds.forEach(([n,color],i) => {
    art += block(x, 44, n * 3.34 - 1, 14, s === 0 ? rule : i > 0 && s === 1 ? rule : color);
    x += n * 3.34;
  });
  if(s > 0) art += text(12,83,'80 · ' + kinds[0][2],accent);
  if(s === 1) art += text(346,83,'20 · ' + t('проверить','to check'),muted,'end');
  if(s === 2) {
    art += text(141,83,'12 · ' + kinds[1][2],muted);
    art += text(346,83,'8 · ' + kinds[2][2],muted,'end');
  }
  const desc = s === 2 ? t('Из ста образов у 80 свежие сканы, у 12 устаревшие, у 8 скана нет.', 'Of 100 images, 80 have current scans, 12 are stale and 8 are missing.') : t('Считаем охват для 100 работающих образов.', 'Measure scan coverage for 100 running images.');
  return { art, height: s === 0 ? 71 : 100, desc };
}
function applicability(s,t) {
  let art = text(12,24,t('Версия пакета','Package version'),muted)+text(12,65,'2.4', ink,'start',25);
  art += stroke('M60 57H91M91 57V42H115M91 57V84H115',muted);
  art += text(125,47,'2.4-7')+text(125,89,'2.4-8');
  if(s > 0) {
    art += text(345,47,t('Уязвима','Affected'),accent,'end');
    art += text(345,89,t('Исправлена','Fixed'),ink,'end');
  }
  if(s === 2) art += text(345,118,t('Сверено с бюллетенем','Matched to vendor advisory'),muted,'end',13);
  return { art, height: s === 2 ? 133 : 101, desc: t('У двух сборок одинаковая основная версия 2.4. Исправление входит в 2.4-8.', 'Both builds report upstream version 2.4. Build 2.4-8 contains the fix.') };
}
function priority(s,t) {
  const names = ['A','B'];
  const cvss = ['9.8','8.1'];
  const context = [t('Реестр','Registry'),t('Production','Production')];
  const signals = ['EPSS 60%','KEV'];
  let art = text(60,22,'CVSS',muted,'start',13)+text(139,22,t('Где образ','Image location'),muted,'start',13);
  if(s > 0) art += text(346,22,t('Сигнал','Signal'),muted,'end',13);
  names.forEach((name,i)=>{
    const y=50+i*34;
    art += text(12,y,name,i===1&&s===2?accent:ink,'start',16)+text(60,y,cvss[i])+text(139,y,context[i]);
    if(s > 0) art += text(346,y,signals[i],i===1?accent:ink,'end');
  });
  if(s===2) art += stroke('M12 93H346',accent,1.25);
  return { art, height: 106, desc: t('A: CVSS 9,8, образ в реестре. B: CVSS 8,1, работает в продакшене, CVE в KEV.', 'A: CVSS 9.8, registry image. B: CVSS 8.1, running in production, listed in KEV.') };
}
function remediation(s,t) {
  const policy = s === 0 ? 'Allow' : 'Redirect';
  let art = text(12,24,t('Политика Route','Route policy'), muted)+text(346,24,policy,accent,'end');
  art += text(12,65,'HTTP')+stroke('M65 60H160m-5 -3l5 3 -5 3',muted);
  art += text(175,65,s===0?t('Сервис','Service'):t('Редирект на HTTPS','Redirect to HTTPS'),s===0?ink:accent);
  if(s===2) {
    art += text(12,97,'HTTPS')+stroke('M65 92H160m-5 -3l5 3 -5 3',muted)+text(175,97,'200 OK');
  }
  return { art, height: s===2?112:80, desc: s===0?t('Политика Allow принимает HTTP.','Allow accepts HTTP.'):t('HTTP перенаправляется на HTTPS.','HTTP redirects to HTTPS.') };
}
function verification(s,t) {
  const fixed = [0,5,6][s];
  let art = text(12,21,t('Реплики Parcel','Parcel replicas'),muted);
  for(let i=0;i<6;i++) {
    const x=15+i*56;
    art += dot(x+15,52,9,i<fixed?ink:accent);
    art += text(x+15,85,String(i+1),muted,'middle',13);
  }
  art += dot(17,112,4,accent)+text(28,117,t('Старая сборка','Old build'),ink,'start',13);
  art += dot(183,112,4,ink)+text(194,117,t('Исправленная','Fixed build'),ink,'start',13);
  return { art, height: 131, desc: t('Реплик на исправленной сборке','Replicas running the fixed build') + ': ' + fixed + '/6.' };
}

function retirement(s, t, q) {
  if (s === 2) {
    const art = text(12,27,t('Старая версия', 'Old version'),muted) +
      text(12,62,t('0 реплик', '0 replicas'),ink,'start',22) +
      stroke('M143 55H202m-5 -3l5 3 -5 3',muted) +
      text(218,48,t('Можно вернуть', 'Can restore'),accent) +
      text(218,68,t('во время проверки', 'during the hold'),muted,'start',13);
    return {art, height:86, desc:t('В период проверки старую версию можно вернуть.', 'During the hold the old version can be restored.')};
  }
  if(s===1){
    const art = text(12,33,t('Архив задания','Saved job')) + stroke('M130 28H178m-4 -3l4 3 -4 3',muted) + text(195,33,t('Новый worker','New worker'),accent) +
      text(195,58,t('Проверка печати','Verify print'),muted,'start',13);
    return {art, height:77, desc:t('На новой версии повторяем старое задание и проверяем печать.', 'Replay a saved job on the new worker and verify its output.')};
  }
  const art = stroke('M15 74H345',rule) + text(15,97,t('30 дней назад','30 days ago'),muted,'start',13) + text(345,97,t('Сегодня','Today'),muted,'end',13) +
    text(15,28,t('Внешний трафик: 0', 'External requests: 0'),ink) + dot(323,74,5,accent) + text(345,54,t('Перепечать · 2 дня назад','Reprint · 2 days ago'),accent,'end');
  return {art, height:111, desc:t('За 30 дней у Route нет трафика, но два дня назад в очереди появилась перепечать.', 'No Route traffic in 30 days, but a reprint was queued two days ago.')};
}
function governance(s,t) {
  if (s>0) {
    let art = text(12,25,t('При остановке узла', 'One worker offline'),muted);
    for(let i=0;i<8;i++) art += block(12+i*31,45,28,20,i<6?ink:rule);
    art += text(346,61,'8 CPU',ink,'end')+text(12,88,t('6 запрошено', '6 requested'),ink)+text(260,88,t('2 свободно','2 free'),muted,'end');
    art += block(12,108,90,10,accent)+text(116,120,t('Новому заданию нужно 3 CPU','New job needs 3 CPU'),accent);
    return {art,height:139,desc:t('Осталось два свободных ядра; следующему заданию нужны три.', 'Two cores remain available. The next job requests three.')};
  }
  let art = text(12,25,t('Временные среды', 'Temporary environments'),muted);
  for(let i=0;i<12;i++) art += dot(22+i*28,55,6,i<8?ink:accent);
  art += text(12,88,t('8 проверены','8 accounted for'),ink)+text(346,88,t('4 уточнить','4 to check'),accent,'end');
  return {art,height:103,desc:t('У восьми есть команда и дата пересмотра. Четыре требуют проверки.', 'Eight have a team and review date. Four need follow-up.')};
}

function platformCve(s, t, q) {
  if (s === 0) {
    const art = text(12, 24, t('Установлено', 'Installed'), muted) +
      text(235, 24, t('С исправлением', 'Fixed release'), muted) +
      text(12, 62, '4.y.7', ink, 'start', 23) + stroke('M90 54H211m-4 -3l4 3 -4 3', muted) +
      text(235, 62, '4.y.9', accent, 'start', 23);
    return {art, height:78, desc:t('Текущий релиз 4.y.7. В примере исправление входит в 4.y.9.', 'Current release 4.y.7. The example fix ships in 4.y.9.')};
  }
  if (s === 1) {
    const art = text(12, 32, 'Staging') + stroke('M88 27H153m-4 -3l4 3 -4 3', muted) +
      text(172, 32, t('Первый prod-кластер', 'First production cluster'), accent);
    return {art, height:50, desc:t('Сначала staging, затем один production кластер.', 'Start in staging, then update one production cluster.')};
  }
  const rows = [
    ['Control plane', '4.y.9'],
    [t('Пулы worker', 'Worker pools'), q === null ? t('Проверить', 'Check') : 'Degraded'],
    [t('Сервис', 'Service'), t('Проверить', 'Check')]
  ];
  let art='';
  rows.forEach(([name,status],i)=>{
    const y=25+i*31;
    art+=text(12,y,name)+text(347,y,status,i===1&&q!==null?accent:muted,'end');
  });
  return {art,height:103,desc:rows.map(row=>row.join(': ')).join('. ')};
}

const drawings = { 'platform-cve': platformCve, retirement, governance, placement, telemetry, controller, autoscaling, storage, findings, config, patch, decision, inventory, applicability, priority, remediation, verification };
export function renderVisual(host, lessonId, stepIndex, language = 'ru', choiceIndex = null) {
  const draw = drawings[lessonId];
  if (!draw) { host.replaceChildren(); return; }
  const t = (ru, en) => language === 'en' ? en : ru;
  const step = Math.max(0, Math.min(2, stepIndex));
  const choice = [0,1].includes(choiceIndex) ? choiceIndex : null;
  const { art, height, desc } = draw(step, t, choice);
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 360 ' + height);
  svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', desc);
  svg.style.cssText = 'display:block;width:100%;height:auto;max-width:33rem;margin-inline:auto;background:var(--diagram-paper,#f9f7f2);font-family:system-ui,sans-serif;font-variant-numeric:tabular-nums';
  svg.innerHTML = art;
  host.replaceChildren(svg);
}
