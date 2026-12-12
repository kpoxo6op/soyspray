import { cpSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { execFileSync } from 'node:child_process';
import { tmpdir } from 'node:os';

const esc = value => String(value).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const anchor = ([text, url]) => `<a href="${esc(url)}">${esc(text)} ↗</a>`;
const defs = items => `<dl>${items.map(([k,v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join('')}</dl>`;
const img = (src,alt) => `<img src="${src}" alt="${esc(alt)}">`;
const figures = {
    photos: `<figure class="photos"><div>${img('rack-front-november.jpg','Three Lenovo mini PCs in my printed rack')}${img('rack-rear-november.jpg','Network and power cables behind the rack')}</div><figcaption>Each black ThinkCentre is one Kubernetes node. The second photo shows the cables behind the rack.</figcaption></figure>`,
    memes: `<figure class="photos feed"><div>${img('wells.webp','Three wishing wells captioned Well, well, well')}${img('stovetop.webp','A phone camera turned into a tiny stovetop')}</div><figcaption>Two pictures from the Memes catalogue, replayed in the app.</figcaption></figure>`,
    closing: img('maintenance.png','Boris inspecting one computer while the other two stay in the rack')
};
const diagrams = {
    budget: `<figure class="budget diagram"><figcaption>How much CPU could I free?</figcaption>
      <div>Old request <b>250m</b></div><div class="meter"><i></i></div>
      <div>Proposed request <b>100m</b></div><div class="meter split"><i></i><em>150m freed</em></div>
      <div class="equation"><span>150m freed</span> − <span>79m short</span> = <strong>71m spare</strong></div>
      <p>That left 71 millicores to spare on the original figures, assuming the other apps stayed the same.</p></figure>`,
    placement: `<figure class="routing diagram"><figcaption>Where can Memes start? <button type="button">↻ Replay</button></figcaption>
      <svg viewBox="0 0 600 142" aria-hidden="true">
        <path d="M300 41V72 Q300 81 291 81H110 Q100 81 100 91V137 M300 41V137 M300 41V72 Q300 81 309 81H490 Q500 81 500 91V137"/>
        <path class="pulse first" d="M300 41V72 Q300 81 291 81H110 Q100 81 100 91V137"/>
        <path class="pulse other" d="M300 41V137"/>
        <path class="pulse last" d="M300 41V72 Q300 81 309 81H490 Q500 81 500 91V137"/>
        <rect x="221" y="1" width="158" height="46"/><text x="300" y="32">Memes</text>
        ${[100,300,500].map(x => `<g transform="translate(${x} 128)"><circle r="12"/><path d="M-5 -5L5 5 M5 -5L-5 5"/></g>`).join('')}
      </svg><div class="machines">${['Offline','Not allowed','Not allowed'].map((reason,i) => `<div><i></i>node-${i}<b>${reason}</b></div>`).join('')}</div>
      <p class="route-status">Memes can only run on node-0, which is offline.</p></figure>`
};
// These are illustrative records from a fictional report, independent of Grafana.
const records = {
    receipt: [
        ['PR #857','3 checks passed','Merged'],
        ['Deployment','10.0.81','1 of 1 ready'],
        ['Advisory','None supplied','Unverified']
    ],
    handoff: [
        ['Checkmarx SCA','Catalogue library','APP-17'],
        ['RHACS','Same build and advisory','APP-17'],
        ['Dependabot','Update PR · tests pending','APP-17']
    ],
    quality: [
        ['Code smell','Duplicated logic','Maintenance'],
        ['Security hotspot','Context needed','Human review'],
        ['Checkmarx SAST','Source finding','App team']
    ],
    results: [
        ['Platform', 'OpenShift router', 'Important', 'Patch available'],
        ['User Workloads', 'Catalogue app', 'Important', 'Rebuild needed']
    ],
    review: [
        ['Platform', 'Router · fixed build', 'Observed', '0 remaining'],
        ['User Workloads', 'Catalogue app', 'Deferred', '1 until Friday']
    ],
    window: [
        ['Staging', 'Page loaded', 'Passed'],
        ['Production', 'Client change 042', 'Approved'],
        ['Cluster Operators', 'Ready', '34 of 34'],
        ['Nodes', 'Updated', '3 of 3']
    ]
};
function consoleView(key,caption) {
    const sheets = {
        receipt: ['Release record','Soyspray · Captured',['Record','Detail','Result'],'PR #857 · Certificate service'],
        handoff: ['Catalogue · APP-17','Simulation',['Source','Report','Ticket'],'Two reports · One update PR'],
        quality: ['Code review','Simulation',['Type','Example','Next step'],'Three different decisions']
    };
    const update = key==='window';
    const after = key==='review';
    const rows = records[key];
    const sheet = sheets[key];
    const title = sheet ? sheet[0] : update ? 'OpenShift' : 'Advanced Cluster Security';
    const columns = sheet ? sheet[2] : after ? ['Area','Workload','View','This issue'] : ['Area','Workload','Severity','Action'];
    const table = `<table><thead><tr>${columns.map(label=>`<th>${label}</th>`).join('')}</tr></thead>
        <tbody>${rows.map(row=>`<tr>${row.map((v,j)=>`<td data-key="${columns[j]}">${v}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
    const progress = rows.slice(2).map(([name,state,count])=>`<div class="patch-line">
        <div><strong>${name}</strong><span>${count} · ${state}</span></div>
        <div class="track"><i></i></div></div>`).join('');
    const display = sheet ? `<h4>${sheet[3]}</h4>${table}` : update ? `<h4>Cluster Settings</h4>
        <div class="patch-ticket">Staging passed · Production change 042 approved</div>
        <div class="patch-detail">OpenShift 4.20 &nbsp; / &nbsp; Patch update</div>${progress}
        <div class="verdict">✓ Update complete · Router serving pages</div>` :
        `<h4>Vulnerability Management <span>›</span> Results</h4>
        <div class="scope-line">${after?'After the change':'Before the change'} · Two reported issues</div>
        ${table}<div class="verdict">${after?'1 fixed · 1 still outstanding':'2 issues · 2 teams'}</div>`;
    return `<figure class="console-case diagram ${key}">
        <div class="console-head"><strong>${title}</strong><span>${sheet ? sheet[1] : 'Simulation'}</span></div>
        <div class="console-body">${display}</div>
        ${caption?`<figcaption>${esc(caption)}</figcaption>`:''}</figure>`;
}
function terminal({source,rows,caption}) {
    const transcript = rows.map(({command,output,highlight}) => {
        const marked = esc(output).replaceAll(esc(highlight), `<mark>${esc(highlight)}</mark>`);
        return `<div class="line"><code>${esc(command)}</code><samp>${marked}</samp></div>`;
    }).join('');
    return `<figure class="record"><div class="shell"><div class="bar"><span>${esc(source)}</span><button type="button" aria-label="Replay ${esc(source)}">↻ Replay</button></div>${transcript}</div><figcaption>${esc(caption)}</figcaption></figure>`;
}
function dashboards({question,states}) {
    return `<div class="comparison"><h4>${esc(question)}</h4>${states.map(({phase,uid,image,label,caption})=>{
        const url = '/fieldwork/grafana/d/' + encodeURIComponent(uid) + '/report?theme=dark';
        const title = `${phase} · ${question} · ${label}`;
        return `<figure class="reading"><header><span>${phase}</span><strong>${esc(label)}</strong></header>
          <div class="dashboard-panel" data-panel="${url}" data-value="${esc(label)}" data-title="${esc(title)}">${img('snapshots/'+image,title)}</div>
          <figcaption>${esc(caption)} ${anchor(['Open in Grafana',url])}</figcaption></figure>`;
    }).join('')}</div>`;
}
function page(title,css,script,body) {
    return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${title}</title><link rel="preload" href="literata.woff2" as="font" type="font/woff2" crossorigin><link rel="stylesheet" href="${css}"><script defer src="${script}"></script></head><body>${body}</body></html>`;
}
function report([brief,...story],pairs) {
    const chapters = [brief,...story.filter(s=>s.phaseTitle)];
    const map = `<nav class="reading-map" aria-label="Contents"><a href="#intro" aria-current="location"><span>●</span>Intro</a>${chapters.map(({id,phase},i) =>
        `<a href="#${id}"><span>${i ? '0'+i : '–'}</span>${phase || 'TL;DR'}</a>`
    ).join('')}<button id="play" type="button">Ⅱ Pause</button></nav>`;
    const intro = `<section id="intro">
        <header class="mast"><span><i></i>Soyspray</span><span>Kubernetes field notes</span></header>
        <div class="cover"><div><h1>${esc(brief.title)}</h1><p>${esc(brief.body)}</p><p>${esc(brief.purpose)}</p></div>${img('rack.png','One of three mini PCs pulled out for maintenance')}</div>
        </section>
        <section id="brief"><div class="kicker">TL;DR</div><h2>What changed on Soyspray?</h2>
        ${defs(brief.summary)}</section>`;
    return page('Inside Soyspray · A cluster review','report.css','player.js',map+'<main>'+intro+story.map(s=>{
        const {id,phaseTitle,title,body,after,steps,image,diagram,link,pair}=s;
        const heading=phaseTitle?'h2':'h3';
        return `<section id="${id}" ${phaseTitle?'class="chapter"':''}>
          ${phaseTitle?`<div class="kicker">0${chapters.indexOf(s)} <span></span> ${esc(phaseTitle)}</div>`:''}
          ${id==='owner'?'<div class="kicker">Soyspray · Weekly review</div>':''}
          ${id==='patching'?'<div class="kicker">Soyspray · Patch review</div>':''}
          ${id==="triage"?'<div class="kicker">OpenShift · Simulated case</div>':''}
          <${heading}>${esc(title)}</${heading}><p>${esc(body)}</p>
          ${s.screen?consoleView(s.screen,s.caption):''}${figures[image] || ''}${s.rows?terminal(s):''}${after?`<p>${esc(after)}</p>`:''}
          ${diagrams[diagram] || ''}${steps?defs(steps):''}${link?`<footer>${anchor(link)}</footer>`:''}
          ${pair?dashboards(pairs.find(p=>p.key===pair)):''}</section>`;
    }).join('')+'<footer class="end">Soyspray <a href="#intro">Back to the beginning ↑</a></footer></main>');
}

const intro = 'I run a Kubernetes cluster on three mini PCs at home. I needed to shut one down. I freed enough CPU on the other two, but one website still went offline. I’d configured it to run only on the computer I’d just switched off. Now, before maintenance, I check where the app can start and whether it can take its data with it.';
const setup = 'cd ~/Downloads\ntar -xzf fieldwork.tar.gz\ncd soyspray-fieldwork';
function workbook(scenes) {
    const contents = scenes.map(s=>`<li><a href="#${s.id}">${esc(s.title)}</a></li>`).join('');
    const steps = scenes.map((s,i)=>`<section id="${s.id}">
        <small>${i+1} / ${scenes.length} · ${esc(s.section)} · ${esc(s.mode)}</small>
        <h2>${esc(s.title)}</h2><p>${esc(s.body)}</p>
        ${s.screen ? consoleView(s.screen) : `<pre><code>${esc(s.command)}</code></pre>
        <pre class="result">${esc(s.output)}</pre>`}
        <h3>${esc(s.question)}</h3>
        <div class="choice" data-answer="${s.answer}">${s.options.map(option=>`<button>${esc(option)}</button>`).join('')}</div>
        <div class="why" aria-live="polite"><p>${esc(s.details)}</p></div>
        ${s.link?`<p>${anchor(s.link)}</p>`:''}</section>`).join('');
    return page('Practise the Soyspray review','style.css','guide.js',`<main>
      <a href="./?tour=0">← Soyspray</a><h1>Walk through the cluster</h1>
      <p><a href="#patching">Practise patching and the OpenShift handover</a></p>
      <p>Try the short version out loud first.</p><blockquote>${esc(intro)}</blockquote>
      <p>Read the output and pick a next step. To type the commands yourself, <a href="fieldwork.tar.gz" download>download the practice folder</a> and unpack it in a terminal.</p>
      <pre>${setup}</pre><p>Commands beginning with ./ are local scripts in the download. They replay saved data using Python 3.11 or later. Some steps use jq. Live commands read your current kubectl context. Git examples use the checkout in ~/code/soyspray. The OpenShift examples are simulations.</p>
      <details><summary>Jump to an exercise</summary><ol>${contents}</ol></details>${steps}<a href="#start">Start again ↑</a></main>`);
}
function archive(source,destination,scenes,pairs) {
    const tmp = mkdtempSync(join(tmpdir(),'fieldwork-'));
    try {
        const kit = join(tmp,'soyspray-fieldwork');
        cpSync(join(source,'kit'),kit,{recursive:true});
        cpSync(join(source,'snapshots'),join(kit,'snapshots'),{recursive:true});
        const steps = scenes.map(s=>[
            '## '+s.section+' · '+s.title,s.mode+' — '+s.body,
            s.screen ? records[s.screen].map(row=>'- '+row.join(' · ')).join('\n') :
                '```bash\n'+s.command+'\n```\n\n```text\n'+s.output+'\n```',
            s.question,...s.options.map(option=>'- '+option),
            '**'+s.options[s.answer]+'**. '+s.details,
            s.link && '['+s.link[0]+']('+s.link[1]+')'
        ].filter(Boolean).join('\n\n'));
        const images = pairs.flatMap(p=>p.states.map(s=>
            `### ${p.question} · ${s.phase}\n\n![${s.label}](snapshots/${s.image})\n\n${s.caption}\n\n[Open in Grafana](${s.url})`));
        writeFileSync(join(kit,'Guide.md'),['# Walk through Soyspray',intro,
            'Run commands here with Python 3.11+, Bash and jq. The ./ scripts are part of this download. The optional registry lookup needs Renovate. Live steps read the current kubectl context. Git examples assume ~/code/soyspray. OpenShift commands are simulations.',
            ...steps,'## Dashboards',...images].join('\n\n')+'\n');
        execFileSync('tar',['-czf',join(destination,'fieldwork.tar.gz'),'-C',tmp,'soyspray-fieldwork']);
    } finally {
        rmSync(tmp,{recursive:true,force:true});
    }
}
export function renderFieldwork(source,destination) {
    const read = name=>JSON.parse(readFileSync(join(source,name+'.json'),'utf8'));
    const scenes=read('scenes'), pairs=read('snapshots');
    mkdirSync(destination,{recursive:true});
    for(const file of ['literata.woff2','OFL.txt','style.css','guide.js','report.css','player.js','rack.png','maintenance.png','rack-front-november.jpg','rack-rear-november.jpg','wells.webp','stovetop.webp','snapshots']) {
        cpSync(join(source,file),join(destination,file),{recursive:true});
    }
    archive(source,destination,scenes,pairs);
    writeFileSync(join(destination,'guide.html'),workbook(scenes));
    writeFileSync(join(destination,'index.html'),report(read('story'),pairs));
}
