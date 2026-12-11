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
        "report.css",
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
    const story = JSON.parse(readFileSync(join(source, "story.json")));
    const history = JSON.parse(readFileSync(join(source, "kit/evidence/capacity-history.json"))).points;
    const before = history[0].cores * 1000;
    const after = history.find(row => row.at.startsWith("2026-12-05T12")).cores * 1000;
    const bar = (name, value) => `<div class="bar-row"><span>${name}</span><strong style="width:${value / before * 100}%">${value}</strong></div>`;
    const figures = {
        start: '<figure class="photos"><img src="rack-december.jpg" alt="Three mini PCs stacked in the yellow rack"><img src="rack-rear.jpg" alt="Power and network cables behind the rack"></figure>',
        capacity: `<figure class="chart"><figcaption>CPU reserved for Memes, in millicores</figcaption>${bar("Before", before)}${bar("After", after)}</figure>`,
        security: '<figure class="chart"><figcaption>Monitor configuration missing the safeguard</figcaption><div class="policy-row"><span>Before</span><strong>Accepted</strong></div><div class="policy-row"><span>After</span><strong>Blocked</strong></div></figure>'
    };
    const dashboards = {capacity:"capacity-review/capacity-and-service-health", security:"security-review/security-progress"};
    const report = story.map(({id,title,body,after}, i) => {
        const tag = i === 0 ? "h1" : "h2";
        return `<section id="${id}"><${tag}>${escape(title)}</${tag}><p>${escape(body)}</p>${figures[id] || ""}${after ? `<p>${escape(after)}</p>` : ""}${dashboards[id] ? `<a href="https://grafana.soyspray.vip/d/${dashboards[id]}?kiosk&amp;theme=light">Open in Grafana</a>` : ""}</section>`;
    }).join("\n");
    writeFileSync(join(destination, "index.html"), `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Inside Soyspray</title><link rel="stylesheet" href="report.css"><script defer src="player.js"></script></head><body><main>${report}</main></body></html>`);
}
