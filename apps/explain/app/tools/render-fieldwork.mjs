import { cpSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { execFileSync } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";

const escape = (value) =>
    String(value)
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;");
export function renderFieldwork(source, destination) {
    const scenes = JSON.parse(readFileSync(join(source, "scenes.json")));
    mkdirSync(destination, { recursive: true });
    for (const name of [
        "literata.woff2",
        "OFL.txt",
        "style.css",
        "player.js",
        "capacity.png",
        "security.png",
        "rack-december.jpg",
        "rack-rear.jpg",
    ]) {
        cpSync(join(source, name), join(destination, name));
    }
    // Package the same measurements, figures and commands used in the reader.
    const tmp = mkdtempSync(join(tmpdir(), "fieldwork-"));
    try {
        const kit = join(tmp, "soyspray-fieldwork");
        cpSync(join(source, "kit"), kit, { recursive: true });
        for (const image of ["capacity.png", "security.png", "rack-december.jpg", "rack-rear.jpg"])
            cpSync(join(source, image), join(kit, image));
        const intro =
            "# Soyspray in the terminal\n\nRun the Bash commands in this folder. Start with `./practice reset`. The replay uses Python 3 and the saved measurements. The live steps use kubectl, jq and your checkout at ~/code/soyspray. The dashboard exports read the saved December checks and your Grafana Prometheus datasource (UID prometheus).\n";
        const sections = scenes.map((s) =>
            [
                "## " + s.section + " · " + s.title,
                s.body,
                s.id === "start" && "![The three mini PCs](rack-december.jpg)\n\n![Rear cabling](rack-rear.jpg)\n\nSoyspray, December 2024.",
                s.command && "```bash\n" + s.command + "\n```",
                s.output && "```text\n" + s.output + "\n```",
                s.image && "![Grafana dashboard](" + s.image + ")",
                s.image && "[Open in Grafana](https://grafana.soyspray.vip/d/" + (s.id === "capacity" ? "capacity-review/capacity-and-service-health" : "security-review/security-progress") + "?kiosk&theme=light)",
                s.details,
                s.link && "[" + s.link[0] + "](" + s.link[1] + ")",
                "> " + s.talk,
            ]
                .filter(Boolean)
                .join("\n\n"),
        );
        writeFileSync(
            join(kit, "Guide.md"),
            [intro, ...sections].join("\n\n") + "\n",
        );
        execFileSync("tar", [
            "-czf",
            join(destination, "fieldwork.tar.gz"),
            "-C",
            tmp,
            "soyspray-fieldwork",
        ]);
    } finally {
        rmSync(tmp, { recursive: true, force: true });
    }
    const guideSections = scenes.map((s) => {
        const photo = s.id === "start" ? '<img class="rack-photo" src="rack-december.jpg" alt="Front of the printed rack"><img class="rack-photo" src="rack-rear.jpg" alt="Cabling behind the rack">' : "";
        const dashboard = s.id === "capacity" ? "capacity-review/capacity-and-service-health" : "security-review/security-progress";
        return `<section id="${s.id}"><p class="caption">${escape(s.section)}</p><h2>${escape(s.title)}</h2><p>${escape(s.body)}</p>${photo}
        ${s.command ? `<p class="caption">Run</p><pre><code>${escape(s.command)}</code></pre><p class="caption">${s.id === "trial" || s.command.includes("./practice oc") ? "Simulated output" : "Sample output"}</p><pre>${escape(s.output)}</pre>` : ""}
        ${s.image ? `<a href="${s.image}"><img loading="lazy" src="${s.image}" alt="${escape(s.title)}"></a><p><a href="https://grafana.soyspray.vip/d/${dashboard}?kiosk&amp;theme=light">Open in Grafana</a></p>` : ""}
        ${s.details ? `<p>${escape(s.details)}</p>` : ""}${s.link ? `<p><a href="${escape(s.link[1])}">${escape(s.link[0])}</a></p>` : ""}</section>`;
    }).join("\n");
    writeFileSync(join(destination, "guide.html"), `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Soyspray in the terminal · Explain</title><link rel="stylesheet" href="style.css"></head><body class="terminal-guide"><header><a href="./">Soyspray field notes</a></header><main><h1>Soyspray in the terminal</h1><p>Download the practice files and open a terminal. Start with the saved December readings. The steps marked live use your cluster connection.</p><p><a href="fieldwork.tar.gz" download>Download the practice files</a></p><pre>cd ~/Downloads
tar -xzf fieldwork.tar.gz
cd soyspray-fieldwork
./practice reset</pre><details><summary>Contents</summary><nav><ol>${scenes.map(s => `<li><a href="#${s.id}">${escape(s.title)}</a></li>`).join("")}</ol></nav></details>${guideSections}</main></body></html>`);
    const readings = JSON.parse(readFileSync(join(source, "kit/evidence/capacity-history.json"))).points;
    const readingOptions = readings.map(({at, cores, copies}) => {
        const label = at.slice(8, 10) + " Dec · " + at.slice(11, 16);
        const reservation = cores === null ? "No CPU sample" : Math.round(cores * 1000) + " millicores reserved";
        const available = copies === null ? "no replica sample" : copies + (copies === 1 ? " available copy" : " available copies");
        return `<option value="${reservation} · ${available}">${label}</option>`;
    }).join("");
    const story = scenes.filter(scene => scene.present);
    const chapters = story
        .map((scene, index) => {
            const {
                id,
                title,
                body,
                section,
                output,
                command,
                details,
                talk,
                image,
                link,
            } = scene;
            const fullImage = image
                ? `<figure><a href="${image}"><img width="1440" height="800" src="${image}" alt="${id === "capacity" ? "Grafana capacity review with reservations of 250 and 100 millicores and the recent placement issue." : "Grafana security review showing which monitor settings Kubernetes accepted before and after the policy change."}"></a><figcaption>Grafana capture · 11 December 2026 · <a href="${image}">Full size</a> · <a href="https://grafana.soyspray.vip/d/${id === "capacity" ? "capacity-review/capacity-and-service-health" : "security-review/security-progress"}?kiosk&amp;theme=light">Open in Grafana</a></figcaption></figure>`
                : "";
            const result = id === "dated-readings"
                ? `<div class="reading"><label for="reading-date">Reading in Auckland time</label><select id="reading-date">${readingOptions}</select><output for="reading-date" id="reading-value">${Math.round(readings[0].cores * 1000)} millicores reserved · ${readings[0].copies} available copy</output></div>`
                : output
                ? `<div class="result"><p class="caption">${command.includes("./practice oc") || id === "trial" ? "Local simulation" : id === "proposal" ? "Server-side dry run" : "Recorded output"}</p><pre>${escape(scene.excerpt || output)}</pre></div>`
                : "";
            const terminal = command
                ? `<details><summary>Run this step</summary><div class="terminal"><button type="button" class="copy">Copy command</button><pre><code>${escape(command)}</code></pre></div>${scene.excerpt ? `<p class="caption">Full recorded output</p><pre>${escape(output)}</pre>` : ""}</details>`
                : "";
            const first =
                id === "start" ? '<figure class="rack-photos"><div><a href="rack-december.jpg"><img src="rack-december.jpg" alt="Three mini PCs stacked in the yellow printed rack" width="619" height="1100"></a><a href="rack-rear.jpg"><img src="rack-rear.jpg" alt="Rear view of the same rack with its network and power cables" width="619" height="1100"></a></div><figcaption>Soyspray rack · December 2024</figcaption></figure>' : id === "maintenance"
                    ? '<div class="opening-figure"><span>79<span class="unit">mCPU</span></span><p>Scheduling shortfall recorded in the change request</p></div>'
                    : "";
            return `<article id="${id}"${id === "start" ? ' class="cover"' : image ? ' class="with-image"' : ""}><div class="chapter"><p class="phase"><span class="section-name">${id === "start" ? "Soyspray" : escape(section)}</span> · <span class="count">${index + 1} of ${story.length}</span></p><h1>${escape(title)}</h1><p class="body">${escape(body)}</p>${first}${result}${fullImage}</div><div class="practice">${terminal}<details><summary>Speaker notes</summary><blockquote>${escape(talk)}</blockquote>${details ? `<p>${escape(details)}</p>` : ""}${link ? `<p><a href="${escape(link[1])}">${escape(link[0])}</a></p>` : ""}</details></div></article>`;
        })
        .join("\n");
    const toc = story
        .map(
            (s, i) =>
                `<li><a href="#${s.id}">${i + 1}. ${escape(s.title)}</a></li>`,
        )
        .join("");
    writeFileSync(
        join(destination, "index.html"),
        `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="referrer" content="no-referrer"><title>Soyspray field notes · Explain</title><link rel="icon" href="data:,"><link rel="stylesheet" href="style.css"><script defer src="player.js"></script></head><body>
<header><a href="/en/">Explain</a><span>Soyspray field notes</span><details id="contents"><summary>Contents</summary><nav aria-label="Contents"><a href="guide.html">Terminal guide</a><ol>${toc}</ol></nav></details></header>
<main>${chapters}</main>
<footer><div class="controls" aria-label="Playback"><button id="back" type="button">← Back</button><button id="play" type="button">Play tour</button><button id="next" type="button">Next →</button></div><a id="setup" href="guide.html">Terminal guide</a></footer>
</body></html>`,
    );
}
