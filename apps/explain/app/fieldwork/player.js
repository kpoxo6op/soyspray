// Keep manual reading and unattended TV playback on the same page.
const autoplay = new URLSearchParams(location.search).get("tour") !== "0" && !location.hash;
let playing = false;
let position = window.scrollY;
let previous = 0;
let frame;
function tick(time) {
    if (!playing) return;
    if (previous) position += Math.min(time - previous, 100) * innerHeight / 45000;
    previous = time;
    window.scrollTo(0, Math.floor(position));
    if (innerHeight + window.scrollY >= document.documentElement.scrollHeight - 1) {
        stop();
        return;
    }
    frame = requestAnimationFrame(tick);
}
function stop() {
    playing = false;
    cancelAnimationFrame(frame);
}
function play() {
    stop();
    position = window.scrollY;
    previous = 0;
    playing = true;
    frame = requestAnimationFrame(tick);
}
document.addEventListener("keydown", event => {
    if (event.target.closest("a") || event.repeat) return;
    if (["Enter", " ", "MediaPlayPause"].includes(event.key)) {
        event.preventDefault();
        if (playing) stop(); else play();
    } else stop();
});
for (const event of ["wheel", "touchstart", "pointerdown"]) {
    window.addEventListener(event, stop, {passive:true});
}
document.addEventListener("visibilitychange", () => { if (document.hidden) stop(); });
if (autoplay && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
    window.addEventListener("load", play, {once:true});
}

// A TV only needs the Grafana instances near its current reading position.
const nearby = new IntersectionObserver(entries => {
    for (const {target, isIntersecting} of entries) {
        const existing = target.querySelector("iframe");
        if (!isIntersecting) {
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

const readingMap = document.querySelector(".reading-map");
const chapters = Array.from(readingMap.querySelectorAll("a"), link => ({
    link,
    section: document.querySelector(link.hash)
}));
let currentChapter = chapters[0];
function markChapter() {
    const readingLine = innerHeight * 0.32;
    let current = chapters[0];
    for (const chapter of chapters) {
        if (chapter.section.getBoundingClientRect().top > readingLine) break;
        current = chapter;
    }
    if (current !== currentChapter) {
        currentChapter.link.removeAttribute("aria-current");
        current.link.setAttribute("aria-current", "location");
        currentChapter = current;
    }
}
readingMap.addEventListener("click", stop);
window.addEventListener("scroll", markChapter, {passive: true});
window.addEventListener("resize", markChapter);
new ResizeObserver(markChapter).observe(document.querySelector("main"));
markChapter();

function fitDashboard(panel) {
    const frame = panel.querySelector("iframe");
    if (frame) frame.style.transform = "scale(" + panel.clientWidth / 1000 + ")";
}
const dashboardSizes = new ResizeObserver(entries => {
    for (const entry of entries) fitDashboard(entry.target);
});
document.querySelectorAll(".dashboard-panel").forEach(panel => dashboardSizes.observe(panel));
