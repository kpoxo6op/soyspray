import { manual, steps } from './steps.js';

const byId = (id) => document.getElementById(id);
const back = byId('back');
const next = byId('next');
let index = 0;

function show() {
    index = Math.max(
        0,
        steps.findIndex((step) => step.id === location.hash.slice(1)),
    );
    const step = steps[index];
    byId('count').textContent = `Шаг ${index + 1} из ${steps.length}`;
    for (const key of ['phase', 'title', 'action', 'check'])
        byId(key).textContent = step[key];
    byId('photo').src = step.image.includes('.')
        ? step.image
        : step.image + '.webp';
    byId('photo').alt = step.caption;
    byId('caption').textContent = step.caption;
    if (step.page) {
        const link = document.createElement('a');
        link.href = manual + '#page=' + step.page;
        link.textContent = 'PDF продавца';
        byId('caption').append(' · ', link);
    }
    const marker = byId('marker');
    marker.hidden = !step.mark;
    if (step.mark) {
        marker.style.left = step.mark[0] + '%';
        marker.style.top = step.mark[1] + '%';
    }
    back.disabled = index === 0;
    next.textContent = index === steps.length - 1 ? 'К началу ↺' : 'Дальше →';
    window.scrollTo(0, 0);
}

function go(target) {
    location.hash = steps[Math.max(0, Math.min(target, steps.length - 1))].id;
}
back.onclick = () => go(index - 1);
next.onclick = () => go(index === steps.length - 1 ? 0 : index + 1);
document.addEventListener('keydown', (event) => {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    if (!['ArrowLeft', 'ArrowRight'].includes(event.key)) return;
    event.preventDefault();
    if (!event.repeat) go(index + (event.key === 'ArrowRight' ? 1 : -1));
});
window.addEventListener('hashchange', show);
show();
next.focus({ preventScroll: true });
