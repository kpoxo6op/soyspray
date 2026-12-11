// Keep manual reading and unattended TV playback on the same page.
const autoplay = new URLSearchParams(location.search).get("tour") === "1";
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
