const reduced = matchMedia('(prefers-reduced-motion: reduce)');
const button = document.querySelector('#play');
const links = [...document.querySelectorAll('.reading-map a')];
const chapters = links.map(link => document.querySelector(link.hash));
const args = new URLSearchParams(location.search);
let playing = false;
let time = 0;
let position = 0;
let pauseUntil = 0;
let frame;
let current = 0;
const seen = new Set();
const active = new Map();

function updateMap() {
    let index = 0;
    chapters.forEach((section, i) => {
        if (section.getBoundingClientRect().top <= innerHeight * .32) index = i;
    });
    if (index === current) return;
    links[current].removeAttribute('aria-current');
    links[index].setAttribute('aria-current','location');
    current = index;
}
window.addEventListener('scroll', updateMap, {passive:true});
window.addEventListener('resize', updateMap);
updateMap();

function setPlaying(value) {
    playing = value;
    button.textContent = playing ? 'Ⅱ Pause' : '▶ Play';
    button.setAttribute('aria-pressed', String(playing));
    cancelAnimationFrame(frame);
    if (!playing) return;
    position = scrollY;
    time = 0;
    pauseUntil = performance.now() + (position < 5 ? 4500 : 500);
    frame = requestAnimationFrame(tick);
}
let ending = false;
function tick(now) {
    if (!playing) return;
    if (now >= pauseUntil) {
        if (ending) {
            ending = false;
            seen.clear();
            document.querySelectorAll('.diagram').forEach(d => d.classList.remove('show'));
            position = 0;
            pauseUntil = now + 4500;
        } else {
            position += time ? Math.min(now-time,80) * innerHeight / 23000 : 0;
            if (position + innerHeight >= document.documentElement.scrollHeight) {
                ending = true;
                pauseUntil = now + 6000;
            }
        }
        window.scrollTo(0,Math.floor(position));
    }
    time = now;
    frame = requestAnimationFrame(tick);
}
function stop() { ending = false; setPlaying(false); }
button.addEventListener('click',()=>setPlaying(!playing));
for (const event of ['pointerdown','touchstart','wheel']) {
    window.addEventListener(event, e => { if (!button.contains(e.target)) stop(); }, {passive:true});
}
document.addEventListener('keydown', e => {
    if (e.repeat || e.target.closest('button,a')) return;
    if (['Enter',' ','MediaPlayPause'].includes(e.key)) {
        e.preventDefault();
        setPlaying(!playing);
    } else if (['ArrowDown','ArrowUp','Home','End','PageUp','PageDown'].includes(e.key)) stop();
});
let resume = false;
document.addEventListener('visibilitychange',()=>{
    if (document.hidden) { resume = playing; stop(); }
    else if (resume) setPlaying(true);
});
window.addEventListener('load',()=>{
    setPlaying((!location.hash || args.get('tour') === '1') && !reduced.matches && args.get('tour') !== '0' && args.get('interview') !== '1' && !document.hidden);
},{once:true});

// The transcript holds its full height even while a command is being typed.
function replay(shell) {
    active.get(shell)?.();
    const lines = [...shell.querySelectorAll('.line')].map(line => {
        const code = line.querySelector('code');
        const output = line.querySelector('samp');
        const text = code.textContent;
        const typed = document.createElement('span');
        const rest = document.createElement('span');
        rest.className = 'waiting';
        rest.textContent = text;
        code.replaceChildren(typed, rest);
        output.classList.add('waiting');
        return {code, output, text, typed, rest};
    });
    let handle;
    function finish() {
        cancelAnimationFrame(handle);
        for (const {code,text,output} of lines) {
            code.textContent = text;
            output.classList.remove('waiting');
        }
        active.delete(shell);
    }
    active.set(shell,finish);
    const start = performance.now();
    function step(now) {
        let elapsed = now-start;
        for (const {text,typed,rest,output} of lines) {
            const duration = Math.min(2650, 420 + text.length*28);
            const n = Math.min(text.length, Math.floor(text.length*elapsed/duration));
            typed.textContent = text.slice(0,n);
            rest.textContent = text.slice(n);
            typed.classList.toggle('typing',elapsed < duration+180);
            if (elapsed < duration+200) break;
            if (output.classList.contains('waiting')) {
                output.classList.remove('waiting');
                if (!reduced.matches) output.animate([{opacity:0},{opacity:1}],{duration:240});
            }
            elapsed -= duration+1250;
            if (elapsed < 0) break;
            if (output === lines[lines.length-1].output) return finish();
        }
        handle = requestAnimationFrame(step);
    }
    handle = requestAnimationFrame(step);
}
function draw(figure) {
    active.get(figure)?.();
    figure.classList.remove('show');
    void figure.offsetWidth;
    figure.classList.add('show');
    const status = figure.querySelector('.route-status');
    if (!status || reduced.matches) return;
    const final = status.textContent;
    const timers = [];
    function finish() {
        timers.forEach(clearTimeout);
        status.textContent = final;
        active.delete(figure);
    }
    active.set(figure,finish);
    status.textContent = 'Memes is running on node-0.';
    for (const [delay, text] of [
        [2000, 'Node-0 goes offline for maintenance.'],
        [3600, 'Node-1 is online. The rule only allows node-0.'],
        [5900, 'Node-2 is online. The same rule excludes it.']
    ]) timers.push(setTimeout(()=>{ status.textContent = text; },delay));
    timers.push(setTimeout(finish,8300));
}
const focusBand = new IntersectionObserver(entries => {
    for (const {target,isIntersecting} of entries) {
        if (!isIntersecting || reduced.matches || seen.has(target)) continue;
        const box = target.getBoundingClientRect();
        if (box.top > innerHeight * .75 && box.top > innerHeight - box.height * .65) continue;
        seen.add(target);
        if (target.classList.contains('diagram')) draw(target);
        else replay(target);
    }
},{threshold:[0,.25,.5,.7,1]});
document.querySelectorAll('.shell,.diagram').forEach(el => {
    focusBand.observe(el);
    el.querySelector('button')?.addEventListener('click',()=>{ stop(); if (el.classList.contains('diagram')) draw(el); else replay(el); });
});
reduced.addEventListener('change',()=>{stop(); active.forEach(finish=>finish());});
// A TV only needs the Grafana instances near its current reading position.
const nearby = new IntersectionObserver(entries => {
    for (const {target, isIntersecting} of entries) {
        const existing = target.querySelector("iframe");
        if (!isIntersecting || location.protocol === "file:") {
            existing?.remove();
            continue;
        }
        if (existing) continue;
        const frame = document.createElement("iframe");
        frame.title = target.dataset.title;
        frame.tabIndex = -1;
        frame.src = target.dataset.panel;
        frame.addEventListener("load", () => {
            const body = frame.contentDocument?.body;
            if (!body) return;
            function reveal() {
                if (!body.innerText.includes(target.dataset.value)) return;
                frame.dataset.ready = "";
                changes.disconnect();
            }
            const changes = new MutationObserver(reveal);
            changes.observe(body, {subtree:true, childList:true, characterData:true});
            reveal();
            setTimeout(() => changes.disconnect(), 45000);
        }, {once:true});
        target.append(frame);
        fitDashboard(target);
    }
}, {rootMargin:"55% 0px"});
document.querySelectorAll(".dashboard-panel").forEach(panel => nearby.observe(panel));

function fitDashboard(panel) {
    const frame = panel.querySelector("iframe");
    if (frame) frame.style.transform = "scale(" + panel.clientWidth / 1000 + ")";
}
const dashboardSizes = new ResizeObserver(entries => {
    for (const entry of entries) fitDashboard(entry.target);
});
document.querySelectorAll(".dashboard-panel").forEach(panel => dashboardSizes.observe(panel));
