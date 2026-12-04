import './style.css';
import {course, sections} from './course.js';
import {glossary} from './glossary.js';
import {renderVisual} from './visual.js';
import {openPrivateNotes} from './private.js';
import {languageAt, remember} from '../src/language.js';
import {loadTicks, saveTicks} from '../src/catalog.js';

const page = document.querySelector('#page');
const notes = document.querySelector('#notes');
const tickKey = 'explain.openshift.done';
const bookmark = 'explain.openshift.place';
const routes = ['capacity', 'vulnerabilities', 'changes'];
let lang = languageAt(new URL(location.href), 'ru');
const say = (en, ru) => lang === 'en' ? en : ru;

function el(tag, content, className) {
  const node = document.createElement(tag);
  if (content) node.textContent = content;
  if (className) node.className = className;
  return node;
}
function link(label, hash, className) {
  const a = el('a', label, className);
  a.href = '#' + hash;
  return a;
}
function sourceList(lesson) {
  const urls = {
    metrics: ['Monitoring', 'https://docs.redhat.com/en/documentation/monitoring_stack_for_red_hat_openshift/4.20/html-single/accessing_metrics/index'],
    capacity: ['Kubernetes · Resource management', 'https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/'],
    storage: ['Kubernetes · Persistent volumes', 'https://kubernetes.io/docs/concepts/storage/persistent-volumes/'],
    rhacs: ['Red Hat · Vulnerability management', 'https://docs.redhat.com/en/documentation/red_hat_advanced_cluster_security_for_kubernetes/4.11/html/operating/managing-vulnerabilities'],
    update: ['Red Hat · Cluster updates', 'https://docs.redhat.com/en/documentation/openshift_container_platform/4.20/html/updating_clusters/performing-a-cluster-update'],
    vex: ['Red Hat · CVEs and VEX', 'https://www.redhat.com/en/resources/cve-management-advanced-cluster-security-detail'],
    kev: ['CISA · Known Exploited Vulnerabilities', 'https://www.cisa.gov/known-exploited-vulnerabilities-catalog'],
    epss: ['FIRST · EPSS', 'https://www.first.org/epss/'],
    route: ['Red Hat · Routes', 'https://docs.redhat.com/en/documentation/openshift_container_platform/4.20/html/ingress_and_load_balancing/routes'],
    hpa: ['Kubernetes · Horizontal Pod Autoscaling', 'https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/'],
    argo: ['Argo CD · Automated sync', 'https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/']
  };
  const refs = {telemetry:['metrics'],storage:['storage'],autoscaling:['hpa'],controller:['argo'],priority:['kev','epss'],applicability:['vex'],config:['route'],remediation:['route'],patch:['update'],'platform-cve':['update','vex']};
  const list = el('ul');
  for (const id of refs[lesson.id] || (lesson.section === sections[1] ? ['rhacs'] : ['capacity','metrics'])) {
    const [name,url] = urls[id];
    const a = el('a',name); a.href = url;
    const li = el('li'); li.append(a); list.append(li);
  }
  return list;
}
function readNotes(lesson) {
  document.querySelector('#noteTitle').textContent = say('Reading notes','Заметки');
  document.querySelector('#close').textContent = say('Close','Закрыть');
  const spoken = el('p',lesson.spoken); spoken.lang = 'en';
  document.querySelector('#noteBody').replaceChildren(
    el('p',lesson.terms || glossary[lesson.id][lang]),
    el('h3',say('In conversation','Как сказать по-английски')),spoken,
    el('h3',say('Further reading','Документация')),sourceList(lesson)
  );
  notes.showModal();
}
function contents(sectionIndex, bank) {
  if (sectionIndex < 0) {
    page.append(el('h1',say('Operating OpenShift','Эксплуатация OpenShift')),
      el('p',say('A parcel service runs on OpenShift. Follow the work of keeping it healthy, freeing up capacity and reducing exposure.','На OpenShift работает служба доставки. Посмотрим, как найти лишние расходы, разобраться с уязвимостями и проверить результат.'),'lead'));
    const nav = el('nav','','routes');
    sections.forEach((s,i) => nav.append(link(s[lang],routes[i])));
    page.append(nav);
    let last;
    try { last = localStorage.getItem(bookmark); } catch {}
    const previous = bank.find(item => item.id === last?.split('/')[0]);
    if (previous) {
      const resume = el('p','','secondary');
      resume.append(link(say('Continue reading · ','Продолжить · ')+previous.title,last));
      page.append(resume);
    }
    return;
  }
  const section = sections[sectionIndex];
  page.append(link(say('← Contents','← Содержание'),'','section-link'),el('h1',section[lang]));
  const group = el('nav','','group');
  const list = el('ul');
  bank.filter(item => item.section === section).forEach(item => {
    const row = el('li'); row.append(link(item.title,item.id)); list.append(row);
  });
  group.append(list); page.append(group);
}
function render(moveFocus = false) {
  const bank = course(lang);
  const [id, view = '1', pick] = location.hash.slice(1).split('/');
  const index = bank.findIndex(item => item.id === id);
  document.documentElement.lang = lang;
  document.querySelector('#brand').href = '/' + lang + '/';
  document.querySelector('#lang').textContent = say('RU','EN');
  document.querySelector('#lang').ariaLabel = say('Read in Russian','Читать на английском');
  page.replaceChildren();
  const scene = bank[index];
  if (!scene) {
    contents(routes.indexOf(id),bank);
  } else {
    const practice = view === 'practice';
    const choice = practice && (pick === '0' || pick === '1') ? Number(pick) : -1;
    const frame = practice ? 2 : (['1','2','3'].includes(view) ? Number(view)-1 : 0);
    const section = sections.indexOf(scene.section);
    try { localStorage.setItem(bookmark,location.hash.slice(1)); } catch {}
    const locationLine = el('div','','location-line');
    locationLine.append(link('← ' + scene.section[lang],routes[section],'section-link'));
    if (!practice) locationLine.append(el('span',say('Step ','Шаг ') + (frame+1) + ' / 3'));
    page.append(locationLine);
    const title = practice ? (choice < 0 ? scene.experiment.prompt : scene.experiment.choices[choice].label) : scene.title;
    page.append(el('h1',title));
    if (!practice && frame === 0) page.append(el('p',scene.question,'lead'));
    if (practice && choice < 0) {
      const choices = el('ul','','choices');
      scene.experiment.choices.forEach((entry,i) => {
        const row = el('li'); row.append(link(entry.label,id+'/practice/'+i)); choices.append(row);
      });
      page.append(choices);
    } else {
      const figure = el('figure');
      const graphic = el('div'); graphic.id='visual';
      renderVisual(graphic,id,frame,lang,choice);
      figure.append(graphic);
      page.append(figure,el('p',practice ? scene.experiment.choices[choice].result : scene.steps[frame].detail,'caption'));
    }
    const actions = el('nav','','actions');
    const prev = practice ? (choice < 0 ? id+'/3' : id+'/practice') : (frame ? id+'/'+frame : routes[section]);
    actions.append(link(say('← Back','← Назад'),prev));
    if (!practice) {
      actions.append(link(frame < 2 ? say('Next step →','Дальше →') : say('Try the question →','К вопросу →'), frame < 2 ? id+'/'+(frame+2) : id+'/practice','forward'));
    } else {
      const next = bank[index+1];
      const onward = link(choice < 0 ? say('Skip question','Пропустить') : (next ? say('Next chapter →','Следующая глава →') : say('Finish →','Завершить →')),next?.id || '',choice < 0 ? 'aside' : 'forward');
      onward.onclick = () => { const ticks = loadTicks(tickKey); ticks.add(id); saveTicks(tickKey,ticks); };
      actions.append(onward);
    }
    page.append(actions);
    const secondary = el('div','','secondary');
    const button = el('button',say('Reading notes','Заметки к главе')); button.onclick = () => readNotes(scene);
    secondary.append(button); page.append(secondary);
  }
  document.title = page.querySelector('h1').textContent + ' · Explain';
  if (moveFocus) { page.focus({preventScroll:true}); window.scrollTo(0,0); }
}
async function start() {
  if (await openPrivateNotes()) return;
  document.querySelector('#close').onclick = () => notes.close();
  notes.onclick = e => { if (e.target === notes) notes.close(); };
  document.querySelector('#lang').onclick = () => { lang = say('ru','en'); remember(lang); render(); };
  window.addEventListener('hashchange', () => {
    if (location.hash.startsWith('#notes=')) location.reload();
    else render(true);
  });
  window.addEventListener('keydown', e => {
    if (e.altKey || e.ctrlKey || e.metaKey || notes.open || !['ArrowLeft','ArrowRight'].includes(e.key)) return;
    const target = page.querySelector(e.key === 'ArrowLeft' ? '.actions a' : '.actions .forward');
    if (target) { e.preventDefault(); target.click(); }
  });
  render();
}
start();
