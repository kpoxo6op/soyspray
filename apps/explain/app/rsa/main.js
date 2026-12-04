import { tr, languageAt, localeUrl, remember } from '../src/language.js';
import './style.css';
import { edition } from './edition.js';
import { ui } from './interface.js';
import { draw } from './scenes.js';
import { records } from './records.js';

const $ = (id) => document.getElementById(id);
const board = $('board'),
  menu = $('menu');
const reduced = matchMedia('(prefers-reduced-motion: reduce)');
const state = { trusted: true, original: true, intact: true };
let language = languageAt(new URL(location.href), 'ru');
document.documentElement.lang = language;
let { frames, notes } = edition(language);
let replyStatus = '';
const duration = 7600;
let cues = [],
  index = 0,
  time = 0,
  last = 0,
  raf = 0,
  timer = 0,
  scene,
  running = false,
  request;
function frame() {
  return frames[index];
}
function blocked() {
  return (
    (frame().id === 'trust-chain' && !state.trusted) ||
    (frame().id === 'verify' && !state.original) ||
    (frame().id === 'integrity' && !state.intact)
  );
}
function clearTimer() {
  clearTimeout(timer);
  timer = 0;
}
function schedule() {
  clearTimer();
  if (
    $('auto').checked &&
    !blocked() &&
    index < frames.length - 1 &&
    !menu.open &&
    !document.hidden &&
    time === duration
  )
    timer = setTimeout(() => go(index + 1), 12000);
}
function sample() {
  scene.at(time / duration);
  const f = frame();
  const caption = scene.caption(time / duration) || (time < duration * 0.48 ? f.start : f.end);
  if ($('caption').textContent !== caption) $('caption').textContent = caption;
  const transportLabel =
    time === duration
      ? tr('↻ Повтор', '↻ Replay')
      : reduced.matches
        ? tr('Следующая фаза', 'Next phase')
        : running
          ? tr('Ⅱ Пауза', 'Ⅱ Pause')
          : tr('▷ Продолжить', '▷ Resume');
  if ($('motion').textContent !== transportLabel) $('motion').textContent = transportLabel;
}
function pause() {
  running = false;
  cancelAnimationFrame(raf);
  clearTimer();
  if (scene) sample();
}
function tick(now) {
  if (!running) return;
  const part = cues.find((c) => time / duration < c.end) || cues.at(-1);
  time = Math.min(duration, time + Math.min(100, now - last) * part.rate);
  last = now;
  if (time === duration) running = false;
  sample();
  if (running) raf = requestAnimationFrame(tick);
  else schedule();
}
function play() {
  if (running) return;
  clearTimer();
  if (reduced.matches) {
    const stops = [...new Set([0.35, 0.68, 1, ...cues.map((c) => Math.min(1, c.at + 0.02))])].sort(
      (a, b) => a - b
    );
    time = time === duration ? 0 : (stops.find((t) => t > time / duration + 0.025) ?? 1) * duration;
    sample();
    schedule();
    return;
  }
  if (time === duration) time = 0;
  running = true;
  last = performance.now();
  sample();
  raf = requestAnimationFrame(tick);
}
function go(i) {
  pause();
  location.hash = frames[(i + frames.length) % frames.length].id;
}
function paint() {
  const f = frame();
  scene = draw(board, f, state);
  const custom = scene.cues();
  const speech = custom.length
    ? [...(custom[0].at === 0 ? [] : [{ at: 0, text: f.start }]), ...custom]
    : [
        { at: 0, text: f.start },
        { at: 0.48, text: f.end }
      ];
  cues = speech.map((cue, i) => {
    const end = speech[i + 1]?.at ?? 1;
    const span = (end - cue.at) * duration;
    const reading = 700 + cue.text.split(/\s+/).length * 315;
    return { at: cue.at, end, rate: Math.min(1, span / reading) };
  });
  sample();
  $('back').disabled = index === 0;
  $('next').disabled = blocked();
  $('next').textContent = blocked()
    ? tr('Остановлено', 'Stopped')
    : index === frames.length - 1
      ? tr('К началу ↺', 'Start again ↺')
      : tr('Дальше →', 'Next →');
  const action = {
    'trust-chain': state.trusted
      ? tr('Убрать доверие к X1', 'Remove trust in X1')
      : tr('Вернуть доверие к X1', 'Trust X1 again'),
    verify: state.original
      ? tr('Изменить подписанные данные', 'Change the signed data')
      : tr('Вернуть исходные данные', 'Restore the original data'),
    integrity: state.intact
      ? tr('Изменить байт в пути', 'Change a byte in transit')
      : tr('Вернуть целую запись', 'Restore the intact record'),
    reply: tr('Запросить A у сервера', 'Fetch A from the server')
  }[f.id];
  $('experiment').hidden = !action;
  $('experiment').textContent = action || '';
}
function updateText() {
  const f = frame();
  $('title').textContent = f.title;
  $('section').textContent = f.section;
  $('contents').textContent = tr('Сцены · ', 'Scenes · ') + (index + 1) + ' / ' + frames.length;
  $('more').open = false;
  $('more').hidden = !notes[f.id];
  $('note').textContent = notes[f.id] || '';
}
function enter() {
  pause();
  request?.abort();
  request = undefined;
  index = Math.max(
    0,
    frames.findIndex((f) => '#' + f.id === location.hash)
  );
  updateText();
  replyStatus = '';
  $('result').textContent = '';
  $('experiment').disabled = false;
  time = reduced.matches ? duration : 0;
  paint();
  if (!reduced.matches && !document.hidden) play();
  else schedule();
  window.scrollTo(0, 0);
}
async function liveByte() {
  const active = new AbortController();
  request = active;
  $('experiment').disabled = true;
  try {
    const r = await fetch('/rsa/A', { cache: 'no-store', signal: active.signal });
    const b = new Uint8Array(await r.arrayBuffer());
    if (!r.ok || b.length !== 1 || b[0] !== 65) throw new Error();
    replyStatus = 'ok';
    renderReply();
  } catch {
    if (!active.signal.aborted) {
      replyStatus = 'error';
      renderReply();
    }
  } finally {
    if (request === active) $('experiment').disabled = false;
  }
}
$('experiment').onclick = () => {
  pause();
  const id = frame().id;
  if (id === 'reply') return liveByte();
  if (id === 'trust-chain') state.trusted = !state.trusted;
  if (id === 'verify') state.original = !state.original;
  if (id === 'integrity') state.intact = !state.intact;
  time = reduced.matches ? duration : 0;
  paint();
  if (!reduced.matches) play();
};
$('motion').onclick = () => (running ? pause() : play());
$('back').onclick = () => go(index - 1);
$('next').onclick = () => go(index + 1);
let resumeAfterMenu = false,
  menuFrame;
$('contents').onclick = () => {
  resumeAfterMenu = running;
  menuFrame = frame();
  pause();
  menu.showModal();
  for (const link of $('list').querySelectorAll('a')) {
    if (link.hash === '#' + frame().id) link.setAttribute('aria-current', 'step');
    else link.removeAttribute('aria-current');
  }
};
$('close').onclick = () => menu.close();
menu.addEventListener('close', () => {
  if (menuFrame === frame() && resumeAfterMenu && !reduced.matches && time < duration && !document.hidden)
    play();
  else schedule();
});
$('auto').onchange = () => {
  if ($('auto').checked) resumeAfterMenu = true;
  schedule();
};
$('auto').addEventListener('keydown', (e) => {
  if (e.key === 'Enter') {
    e.preventDefault();
    if (!e.repeat) $('auto').click();
  }
});
function renderReply() {
  $('result').textContent =
    replyStatus === 'ok'
      ? tr('Сервер вернул A · 1 байт · 0x41', 'Server returned A · 1 byte · 0x41')
      : replyStatus === 'error'
        ? tr('Ответ не получен. Попробуй ещё раз.', 'No reply received. Try again.')
        : '';
}
function updateShell() {
  const labels = ui[language],
    link = $('language');
  document.title = labels.title;
  $('home').textContent = labels.home;
  $('home').href = '/' + language + '/';
  link.textContent = labels.other.toUpperCase();
  link.lang = labels.other;
  link.hreflang = labels.other;
  link.href = localeUrl(labels.other);
  link.setAttribute('aria-label', labels.switchLabel);
  $('menu-title').textContent = labels.scenes;
  $('back').setAttribute('aria-label', labels.previous);
  document.querySelector('nav').setAttribute('aria-label', labels.controls);
  $('close').textContent = labels.close;
  $('auto-label').textContent = labels.auto;
  $('more-label').textContent = labels.more;
  $('list').replaceChildren();
  let section = '';
  for (const f of frames) {
    if (section !== f.section) {
      section = f.section;
      const h = document.createElement('h3');
      h.textContent = section;
      $('list').append(h);
    }
    const a = document.createElement('a');
    a.href = '#' + f.id;
    a.textContent = f.title;
    a.onclick = () => menu.close();
    $('list').append(a);
  }
}
function switchEdition(next) {
  if (next === language) return;
  language = next;
  document.documentElement.lang = language;
  ({ frames, notes } = edition(language));
  updateShell();
  updateText();
  paint();
  renderReply();
}
$('language').addEventListener('click', (event) => {
  if (event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  const next = ui[language].other;
  // Record both sides explicitly so Back also works from a legacy, language-neutral URL.
  history.replaceState(history.state, '', localeUrl(language));
  history.pushState(null, '', localeUrl(next));
  remember(next);
  switchEdition(next);
});
window.addEventListener('popstate', () => {
  const next = languageAt(new URL(location.href), 'ru');
  if (next !== language) {
    remember(next);
    switchEdition(next);
  }
});
window.addEventListener('keydown', (e) => {
  if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault();
    pause();
    const actions = menu.open
      ? [...menu.querySelectorAll('button,input,summary,a')]
      : ['experiment', 'motion', 'next', 'contents', 'language', 'back'].map($);
    const nodes = actions.filter((n) => !n.disabled && n.getClientRects().length);
    const i = nodes.indexOf(document.activeElement),
      d = e.key === 'ArrowDown' ? 1 : -1;
    nodes[(i + d + nodes.length) % nodes.length].focus();
    return;
  }
  if (menu.open) return;
  if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
    e.preventDefault();
    if (e.repeat) return;
    if ((e.key === 'ArrowRight' && blocked()) || (e.key === 'ArrowLeft' && index === 0)) return;
    $('frame').focus({ preventScroll: true });
    go(index + (e.key === 'ArrowRight' ? 1 : -1));
  } else if ([' ', 'Enter'].includes(e.key) && !e.target.closest('button,a,input')) {
    e.preventDefault();
    if (!e.repeat) $('motion').click();
  }
});
window.addEventListener('hashchange', () => {
  $('language').href = localeUrl(ui[language].other);
  enter();
});
let small;
new ResizeObserver(() => {
  const next = board.clientWidth < 570;
  if (scene && small !== next) paint();
  small = next;
}).observe(board);
document.addEventListener('visibilitychange', () => {
  if (document.hidden) pause();
});
reduced.addEventListener('change', () => {
  pause();
  time = duration;
  sample();
});
updateShell();
enter();

records()
  .then((value) => {
    state.records = value;
    if (['aes-mask', 'request', 'reply', 'integrity'].includes(frame().id)) paint();
  })
  .catch(() => {
    // Without Web Crypto the drawings still illustrate the protocol.
  });
