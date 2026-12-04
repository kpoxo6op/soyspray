// The drawings use a narrow coordinate system so labels remain readable on a phone.
const c = { ink: '#f5f1e5', soft: '#b0c0ca', line: '#637583', blue: '#95d7fa', green: '#9fe4bd', gold: '#ffd58a', red: '#ffab99', bed: '#192b39' };
const esc = s => String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const label = (x,y,text,fill=c.ink,size=15,anchor='start',weight=500) =>
  `<text x="${x}" y="${y}" fill="${fill}" font-size="${size}" text-anchor="${anchor}" font-weight="${weight}">${esc(text)}</text>`;
const box = (x,y,w,h,fill,stroke='none',r=5) =>
  `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" fill="${fill}" stroke="${stroke}"/>`;
const line = (x1,y1,x2,y2,color=c.line,dash='') =>
  `<line x1="${x1}" x2="${x2}" y1="${y1}" y2="${y2}" stroke="${color}" stroke-width="2" stroke-dasharray="${dash}"/>`;
const path = (d, color, width=2) => `<path d="${d}" fill="none" stroke="${color}" stroke-width="${width}" stroke-linecap="round" stroke-linejoin="round"/>`;
const dot = (x,y,r,color) => `<circle cx="${x}" cy="${y}" r="${r}" fill="${color}"/>`;
const foot = text => line(20,170,340,170)+label(20,192,text,c.ink,14);

function placement(s,t,q) {
  const free = q===0 ? [3,3,3,3] : q===1 ? [2,4,2,2] : [2,2,2,2];
  let out=label(20,27,'Parcel · pod',c.blue);
  for(let k=0;k<4;k++) out+=box(175+k*29,10,25,22,c.blue);
  out+=label(333,27,'4 CPU',c.blue,14,'end');
  for(let i=0;i<4;i++){
    const x=20+i*82;
    out+=box(x,66,72,81,c.bed,i===1&&q===1?c.green:c.line);
    out+=label(x+36,90,'W'+(i+1),c.soft,15,'middle');
    for(let k=0;k<4;k++) out+=box(x+7+k*15,105,11,24,s===0&&q==null?c.line:k<free[i]?c.green:c.line,'none',2);
  }
  const total=free.reduce((a,b)=>a+b,0);
  if(q===1){
    // Keep the request at the top as a key. The four blue cores travel together.
    for(let k=0;k<4;k++){
      out+=`<g data-land="${k}">${box(109+k*15,105,11,24,c.blue,'none',2)}</g>`;
    }
  }
  return out+foot(q===1?t('Pod помещается на W2','Pod fits on W2'):q===0?t('12 CPU свободно · максимум на ноде 3','12 CPU free · largest space is 3'):s===0?t('Один pod целиком на одном worker','One pod must fit on one worker'):s===1?t('Свободно по requests','Free by requests')+' · '+total+' CPU':t('2 CPU на ноде < 4 CPU в запросе','2 CPU per worker < 4 CPU requested'));
}

function telemetry(s,t,q) {
  const archive=q===1, http=q===0;
  const title=archive?t('Очередь · архив за месяц','Queue · monthly archive'):http?'HTTP':s===1?t('Рабочий набор памяти','Memory working set'):s===2?t('История CPU','CPU history'):'CPU';
  let out=label(20,27,title,c.blue);
  out+=line(24,131,334,131)+line(24,49,24,131);
  if(s===2&&!archive&&!http){
    out+=box(24,48,229,82,c.bed);
    out+=label(136,92,t('нет данных','no samples'),c.soft,16,'middle');
    out+=path('M253 127 L271 124 282 126 301 125 319 126 334 124',c.blue,3);
  } else if(archive) out+=path('M24 127 L228 127 260 123 278 113 290 75 303 51 313 88 324 118 334 126',c.gold,3);
  else if(http) out+=line(24,128,334,128,c.gold);
  else if(s===1) out+=path('M24 91 L60 88 95 93 132 87 173 91 208 86 241 92 270 87 302 90 334 88',c.blue,3);
  else out+=path('M24 126 L67 124 108 126 147 123 182 125 223 123 263 125 300 123 334 125',c.blue,3);
  out+=label(24,153,t('Начало окна','Window start'),c.soft,13)+label(334,153,t('Конец окна','Window end'),c.soft,13,'end');
  return out+foot(archive?t('Конец месяца · задания пришли','Month end · jobs arrived'):http?t('HTTP = 0 · проверяем очередь отдельно','HTTP = 0 · check the queue separately'):s===0?'25m / 1 CPU':s===1?'140 MiB':t('7 суток из полного рабочего цикла','7 days of a full business cycle'));
}

function control(s,t,q) {
  const chain=['Pod','ReplicaSet','Deployment','Argo CD','Git'];
  const shown=s===0?3:5;
  let out='';
  for(let i=0;i<shown;i++){
    const x=27+i*59,y=128-i*20;
    if(i)out+=path(`M${x-45} ${y+20} L${x} ${y}`,c.line);
    out+=dot(x+5,y,6,i>=3?c.gold:c.blue);
    out+=label(x+4,y-13,chain[i],i>=3?c.gold:c.blue,13,i===0?'start':'middle');
  }
  return out+foot(q===0?t('Self-heal → значение снова из Git','Self-heal restores the value from Git'):q===1?t('Git → sync → Deployment → pod','Git → sync → Deployment → pod'):s===0?'metadata.ownerReferences':s===1?t('Источник · путь + commit','Source · path + commit'):t('Git + журнал аудита → владелец','Git + audit log → service owner'));
}

function autoscaling(s,t,q) {
  const n=s===2||q!=null?4:2, req=s===0&&q==null?1:0.5, used=n===4?0.25:0.5;
  let out=label(20,27,t('Одна рамка = одна реплика','One outline = one replica'),c.soft);
  for(let i=0;i<n;i++){
    const x=20+i*82;
    out+=box(x,52,70,84,c.bed,c.line);
    const h=64*req;
    out+=box(x+10,126-h,50,h,c.bed,c.blue,2)+box(x+11,126-64*used,48,64*used,c.blue,'none',1);
    out+=label(x+35,155,t('pod ','pod ')+(i+1),c.soft,13,'middle');
  }
  return out+foot(s===0&&q==null?'2 × 1 CPU = 2 CPU':s===1&&q==null?'2 × 0.5 CPU = 1 CPU':t('4 × 0.5 CPU = 2 CPU · после HPA','4 × 0.5 CPU = 2 CPU · after HPA'));
}

function storage(s,t,q) {
  let out=label(20,28,t('Манифест','Manifest'),c.soft)+label(257,28,t('Данные','Data'),c.soft);
  out+=box(20,61,77,51,c.bed,c.line)+label(58,93,'PVC',c.blue,18,'middle')+line(97,85,142,85,c.line)+box(142,61,55,51,c.bed,c.line)+label(170,93,'PV',c.blue,18,'middle')+line(197,85,244,85,c.line);
  out+=path('M246 65 C246 54 330 54 330 65 L330 107 C330 120 246 120 246 107 Z',s===1?c.gold:c.blue)+path('M246 65 C246 78 330 78 330 65',c.line);
  out+=label(288,98,'80 GiB',c.ink,15,'middle');
  if(s===2||q===1)out+=label(328,145,t('копия → этикетка','backup → label'),c.green,14,'end');
  return out+foot(q===0?t('Git вернёт PVC. Для данных нужна копия.','Git restores the claim. Data needs a backup.'):q===1?t('Повторная печать использует диск','Reprints still use this disk'):s===0?t('Сейчас нет подключённого pod','No pod is mounted right now'):s===1?t('Reclaim policy: Delete','Reclaim policy: Delete'):t('Проверка восстановления чтением','Verify a restore by reading the data'));
}

function findings(s,t,q){
  let out='';
  if(q===0){
    out+=label(20,28,t('Охват свежим сканированием','Fresh scan coverage'),c.blue);
    for(let i=0;i<100;i++)out+=box(20+(i%20)*16,54+Math.floor(i/20)*18,12,13,i<80?c.green:c.line,'none',2);
    return out+foot(t('80 из 100 · ещё 20 неизвестны','80 of 100 · 20 still unknown'));
  }
  out+=label(20,28,'40 pods',c.soft);
  for(let i=0;i<40;i++)out+=dot(27+(i%10)*13,60+Math.floor(i/10)*15,4,c.blue);
  out+=path('M159 57 Q184 62 189 83 Q184 103 159 108 M189 83 L218 83',c.line);
  out+=box(219,59,115,47,c.bed,c.gold)+label(276,89,'1 digest',c.gold,18,'middle');
  if(s>0)out+=label(332,145,s===1?'advisory + VEX':t('сервис · доступ · права','service · access · privileges'),c.soft,14,'end');
  return out+foot(q===1?t('Закрытый тикет не меняет digest','Closing a ticket leaves the digest running'):s===0?t('Общая сборка у сорока pod','One build runs in forty pods'):s===1?t('Проверяем точную сборку пакета','Check the exact package build'):t('Риск зависит от места запуска','Risk depends on where the build runs'));
}

function config(s,t,q) {
  const closed=q===1;
  let out=label(20,34,t('Снаружи','External'),c.soft)+label(20,135,t('Сборщик','Collector'),c.soft);
  out+=line(20,56,121,56,closed?c.red:c.gold,closed?'4 5':'')+box(121,39,77,34,c.bed,c.line)+label(159,61,'Route',c.gold,15,'middle');
  out+=path('M198 56 H224 V84 H245',closed?c.red:c.gold);
  out+=box(245,62,89,45,c.bed,c.line)+label(289,90,'Service',c.blue,15,'middle');
  if(s>0||q!=null)out+=path('M20 146 H221 V90 H244',c.green);
  if(closed)out+=path('M74 50 L86 62 M86 50 L74 62',c.red,3);
  return out+foot(closed?t('Снаружи закрыто · внутри новые точки','Closed outside · fresh samples inside'):q===0?t('Merge есть · проверяем живые пути','Merged · live paths still need a check'):s===0?t('Прослеживаем внешний путь','Trace the external path'):s===1?t('Сборщик ходит прямо на Service','Collector uses the Service directly'):t('Предложение: убрать внешний Route','Proposed change: remove external Route'));
}

function patch(s,t,q) {
  if(q!=null) return label(20,33,t('Одна готовая реплика','One ready replica'),c.gold)+box(20,61,122,59,c.bed,c.gold)+label(81,98,'Ready',c.gold,18,'middle')+line(142,90,217,90,c.line,'5 6')+box(217,61,115,59,c.bed,c.line)+label(275,98,'Pending',c.soft,18,'middle')+foot(q===0?t('Бюджет защищает последнюю реплику','Budget protects the last ready replica'):t('Проверить место в нужной зоне','Check room in the required zone'));
  const parts=[['RHCOS', 'CVO → MCO'],[t('Образ Parcel','Parcel image'),t('новый digest','new digest')],['Operator',t('свой канал','own channel')]];
  let out='';
  parts.forEach(([name,source],i)=>{
    const y=24+46*i;
    out+=box(20,y,320,36,c.bed,i===s?c.gold:c.line)+label(33,y+24,name,i===s?c.gold:c.soft)+label(325,y+24,source,i===s?c.ink:c.soft,14,'end');
  });
  return out+foot([t('ОС ноды обновляется с релизом','The node OS follows the platform release'),t('Библиотека внутри образа Parcel','The library ships inside the Parcel image'),t('Совместимость дополнений отдельно','Check add-on compatibility separately')][s]);
}

function decision(s,t,q){
  const rows=[t('До изменения','Before change'),t('Пилот','Pilot'),t('Следующий пик','Next peak')];
  let out='';
  rows.forEach((row,i)=>{
    const y=43+i*45, active=i<=s||q!=null;
    if(i<2)out+=line(35,y+4,35,y+42,c.line);
    out+=dot(35,y,active?8:5,active?c.green:c.line)+label(60,y+5,row,active?c.ink:c.soft,15);
    if(active)out+=label(332,y+5,[t('исходные метрики','baseline'),t('одна группа','one group'),t('сверить результат','compare results')][i],c.blue,14,'end');
  });
  return out+foot(q===0?t('Список удалений не покажет эффект','A deletion count misses the outcome'):q===1?t('Передать запросы и дату проверки','Hand over queries and a review date'):s===0?t('Зафиксировать очередь и задержку','Record queue depth and label latency'):s===1?t('Остановиться, если задержка выросла','Stop if latency crosses the agreed limit'):t('Сопоставить одинаковую нагрузку','Compare under equivalent load'));
}

const diagrams={placement,telemetry,controller:control,autoscaling,storage,findings,config,patch,decision};

export function renderVisual(host, lessonId, stepIndex, lang='ru', choiceIndex=null) {
  const t=(ru,en)=>lang==='en'?en:ru;
  const s=Math.max(0,Math.min(2,stepIndex));
  const choice=[0,1].includes(choiceIndex)?choiceIndex:null;
  const draw=diagrams[lessonId];
  if(!draw){host.replaceChildren();return;}
  const content=draw(s,t,choice);
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
  svg.setAttribute('viewBox','0 0 360 207');
  svg.setAttribute('role','img');
  svg.style.cssText='display:block;width:100%;max-width:38rem;height:auto;margin:auto;background:#142431;border-radius:10px;font-family:system-ui,sans-serif';
  svg.innerHTML=content;
  svg.setAttribute('aria-label',Array.from(svg.querySelectorAll('text'),el=>el.textContent).join('. '));
  host.replaceChildren(svg);
  if (!window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    for (const core of svg.querySelectorAll('[data-land]')) {
      const i = Number(core.getAttribute('data-land'));
      core.animate([
        {transform: `translate(${66+i*14}px,-95px)`, opacity: 0},
        {transform: `translate(${66+i*14}px,-95px)`, opacity: 1, offset: 0.2},
        {transform: 'translate(0,0)', opacity: 1}
      ], {duration: 1000, easing: 'ease-in-out'});
    }
  }
}
