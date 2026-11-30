import './style.css';
import { exhibits } from './story.js';

const film = document.querySelector('#film');
const menu = document.querySelector('#menu');
const notice = document.querySelector('#notice');
const resume = document.querySelector('#resume');
const gallery = document.querySelector('#shapes');
const landmarks = document.querySelector('#landmarks');
const full = document.querySelector('#full');
const total = exhibits.reduce((sum, e) => sum + e.length, 0);
const starts = exhibits.map((_, i) => exhibits.slice(0, i).reduce((sum, e) => sum + e.length, 0));
const indexFromHash = () =>
  Math.max(
    0,
    exhibits.findIndex((e) => location.hash === '#' + e.id),
  );
let chapter = indexFromHash();
let ready = false;
let attempt = 0;

function syncChapter() {
  if (!ready) return;
  const index = starts.reduce((last, start, i) => (film.currentTime + 0.001 >= start ? i : last), 0);
  chapter = index;
  if (location.hash !== '#' + exhibits[index].id) history.replaceState(null, '', '#' + exhibits[index].id);
  [...gallery.children].forEach((b, i) => b.setAttribute('aria-current', String(i === index)));
}
function controls(message = '') {
  attempt++;
  film.pause();
  notice.textContent = message;
  const exhibit = exhibits[chapter];
  const stopTimes = [3, 12, 24];
  landmarks.replaceChildren(...exhibit.landmarks.map((name, i) => {
    const button = document.createElement('button');
    button.textContent = name;
    button.disabled = !ready;
    button.onclick = () => {
      film.currentTime = starts[chapter] + exhibit.flightLength + stopTimes[i];
      play();
    };
    return button;
  }));
  menu.hidden = false;
  resume.focus({ preventScroll: true });
}
async function play() {
  if (film.error) {
    location.reload();
    return;
  }
  const request = ++attempt;
  menu.hidden = true;
  film.focus({ preventScroll: true });
  try {
    await film.play();
  } catch (error) {
    if (request === attempt && error.name !== 'AbortError') controls('Press play to start the flight.');
  }
}
function go(index) {
  chapter = (index + exhibits.length) % exhibits.length;
  if (ready) film.currentTime = starts[chapter];
  syncChapter();
  play();
}
function seek(delta) {
  if (!ready) return;
  film.currentTime = (film.currentTime + delta + total) % total;
  syncChapter();
}
for (const [i, e] of exhibits.entries()) {
  const button = document.createElement('button');
  button.textContent = e.title;
  button.onclick = () => go(i);
  gallery.append(button);
}
film.addEventListener(
  'loadedmetadata',
  () => {
    ready = true;
    film.currentTime = starts[chapter];
    syncChapter();
    if (
      matchMedia('(prefers-reduced-motion: reduce)').matches &&
      new URLSearchParams(location.search).get('tour') !== '1'
    )
      controls();
    else play();
  },
  { once: true },
);
film.addEventListener('timeupdate', syncChapter);
film.addEventListener('error', () => {
  resume.textContent = 'Reload film';
  controls('The film could not load.');
});
film.onclick = () => controls();
resume.onclick = play;
document.querySelector('#back').onclick = () => {
  seek(-5);
  play();
};
document.querySelector('#forward').onclick = () => {
  seek(5);
  play();
};
full.hidden = !document.fullscreenEnabled;
full.onclick = async () => {
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else await document.documentElement.requestFullscreen();
    play();
  } catch {
    full.hidden = true;
  }
};
window.addEventListener('hashchange', () => go(indexFromHash()));
document.addEventListener('keydown', (e) => {
  if (e.altKey || e.ctrlKey || e.metaKey) return;
  if (e.key === 'MediaPlayPause' || (menu.hidden && ['Enter', ' '].includes(e.key))) {
    e.preventDefault();
    if (!e.repeat) menu.hidden ? controls() : play();
    return;
  }
  if (!menu.hidden && e.key === 'Escape') {
    e.preventDefault();
    play();
    return;
  }
  const delta = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -1, ArrowDown: 1 }[e.key];
  if (!delta) return;
  e.preventDefault();
  if (menu.hidden) {
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') seek(5 * delta);
    else if (!e.repeat) go(chapter + delta);
    return;
  }
  const buttons = [...menu.querySelectorAll('button:not([hidden]),a[href]')];
  const at = buttons.indexOf(document.activeElement);
  buttons[(at + delta + buttons.length) % buttons.length].focus();
});
// A cached file can already have metadata when the deferred bundle starts.
if (film.readyState >= HTMLMediaElement.HAVE_METADATA && !ready)
  film.dispatchEvent(new Event('loadedmetadata'));
