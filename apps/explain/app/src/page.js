import { catalogEdition } from './catalog-edition.js';
import { catalogLabels, chapterCount, progress } from './catalog-labels.js';
// The catalog page as HTML, rendered at build time from data/guides.json so the chapters show before any script
// runs. `bridge: true` uses UI SDK elements; `bridge: false` renders the same page with native controls only,
// which the agent comparison in tools/agent-bench uses as its baseline.

const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
export const minutes = (s) => `${Math.max(1, Math.round(s / 60))} min`;
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`;

export function chapterHref(guide, c) {
  return guide.link === 'id' ? `${guide.path}#${c.id}` : `${guide.path}#t=${c.start}`;
}

function guideBlock(g, bridge, lang, labels) {
  const total = g.chapters.reduce((t, c) => t + (c.length || 0), 0);
  const n = g.chapters.length;
  const meter = bridge
    ? `<ui-meter value="0" min="0" max="${n}" data-meter="${g.slug}"><ui-meter-label>${labels.completed} · ${esc(g.title)}</ui-meter-label><ui-meter-value></ui-meter-value><ui-meter-track><ui-meter-indicator></ui-meter-indicator></ui-meter-track></ui-meter>`
    : `<label class="meter">${labels.completed} · ${esc(g.title)} <meter value="0" min="0" max="${n}" data-meter="${g.slug}"></meter> <output data-meter-text="${g.slug}">${progress(0, n, lang)}</output></label>`;
  const open = `<a class="open" href="${g.path}">${labels.open} · ${esc(g.title)}</a>`;
  return `<article class="guide" data-guide="${g.slug}">
  <h2>${esc(g.title)}</h2>
  <p>${esc(g.summary)}</p>
  <p class="meta">${chapterCount(n, lang)} · ${g.pacing === 'manual' ? labels.self : Math.max(1, Math.round(total / 60)) + ' ' + labels.minutes}</p>
  ${meter}
  ${bridge ? `<ui-button>${open}</ui-button>` : open}
</article>`;
}

function chapterRow(g, c, bridge, lang, labels) {
  const href = chapterHref(g, c);
  const body = `<a href="${href}"><span class="t">${esc(c.title)}</span>${c.length == null ? '' : '<span class="d">' + clock(c.length) + '</span>'}</a>${c.goal ? `<p class="goal">${esc(c.goal)}</p>` : ''}`;
  const words = `${g.title} ${c.section} ${c.title} ${c.goal || ''} ${c.id}`.toLowerCase();
  if (bridge) {
    return `<li data-guide="${g.slug}" data-id="${c.id}" data-words="${esc(words)}"><soy-chapter href="${href}" aria-label="${esc(c.title)}">${body}<soy-chapter-done><button type="button" aria-pressed="false">${labels.done}</button></soy-chapter-done></soy-chapter></li>`;
  }
  return `<li data-guide="${g.slug}" data-id="${c.id}" data-words="${esc(words)}"><div class="chapter" role="group" aria-label="${esc(c.title)}">${body}<button type="button" class="done" aria-pressed="false" aria-label="${labels.done}: ${esc(c.title)}">${labels.done}</button></div></li>`;
}

function chapterList(g, bridge, lang, labels) {
  const sections = [];
  for (const c of g.chapters) {
    if (!sections.length || sections.at(-1).title !== c.section) sections.push({ title: c.section, chapters: [] });
    sections.at(-1).chapters.push(c);
  }
  return `<section class="list" data-guide="${g.slug}" aria-label="${labels.chapterList} · ${esc(g.title)}">
  <h3>${esc(g.title)}</h3>
  ${sections.map((s) => `<h4>${esc(s.title)}</h4><ol>${s.chapters.map((c) => chapterRow(g, c, bridge, lang, labels)).join('')}</ol>`).join('\n  ')}
</section>`;
}

function controls(guides, bridge, lang, labels) {
  const options = [{ value: 'all', label: labels.all }, ...guides.map((g) => ({ value: g.slug, label: labels.short[g.slug] ?? g.title }))];
  if (bridge) {
    return `<div class="controls">
  <ui-field class="search"><ui-field-label>${labels.find}</ui-field-label><ui-input-group><ui-input><input type="search" placeholder="${labels.example}" autocomplete="off" spellcheck="false"></ui-input><ui-input-clear><button type="button" aria-label="${labels.clear}">×</button></ui-input-clear></ui-input-group></ui-field>
  <ui-segmented-control aria-label="${labels.guide}" default-value="all"><ui-segmented-control-indicator></ui-segmented-control-indicator>${options.map((o) => `<ui-segmented-control-item value="${o.value}">${esc(o.label)}</ui-segmented-control-item>`).join('')}</ui-segmented-control>
  <label class="toggle">${labels.hide} <ui-switch><ui-switch-thumb></ui-switch-thumb></ui-switch></label>
</div>`;
  }
  return `<div class="controls">
  <label class="search"><span>${labels.find}</span><input type="search" placeholder="${labels.example}" autocomplete="off" spellcheck="false"></label>
  <fieldset class="segments"><legend class="sr">${labels.guide}</legend>${options.map((o) => `<label><input type="radio" name="guide" value="${o.value}"${o.value === 'all' ? ' checked' : ''}><span>${esc(o.label)}</span></label>`).join('')}</fieldset>
  <label class="toggle">${labels.hide} <input type="checkbox" role="switch" name="hide-done"></label>
</div>`;
}

export function renderPage(guides, { bridge, css, js, lang = 'en' }) {
  guides = catalogEdition(guides, lang);
  const labels = catalogLabels[lang];
  const other = lang === 'ru' ? 'en' : 'ru';
  const count = guides.reduce((t, g) => t + g.chapters.length, 0);
  return `<!doctype html>
<html lang="${lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="color-scheme" content="dark">
<meta name="theme-color" content="#100e0c">
<meta name="robots" content="noindex">
<title>${labels.title}</title>
<link rel="icon" href="data:,">
<link rel="stylesheet" href="${css}">
</head>
<body>
<main id="app" class="${bridge ? 'bridge' : 'plain'}">
<header class="top">
  <div class="catalog-heading"><h1>${labels.title}</h1><a class="language" id="language" href="/${other}/" lang="${other}" hreflang="${other}" aria-label="${other === 'ru' ? 'Читать по-русски' : 'Read in English'}">${other.toUpperCase()}</a></div>
  <p class="lede">${labels.lede}</p>
</header>
<section class="guides" aria-label="${labels.guides}">
${guides.map((g) => guideBlock(g, bridge, lang, labels)).join('\n')}
</section>
<section class="finder" aria-labelledby="chapters-h">
<h2 id="chapters-h">${labels.chapterList}</h2>
${controls(guides, bridge, lang, labels)}
<p class="count" aria-live="polite" data-count>${chapterCount(count, lang)}</p>
${guides.map((g) => chapterList(g, bridge, lang, labels)).join('\n')}
<p class="empty" data-empty hidden>${labels.empty}</p>
</section>
</main>
<script src="${js}"></script>
</body>
</html>
`;
}
