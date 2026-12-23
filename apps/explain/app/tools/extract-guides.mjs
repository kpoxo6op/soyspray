// Reads the chapter lists of the guides from their own sources and writes data/guides.json, which the catalog
// ships (the crimping explainer is built in the assembly guide's image). Run it after a guide changes its chapters: `node tools/extract-guides.mjs` (in app/), with `npm ci` done
// in apps/pearl-guide/app and apps/assembly-guide/app. `npm test` fails when the file is stale. The network
// explainer lives in this app (network/), so its list is always checked.
import { readFileSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

import { frames } from '../rsa/story.js';
import { course } from '../openshift/course.js';
import { exhibits } from '../four-d/story.js';

const here = dirname(fileURLToPath(import.meta.url));
const apps = resolve(here, '../../..');
const load = (path) => import(pathToFileURL(resolve(apps, path)).href);

export async function extractGuides() {
  const { decodeMeshes } = await load('assembly-guide/app/src/meshes.js');
  const { buildSoyrackTimeline } = await load('assembly-guide/app/src/soyrack/index.js');
  const read = (p) => decodeMeshes(new Uint8Array(readFileSync(resolve(apps, 'assembly-guide/app', p))));
  const rack = buildSoyrackTimeline({ ...read('data/trays.bin'), ...read('data/v3/meshes.bin') });
  let section = '';
  const assembly = rack.chapters.map((c) => {
    if (c.section) section = c.section;
    return { id: c.id, title: c.title, section: section || 'Chapters', start: round(c.start), length: round(c.end - c.start) };
  });

  const { buildCrimpTimeline } = await load('assembly-guide/app/src/crimping/index.js');
  section = '';
  const crimping = buildCrimpTimeline().chapters.map((c) => {
    if (c.section) section = c.section;
    return { id: c.id, title: c.title, section: section || 'Chapters', start: round(c.start), length: round(c.end - c.start) };
  });

  const { buildTimeline } = await load('pearl-guide/app/src/story.js');
  const pearl = buildTimeline().chapters.map((c) => ({
    id: c.id,
    title: c.title,
    section: 'Assembly',
    start: round(c.start),
    length: round(c.end - c.start),
    goal: c.goal,
  }));

  const { GUIDE, buildSolderTimeline } = await load('pearl-guide/app/src/soldering/story.js');

  return [
    {
      slug: 'assembly',
      title: 'Soyrack assembly',
      summary: 'Print and bolt together the PETG rack that holds the three cluster nodes, the switch and the power base.',
      path: '/assembly/',
      store: 'explain.assembly.done',
      link: 'id',
      chapters: assembly,
    },
    {
      slug: 'crimping',
      title: 'Crimping Ethernet leads',
      summary: 'Cut, strip, line up T568B, crimp and test the five short Ethernet leads for the rack with the crimp kit.',
      path: '/crimping/',
      store: 'explain.crimping.done',
      link: 'id',
      chapters: crimping,
    },
    {
      slug: 'pearl',
      title: 'Pearl assembly',
      summary: 'Build the indoor blimp step by step. Check the meter, fit the pod, trace the wiring and measure lift.',
      path: '/pearl/',
      store: 'pearl.stage0.done',
      link: 'id',
      chapters: pearl,
    },
    {
      slug: 'soldering', title: GUIDE.title, summary: GUIDE.summary, path: '/soldering/',
      store: 'explain.soldering.done', link: 'id',
      chapters: buildSolderTimeline().chapters.map((c) => ({
        id: c.id, title: c.title, section: c.section || GUIDE.section,
        start: round(c.start), length: round(c.end - c.start), goal: c.goal,
      })),
    },
    {
      slug: 'rsa', title: 'RSA в HTTPS', summary: 'Путь одного байта от браузера до сервера и обратно. Сертификат, подпись и два ключа канала.',
      path: '/rsa/', store: 'explain.rsa.done', link: 'id', pacing: 'manual',
      chapters: frames.map(({ id, section, title }) => ({ id, section, title })),
    },
    {
      slug: 'prius', title: 'Prius remote start', summary: 'Check starter compatibility, simulate a parked start and build a separate 4G monitor.',
      path: '/prius/', store: 'explain.prius.parked.done', link: 'id', pacing: 'manual',
      chapters: JSON.parse(readFileSync(resolve(here, '../prius/chapters.json'), 'utf8')),
    },
    await networkGuide(),
    {
      slug: 'fieldwork', title: 'Waste, Hygiene and Vulnerability Reduction', summary: 'Reclaim CPU for node maintenance and tighten permissions on a running domain monitor.',
      path: '/fieldwork/', store: 'explain.fieldwork.done', link: 'id', pacing: 'manual',
      chapters: JSON.parse(readFileSync(resolve(here, '../fieldwork/story.json'), 'utf8')).filter(scene => scene.phaseTitle || scene.id === 'brief').map(({id, phase, phaseTitle}) => ({id, title: phaseTitle || 'TL;DR', section: phase || 'Soyspray'})),
    },
    {
      slug: "openshift", title: "OpenShift", summary: "Разбери работу кластера по шагам на одном примере.",
      path: "/openshift/", store: "explain.openshift.done", link: "id", pacing: "manual",
      chapters: course("ru").map(({id,title,section}) => ({id,title,section:section.ru})),
    },
    {
      slug: 'four-d', title: 'Four dimensions', summary: 'Fly through four-dimensional chambers and follow twelve landmarks on a four-axis map.',
      path: '/four-d/', store: 'explain.four-d.done', link: 'id',
      chapters: exhibits.map((e,i) => ({
        id: e.id, title: e.title, section: 'Four-dimensional shapes', goal: e.subtitle,
        start: exhibits.slice(0,i).reduce((seconds, shape) => seconds + shape.length, 0), length: e.length,
      })),
    },
    JSON.parse(readFileSync(resolve(here, '../balloons/guide.json'), 'utf8')),
  ];
}

/** The network explainer's entry, from network/story.js in this app. */
export async function networkGuide() {
  const { buildTimeline } = await import('../network/story.js');
  const chapters = buildTimeline().chapters.map((c) => ({
    id: c.id,
    title: c.title,
    section: c.index < 11 ? 'Your network today' : 'What you could add',
    start: round(c.start),
    length: round(c.end - c.start),
    goal: c.goal,
  }));
  return {
    slug: 'network',
    title: 'Network, explained',
    summary: 'Your home network from zero: addresses, the router, the cluster, Tailscale and firewalls, then subnets and monitoring.',
    path: '/network/',
    store: 'explain.network.done',
    link: 'id',
    chapters,
  };
}

const round = (s) => Math.round(s * 10) / 10;

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  const out = resolve(here, '../data/guides.json');
  writeFileSync(out, JSON.stringify(await extractGuides(), null, 1) + '\n');
  console.log('wrote', out);
}
