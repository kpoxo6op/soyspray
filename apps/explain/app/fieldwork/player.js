const allPages = [...document.querySelectorAll("article")];
const interview = new URLSearchParams(location.search).get("interview") === "1";
const shortRoute = ["start", "maintenance", "owner", "change", "capacity", "security", "proposal", "close"];
const pages = interview ? allPages.filter(page => shortRoute.includes(page.id)) : allPages;
if (interview) {
    document.documentElement.classList.add("interview");
    allPages.forEach(page => { if (!pages.includes(page)) page.hidden = true; });
    pages.forEach((page, i) => page.querySelector(".count").textContent = (i + 1) + " of " + pages.length);
    document.querySelectorAll("#contents li").forEach(li => {
        const i = pages.findIndex(page => "#" + page.id === li.querySelector("a").hash);
        if (i === -1) li.hidden = true;
        else li.querySelector("a").textContent = (i + 1) + ". " + pages[i].querySelector("h1").textContent;
    });
}
const el = (id) => document.getElementById(id);
let index = 0;
let playing = false;
let timer;
function schedule() {
    clearTimeout(timer);
    if (playing)
        timer = setTimeout(
            () => move(1),
            pages[index].classList.contains("with-image") ? 32000 : 24000,
        );
}
function playback(on) {
    playing = on && index < pages.length - 1;
    el("play").textContent = playing ? "Pause tour" : "Play tour";
    el("play").setAttribute("aria-pressed", String(playing));
    schedule();
}
function show() {
    const target = pages.findIndex((p) => "#" + p.id === location.hash);
    index = Math.max(0, target);
    pages.forEach((page, i) => {
        page.hidden = i !== index;
        if (page.hidden)
            page.querySelectorAll("details").forEach((d) => (d.open = false));
    });
    el("contents").open = false;
    el("back").disabled = index === 0;
    el("next").textContent =
        index === pages.length - 1 ? "Start again ↺" : "Next →";
    el("play").disabled = index === pages.length - 1;
    playback(playing);
    window.scrollTo(0, 0);
}
function move(by) {
    const next = Math.min(pages.length - 1, Math.max(0, index + by));
    if (next !== index) location.hash = pages[next].id;
}
document.documentElement.classList.add("js");
el("back").onclick = () => {
    playback(false);
    move(-1);
};
el("next").onclick = () => {
    playback(false);
    if (index === pages.length - 1) location.hash = pages[0].id;
    else move(1);
};
el("play").onclick = () => playback(!playing);
document.addEventListener("keydown", (e) => {
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
        e.preventDefault();
        playback(false);
        move(e.key === "ArrowRight" ? 1 : -1);
    }
    if (
        (e.key === " " || e.key === "Enter" || e.key === "MediaPlayPause") &&
        !e.target.closest("button,summary,a")
    ) {
        e.preventDefault();
        playback(!playing);
    }
    if (e.key === "Escape") {
        document
            .querySelectorAll("details[open]")
            .forEach((d) => (d.open = false));
        playback(false);
    }
});
document.querySelectorAll("details").forEach((d) =>
    d.addEventListener("toggle", () => {
        if (d.open) playback(false);
    }),
);
document.querySelectorAll(".copy").forEach(
    (button) =>
        (button.onclick = async () => {
            try {
                await navigator.clipboard.writeText(
                    button.nextElementSibling.innerText,
                );
                button.textContent = "Copied";
            } catch {
                button.textContent = "Select the command below";
            }
        }),
);
document.addEventListener("visibilitychange", () => {
    if (document.hidden) playback(false);
});
window.addEventListener("hashchange", show);
show();
if (
    new URLSearchParams(location.search).get("tour") === "1" &&
    !matchMedia("(prefers-reduced-motion: reduce)").matches
)
    playback(true);
