import './style.css';
import { makeShape } from './geometry.js';
import { draw } from './render.js';
import { beatSeconds, exhibits, viewsFor } from './story.js';

const $ = (id) => document.getElementById(id);
const models = exhibits.map((e) => makeShape(e.id));
const bounds = models.map((m) => {
    const w = m.vertices.map((p) => p[3]);
    return [Math.min(...w), Math.max(...w)];
});
const reduced = matchMedia('(prefers-reduced-motion: reduce)');
const model = $('model'),
    param = $('param');
const titles = {
    projection: '4D projection',
    lens: 'Through a pentagon',
    chamber: 'One boundary cell',
    slice: '3D cross-section',
};
let selected = 0,
    mode = 'projection',
    angle = 0,
    yaw = -0.47,
    pitch = -0.25,
    fraction = 0.5;
let playing = !reduced.matches,
    touring = new URLSearchParams(location.search).get('tour') === '1' && !reduced.matches;
let elapsed = 0,
    frame = 0,
    lastTime = 0,
    lastPaint = 0;
let dragging = null;
let magnification = 1.45;

function sliceLevel() {
    const [low, high] = bounds[selected];
    return low + fraction * (high - low);
}

function paint() {
    draw(model, models[selected], { angle, yaw, pitch, mode, level: sliceLevel(), magnification });
    const isSlice = mode === 'slice';
    const value =
        mode === 'lens'
            ? Math.round(magnification * 100)
            : isSlice
              ? Math.round(fraction * 100)
              : Math.round((angle * 180) / Math.PI);
    param.value = value;
    const label = mode === 'lens' ? magnification.toFixed(2) + '×' : isSlice ? value + '%' : value + '°';
    if ($('value').textContent !== label) {
        $('value').textContent = label;
        param.setAttribute('aria-valuetext', label);
    }
}

function resetPose() {
    magnification = 1.45;
    angle = 0;
    yaw = -0.47;
    pitch = -0.25;
    fraction = 0.5;
}

function animate(now) {
    frame = 0;
    if (document.hidden || !playing) return;
    const dt = lastTime ? Math.min((now - lastTime) / 1000, 0.15) : 0;
    lastTime = now;
    elapsed += dt;
    if (touring && elapsed >= beatSeconds) {
        const scenes = viewsFor(exhibits[selected]);
        const next = (scenes.indexOf(mode) + 1) % scenes.length;
        select(next === 0 ? (selected + 1) % exhibits.length : selected, scenes[next]);
    }
    if (mode === 'projection') angle = (angle + dt * 0.24) % (2 * Math.PI);
    if (mode === 'chamber') yaw += dt * 0.23;
    if (mode === 'lens') {
        yaw += dt * 0.065;
        if (touring) magnification = 1.45 + (1.7 * (1 - Math.cos((Math.PI * elapsed) / beatSeconds))) / 2;
    }
    if (mode === 'slice') {
        phase += dt * 0.47;
        fraction = (1 - Math.cos(phase)) * 0.5;
    }
    if (now - lastPaint >= 1000 / 32) {
        paint();
        lastPaint = now;
    }
    queue();
}
let phase = Math.PI / 2;
function queue() {
    if (playing && !frame && !document.hidden) frame = requestAnimationFrame(animate);
}

function playbackUI() {
    $('tour').textContent = touring ? 'Stop tour' : 'Play tour';
    $('tour').setAttribute('aria-pressed', String(touring));
    $('motion').textContent = playing ? 'Pause motion' : 'Play motion';
}
function pause() {
    playing = false;
    touring = false;
    lastTime = 0;
    cancelAnimationFrame(frame);
    frame = 0;
    playbackUI();
}
function select(i, view, updateHash = true) {
    selected = i;
    mode = view;
    elapsed = 0;
    phase = Math.PI / 2;
    resetPose();
    const e = exhibits[i],
        m = models[i];
    document.querySelector('[data-mode=lens]').hidden = !e.lens;
    if (mode === 'lens') {
        // Aim along a pentagonal face normal of the outer dodecahedron.
        const face = m.cellFaces[0];
        const n = [0, 1, 2].map((k) => face.reduce((sum, j) => sum + m.vertices[j][k], 0));
        yaw = -Math.atan2(n[0], n[2]);
        pitch = Math.atan2(n[1], Math.hypot(n[0], n[2]));
    }
    $('title').textContent = e.title;
    $('stage-title').textContent = e.title;
    $('stage-kind').textContent = titles[mode];
    $('explanation').textContent = {
        lens: 'A perspective projection through one outer cell.',
        projection: 'A 3D shadow of the entire 4D shape.',
        chamber: 'One of the solids that bound the 4D shape.',
        slice: 'Only the points at one fourth-coordinate value (w).',
    }[mode];
    $('lesson').textContent = e[mode];
    $('model').setAttribute(
        'aria-label',
        e.title + ' • ' + titles[mode] + '. Drag or use arrow keys to orbit.',
    );
    $('key').textContent =
        mode === 'chamber'
            ? 'Isolated ' + e.cell.toLowerCase()
            : mode === 'slice'
              ? 'Edges of the cut'
              : 'Violet to mint · depth cue';
    $('key').classList.toggle('cell', mode === 'chamber');
    // The chamber slider uses the same rigid 4D rotation as the projection.
    $('paramLabel').textContent =
        mode === 'lens' ? 'Chamber magnification' : mode === 'slice' ? 'Cut position along w' : '4D rotation';
    param.min = mode === 'lens' ? 100 : 0;
    param.max = mode === 'lens' ? 400 : mode === 'slice' ? 100 : 360;
    const counts = [m.vertices.length, m.edges.length, m.faces.length, m.cells];
    ['vertices', 'edges', 'faces', 'cells'].forEach(
        (id, j) => ($(id).textContent = counts[j].toLocaleString('en')),
    );
    document
        .querySelectorAll('[data-mode]')
        .forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.mode === mode)));
    [...$('gallery').children].forEach((b, j) => b.setAttribute('aria-pressed', String(j === i)));
    if (updateHash && location.hash !== '#' + e.id) history.replaceState(null, '', '#' + e.id);
    paint();
    playbackUI();
    queue();
}

function readHash() {
    const i = exhibits.findIndex((e) => e.id === location.hash.slice(1));
    select(Math.max(i, 0), 'projection', false);
}
for (const [i, e] of exhibits.entries()) {
    const button = document.createElement('button');
    button.className = 'exhibit';
    button.innerHTML =
        '<canvas aria-hidden="true"></canvas><span><strong>' +
        e.title +
        '</strong><small>' +
        e.subtitle +
        '</small></span>';
    button.onclick = () => {
        pause();
        select(i, 'projection');
    };
    $('gallery').append(button);
}
function drawPreviews() {
    [...$('gallery').children].forEach((b, i) =>
        draw(
            b.firstChild,
            models[i],
            { angle: 0.1, yaw: -0.45, pitch: -0.24, mode: 'projection', level: 0 },
            true,
        ),
    );
}
document.querySelectorAll('[data-mode]').forEach(
    (b) =>
        (b.onclick = () => {
            pause();
            select(selected, b.dataset.mode);
        }),
);
$('tour').onclick = () => {
    if (touring) {
        pause();
        return;
    }
    touring = true;
    playing = true;
    select(selected, 'projection');
};
$('motion').onclick = () => {
    if (playing) {
        pause();
        return;
    }
    playing = true;
    lastTime = 0;
    playbackUI();
    queue();
};
$('reset').onclick = () => {
    pause();
    select(selected, mode);
};
param.oninput = () => {
    pause();
    if (mode === 'lens') magnification = param.valueAsNumber / 100;
    else if (mode === 'slice') {
        fraction = param.valueAsNumber / 100;
        phase = Math.acos(1 - 2 * fraction);
    } else angle = (param.valueAsNumber * Math.PI) / 180;
    paint();
};
model.onpointerdown = (e) => {
    if (dragging) return;
    pause();
    dragging = { id: e.pointerId, x: e.clientX, y: e.clientY };
    model.setPointerCapture(e.pointerId);
};
model.onpointermove = (e) => {
    if (dragging?.id !== e.pointerId) return;
    yaw += (e.clientX - dragging.x) * 0.012;
    pitch += (e.clientY - dragging.y) * 0.012;
    dragging.x = e.clientX;
    dragging.y = e.clientY;
    paint();
};
model.onlostpointercapture = () => {
    dragging = null;
};
model.onkeydown = (e) => {
    const delta = { ArrowLeft: [-0.14, 0], ArrowRight: [0.14, 0], ArrowUp: [0, -0.14], ArrowDown: [0, 0.14] }[
        e.key
    ];
    if (!delta) return;
    e.preventDefault();
    pause();
    yaw += delta[0];
    pitch += delta[1];
    paint();
};
$('full').hidden = !document.fullscreenEnabled;
$('full').onclick = async () => {
    try {
        if (document.fullscreenElement) await document.exitFullscreen();
        else await document.documentElement.requestFullscreen();
    } catch {
        $('full').hidden = true;
    }
};
document.addEventListener('fullscreenchange', () =>
    $('full').setAttribute('aria-label', document.fullscreenElement ? 'Exit fullscreen' : 'Enter fullscreen'),
);
document.addEventListener('visibilitychange', () => {
    lastTime = 0;
    queue();
});
reduced.addEventListener('change', () => {
    if (reduced.matches) pause();
});
window.addEventListener('hashchange', () => {
    pause();
    readHash();
});
new ResizeObserver(() => {
    paint();
    drawPreviews();
}).observe(model);
readHash();
drawPreviews();
