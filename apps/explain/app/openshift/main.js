import './style.css';
import { lessons } from './lessons.js';
import { englishLessons } from './lessons-en.js';
import { renderVisual } from './visual.js';
import { openPrivateNotes } from './private.js';
import { languageAt, remember } from '../src/language.js';
import { loadTicks, saveTicks } from '../src/catalog.js';

const byId = (id) => document.getElementById(id);
async function start() {
  if (await openPrivateNotes()) return;
  let lang = languageAt(new URL(location.href), 'ru');
  let chapter = Math.max(0, lessons.findIndex(item => item.id === location.hash.slice(1)));
  let step = 0;
  let choice = -1;
  const key = 'explain.openshift.done';
  const done = loadTicks(key);
  const text = (ru, en) => lang === 'ru' ? ru : en;
  const course = () => lang === 'ru' ? lessons : englishLessons;
  function show() {
    const scene = course()[chapter];
    const frame = scene.steps[step];
    const last = step === scene.steps.length - 1;
    document.documentElement.lang = lang;
    byId('home').href = '/' + lang + '/';
    byId('lang').textContent = text('EN','RU');
    byId('sceneLabel').textContent = text('Сцена','Scene');
    byId('chapters').replaceChildren(...course().map((item,i) => new Option((i+1) + '. ' + item.title, i)));
    byId('chapters').value = chapter;
    byId('title').textContent = scene.title;
    byId('question').textContent = scene.question;
    renderVisual(byId('visual'), scene.id, step, lang, last ? choice : -1);
    function caption() {
      const answer = last ? scene.experiment.choices[choice] : null;
      byId('stepLabel').textContent = answer ? text('Результат', 'Result') : (step+1) + ' / ' + scene.steps.length + ' · ' + frame.label;
      byId('value').textContent = answer?.label ?? frame.value;
      byId('detail').textContent = answer?.result ?? frame.detail;
    }
    caption();
    byId('back').disabled = !chapter && !step;
    byId('back').ariaLabel = text('Предыдущий шаг','Previous step');
    byId('next').textContent = last ? (chapter === course().length-1 ? text('Завершить','Finish') : text('Следующая сцена →','Next scene →')) : text('Следующий шаг →','Next step →');
    byId('experiment').hidden = !last;
    byId('prompt').textContent = scene.experiment.prompt;
    const choices = scene.experiment.choices;
    byId('choices').replaceChildren(...choices.map((entry,i) => {
      const btn = document.createElement('button');
      btn.textContent = entry.label;
      btn.setAttribute('aria-pressed', String(i === choice));
      btn.onclick = () => {
        choice = i;
        renderVisual(byId('visual'), scene.id, step, lang, choice);
        caption();
        for (const b of byId('choices').children) b.setAttribute('aria-pressed', String(b === btn));
      };
      return btn;
    }));

    byId('termsHeading').textContent = text('Что означают термины?', 'What do these terms mean?');
    byId('terms').textContent = text(
      'Нода — машина в кластере. Pod — группа контейнеров, которую Kubernetes размещает целиком на одной ноде. Request — количество CPU или памяти, которое планировщик учитывает при размещении. Образ содержит файлы для запуска контейнера. Digest однозначно определяет его содержимое.',
      'A node is a machine in the cluster. A pod is a group of containers that Kubernetes places together on one node. A request tells the scheduler how much CPU or memory to budget for that pod. An image holds the files a container starts with. Its digest identifies the exact contents.'
    );
    byId('spoken').textContent = scene.spoken;
    byId('brief').textContent = text('Объяснить по-английски','In plain English');
    byId('reference').textContent = text('Документация','Documentation');
  }
  function jump(index) {
    chapter = index;
    step = 0;
    choice = -1;
    byId('notes').open = false;
    history.replaceState(null,'','#' + lessons[index].id);
    show();
    window.scrollTo(0,0);
  }
  byId('chapters').onchange = e => jump(Number(e.target.value));
  byId('next').onclick = () => {
    if (step + 1 < course()[chapter].steps.length) { step++; show(); return; }
    done.add(lessons[chapter].id);
    saveTicks(key, done);
    if (chapter + 1 < course().length) jump(chapter + 1);
    else location.assign('/' + lang + '/');
  };
  byId('back').onclick = () => {
    if (step) { step--; show(); }
    else if (chapter) { jump(chapter-1); step = course()[chapter].steps.length-1; show(); }
  };
  byId('lang').onclick = () => { lang = text('en','ru'); remember(lang); show(); };
  window.addEventListener('hashchange', () => {
    if (location.hash.startsWith('#notes=')) { location.reload(); return; }
    jump(Math.max(0, lessons.findIndex(item => item.id === location.hash.slice(1))));
  });
  window.addEventListener('keydown', e => {
    if (e.altKey || e.ctrlKey || e.metaKey || e.target.closest('select,input,textarea')) return;
    if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
      e.preventDefault();
      byId(e.key === 'ArrowRight' ? 'next' : 'back').click();
    }
  });
  show();
}
start();
