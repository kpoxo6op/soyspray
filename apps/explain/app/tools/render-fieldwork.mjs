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
        "jd-discover.webp",
        "jd-prioritise.webp",
        "monitor-gauge.webp",
        "player.js",
        "rack-front-november.jpg",
        "rack-rear-november.jpg",
    ]) {
        cpSync(join(source, name), join(destination, name));
    }
    const pairs = JSON.parse(readFileSync(join(source, "snapshots.json")));
    cpSync(join(source, "snapshots"), join(destination, "snapshots"), {recursive:true});
    const figures = Object.fromEntries(pairs.map(({key, question, states}) => {
        const views = states.map(({phase, image, label, url, caption}) =>
            `<div class="snapshot"><p class="phase">${phase}</p><img src="snapshots/${escape(image)}" alt="${escape(label)}"><p>${escape(caption)}</p><a href="${escape(url)}" aria-label="Open ${escape(question)} ${phase.toLowerCase()} in Grafana">Open in Grafana</a></div>`
        ).join("");
        return [key, `<figure class="pair ${key}"><figcaption>${escape(question)}</figcaption><div class="views">${views}</div></figure>`];
    }));
    const inlineDashboards = Object.fromEntries(pairs.map(({key, question, states}) => {
        const views = states.map(({phase, uid, image, label, caption}) => {
            const panel = "/fieldwork/grafana/d/" + encodeURIComponent(uid) + "/report?theme=dark";
            return `<div class="dashboard-period"><h4>${escape(phase)}<span class="phone-reading"> · ${escape(label)}</span></h4><figure class="dashboard-capture"><div class="dashboard-panel" data-panel="${escape(panel)}" data-value="${escape(label)}" data-title="${escape(phase + " · " + question)}"><img src="snapshots/${escape(image)}" alt="${escape(phase + " · " + question + " · " + label)}"></div><figcaption>${escape(caption)}</figcaption></figure><a href="${escape(panel)}">Open in Grafana</a></div>`;
        }).join("");
        return [key, `<figure class="dashboard-pair"><figcaption>${escape(question)}</figcaption>${views}</figure>`];
    }));
    // Package the same measurements, figures and commands used in the reader.
    const tmp = mkdtempSync(join(tmpdir(), "fieldwork-"));
    try {
        const kit = join(tmp, "soyspray-fieldwork");
        cpSync(join(source, "kit"), kit, { recursive: true });
        cpSync(join(source, "snapshots"), join(kit, "snapshots"), {recursive:true});
        for (const image of ["rack-front-november.jpg", "rack-rear-november.jpg"])
            cpSync(join(source, image), join(kit, image));
        const intro =
            "# Soyspray in the terminal\n\nRun the Bash commands in this folder. Start with `./practice reset`. The replay uses Python 3 and the saved measurements. The live steps use kubectl, jq and your checkout at ~/code/soyspray. The dashboard exports read the saved December checks and your Grafana Prometheus datasource (UID prometheus).\n";
        const sections = scenes.map((s) =>
            [
                "## " + s.section + " · " + s.title,
                s.body,
                s.id === "start" && "![The three mini PCs](rack-front-november.jpg)\n\n![Rear cabling](rack-rear-november.jpg)\n\nSoyspray, November 2026.",
                s.command && "```bash\n" + s.command + "\n```",
                s.output && "```text\n" + s.output + "\n```",
                s.pair && pairs.find(group => group.key === s.pair)?.states.map(state => `**${state.phase}**\n\n![${state.label}](snapshots/${state.image})\n\n${state.caption}\n\n[Open in Grafana](${state.url})`).join("\n\n"),
                s.details,
                s.link && "[" + s.link[0] + "](" + s.link[1] + ")",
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
        const photo = s.id === "start" ? '<img class="rack-photo" src="rack-front-november.jpg" alt="Front of the printed rack"><img class="rack-photo" src="rack-rear-november.jpg" alt="Cabling behind the rack">' : "";
        return `<section id="${s.id}"><p class="caption">${escape(s.section)}</p><h2>${escape(s.title)}</h2><p>${escape(s.body)}</p>${photo}
        ${s.command ? `<p class="caption">Run</p><pre><code>${escape(s.command)}</code></pre><p class="caption">${s.id === "trial" || s.command.includes("./practice oc") ? "Simulated output" : "Sample output"}</p><pre>${escape(s.output)}</pre>` : ""}
        ${figures[s.pair] || ""}
        ${s.details ? `<p>${escape(s.details)}</p>` : ""}${s.link ? `<p><a href="${escape(s.link[1])}">${escape(s.link[0])}</a></p>` : ""}</section>`;
    }).join("\n");
    writeFileSync(join(destination, "guide.html"), `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Soyspray in the terminal · Explain</title><link rel="stylesheet" href="style.css"></head><body class="terminal-guide"><header><a href="./">Soyspray field notes</a></header><main><h1>Soyspray in the terminal</h1><p>Download the practice files and open a terminal. Start with the saved December readings. The steps marked live use your cluster connection.</p><p><a href="fieldwork.tar.gz" download>Download the practice files</a></p><pre>cd ~/Downloads
tar -xzf fieldwork.tar.gz
cd soyspray-fieldwork
./practice reset</pre><details><summary>Contents</summary><nav><ol>${[...new Set(scenes.map(s => s.section))].map(phase => `<li>${escape(phase)}<ol>${scenes.filter(s => s.section === phase).map(s => `<li><a href="#${s.id}">${escape(s.title)}</a></li>`).join("")}</ol></li>`).join("")}</ol></nav></details>${guideSections}</main></body></html>`);
    const story = JSON.parse(readFileSync(join(source, "story.json")));
    const findings = JSON.parse(readFileSync(join(source, "terminal-findings.json")));
    const illustrations = {
        discovery: ["jd-discover.webp","Three service records have an empty owner field."],
        decisions: ["jd-prioritise.webp","Boris puts storage for logins ahead of CPU tuning for Memes."],
        security: ["monitor-gauge.webp","A pressure gauge sits outside a locked valve enclosure. Anyone can read the pressure while the valve stays locked."]
    };
    const chapters = [{id: "brief", title: "TL;DR"}, ...story.filter(s => s.phaseTitle).map(s => ({id: s.id, title: s.phaseTitle}))];
    const readingMap = '<nav class="reading-map" aria-label="Report sections">' + chapters.map(({id,title}) =>
        `<a href="#${id}" aria-label="${escape(title)}"${id === "brief" ? ' aria-current="location"' : ""}><span>${escape(title.split(" ")[0])}</span></a>`
    ).join("") + '</nav>';
    const contents = '<nav aria-label="Contents"><h2>Contents</h2><ol>' + story.filter(s => s.phaseTitle).map(s => `<li><a href="#${s.id}">${escape(s.phaseTitle)}</a></li>`).join("") + '</ol></nav>';
    const metric = {capacity:"cpu",usage:"usage",disk:"disk",security:"policy",owner:"owner"};
    const definitions = entries => entries.map(([label, text]) => `<div><dt>${escape(label)}</dt><dd>${escape(text)}</dd></div>`).join("");
    const report = story.map(({id,title,body,after,summary,steps,role,phaseTitle}, i) => {
        const tag = i === 0 ? "h1" : "h3";
        const picture = illustrations[id];
        const illustration = picture ? `<img class="engraving" src="${picture[0]}" alt="${escape(picture[1])}">` : "";
        const terminal = (findings[id] || []).map(({title, rows, caption}) =>
            `<figure class="terminal-finding"><h4>${escape(title)}</h4><pre>${rows.map(({command,output}) =>
                `<code>$ ${escape(command)}</code>\n<samp>${escape(output)}</samp>`).join("\n\n")}</pre><figcaption>${escape(caption)}</figcaption></figure>`
        ).join("");
        const photos = id === "brief" ? '<figure class="photos"><img src="rack-front-november.jpg" alt="Front of the three mini PCs in the printed rack"><img src="rack-rear-november.jpg" alt="Power and network cables at the rear"></figure>' : "";
        return `<section id="${id}">${role ? `<p class="role">${escape(role)}</p>` : ""}${phaseTitle ? `<h2>${escape(phaseTitle)}</h2>` : ""}<${tag}>${escape(title)}</${tag}>${summary ? `<p class="summary-label">TL;DR</p><dl class="brief">${definitions(summary)}</dl>` : ""}${body ? `<p>${escape(body)}</p>` : ""}${photos}${id === "capacity" ? '<figure class="feed-preview"><div><img src="feed/wells.webp" alt="Three wishing wells captioned Well, well, well"><img src="feed/stovetop.webp" alt="A phone camera turned into a tiny stovetop"></div><figcaption>Memes serves one picture at a time. Two entries from the catalog, replayed in the app.</figcaption></figure>' : ""}${illustration}${terminal}${inlineDashboards[metric[id]] || ""}${steps ? `<dl class="steps">${definitions(steps)}</dl>` : ""}${after ? `<p>${escape(after)}</p>` : ""}${summary ? contents : ""}</section>`;
    }).join("\n");
    writeFileSync(join(destination, "index.html"), `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Inside Soyspray</title><link rel="stylesheet" href="report.css"><script defer src="player.js"></script></head><body>${readingMap}<main>${report}</main></body></html>`);
}
