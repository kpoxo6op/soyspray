import './style.css';
import { frames } from './story.js';

const byId = id => document.getElementById(id);
const details = document.querySelector('details');
let index = 0;
let playing = false;
let timer;
let altered = false;
let request;
let liveResult = '';

function rejected() {
  return frames[index].view === 'verify' && altered;
}

function setPlaying(value) {
  clearTimeout(timer);
  playing = value && !rejected();
  byId('play').textContent = playing ? 'Ⅱ Пауза' : '▷ Автопоказ';
  byId('play').setAttribute('aria-pressed', String(playing));
  if (playing) {
    // Leave time for the entire caption and an unhurried second look at the diagram.
    timer = setTimeout(() => go(index + 1), 30000);
  }
}

function go(destination) {
  location.hash = frames[destination].id;
}

function verification() {
  const local = altered ? 5 : 4;
  byId('result').textContent = altered
    ? '4 ≠ 5 · Подпись отклонена. Буква A осталась в браузере.'
    : '4 = 4 · Подпись верна';
  byId('note').textContent = 'Остаток подписи: 4. Число браузера: ' + local + '.';
  byId('next').disabled = altered;
  byId('play').disabled = altered;
  byId('next').textContent = altered ? 'Соединение прервано' : frames[index].next;
  byId('try').textContent = altered ? 'Вернуть исходные данные' : 'Изменить данные разговора';
}

async function fetchByte() {
  request?.abort();
  const active = new AbortController();
  request = active;
  byId('try').disabled = true;
  byId('result').textContent = 'Запрашиваем файл A…';
  try {
    const response = await fetch('./A', { cache: 'no-store', signal: active.signal });
    if (!response.ok) throw new Error('HTTP ' + response.status);
    const bytes = new Uint8Array(await response.arrayBuffer());
    if (bytes.length !== 1 || bytes[0] !== 65) throw new Error('ответ отличается от A');
    liveResult = 'Сервер вернул 1 байт · 0x41 · A';
  } catch (error) {
    if (active.signal.aborted) return;
    liveResult = 'Не удалось получить A. Попробуй ещё раз.';
  }
  if (request === active) {
    byId('result').textContent = liveResult;
    byId('try').disabled = false;
  }
}

function render() {
  index = Math.max(0, frames.findIndex(frame => '#' + frame.id === location.hash));
  const f = frames[index];
  request?.abort();
  request = undefined;
  for (const id of ['section', 'title', 'left', 'wire', 'right', 'label', 'text', 'next']) byId(id).textContent = f[id];
  byId('count').textContent = 'Шаг ' + (index + 1) + ' из ' + frames.length;
  byId('back').disabled = index === 0;
  byId('next').disabled = false;
  byId('play').disabled = false;
  byId('note').textContent = f.note || '';
  byId('readout').textContent = f.formula || '';
  if (f.view === 'bits') {
    const bits = document.createElement('span');
    bits.className = 'bits';
    bits.setAttribute('aria-label', '01000001');
    for (const digit of '01000001') {
      const cell = document.createElement('i');
      cell.textContent = digit;
      if (digit === '1') cell.className = 'one';
      bits.append(cell);
    }
    byId('readout').append(bits);
    byId('note').textContent = 'Латинская A · число 65';
  }
  details.open = false;
  details.hidden = !f.detail;
  if (f.detail) {
    details.querySelector('summary').textContent = f.detail[0];
    byId('detail').textContent = f.detail[1];
  }
  byId('experiment').hidden = !['verify', 'live'].includes(f.view);
  byId('try').disabled = false;
  if (f.view === 'verify') verification();
  if (f.view === 'live') {
    byId('try').textContent = 'Запросить A у сервера';
    byId('result').textContent = liveResult;
  }
  byId('announcer').textContent = byId('count').textContent + '. ' + f.title;
  setPlaying(playing && index < frames.length - 1);
}

function advance(amount) {
  setPlaying(false);
  if (amount > 0 && rejected()) return;
  if (index + amount >= frames.length) go(0);
  else if (index + amount >= 0) go(index + amount);
}
byId('back').onclick = () => advance(-1);
byId('next').onclick = () => advance(1);
function togglePlay() {
  if (index === frames.length - 1) go(0);
  setPlaying(!playing);
}
byId('play').onclick = togglePlay;
byId('try').onclick = () => {
  setPlaying(false);
  if (frames[index].view === 'verify') {
    altered = !altered;
    verification();
  } else fetchByte();
};
details.addEventListener('toggle', () => { if (details.open) setPlaying(false); });
window.addEventListener('hashchange', render);
window.addEventListener('keydown', event => {
  if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault();
    if (event.repeat) return;
    setPlaying(false);
    const actions = [...document.querySelectorAll('#try, summary, nav button')]
      .filter(control => !control.disabled && control.getClientRects().length);
    const stops = [byId('frame'), ...actions];
    const current = Math.max(0, stops.indexOf(document.activeElement));
    const direction = event.key === 'ArrowDown' ? 1 : -1;
    stops[(current + direction + stops.length) % stops.length].focus();
  } else if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
    event.preventDefault();
    if (!event.repeat) {
      byId('frame').focus({ preventScroll: true });
      advance(event.key === 'ArrowRight' ? 1 : -1);
    }
  } else if ([' ', 'Enter'].includes(event.key) && !event.target.closest('button, a, summary')) {
    event.preventDefault();
    if (!event.repeat) togglePlay();
  }
});
document.addEventListener('visibilitychange', () => { if (document.hidden) setPlaying(false); });
render();
