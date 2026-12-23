// Renders the catalog page from data/guides.json, bundles its script and stylesheet, and stamps both with a
// content revision. `node build.mjs` writes dist/ (the shipped page, with UI SDK) and dist/network/ (the network
// explainer, a 3D guide served from this image); `--plain` writes dist-plain/, the catalog with native controls
// only, for the agent comparison.
import { renderFieldwork } from './tools/render-fieldwork.mjs';
import { build } from 'esbuild';
import { execFileSync } from 'node:child_process';
import { renderShell } from './rsa/interface.js';
import { exhibits } from './four-d/story.js';
import { copyFileSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { renderPage } from './src/page.js';

const here = dirname(fileURLToPath(import.meta.url));
const plain = process.argv.includes('--plain');
const out = resolve(here, plain ? 'dist-plain' : 'dist');
const rev = (file) => createHash('sha256').update(readFileSync(file)).digest('hex').slice(0, 16);
const guides = JSON.parse(readFileSync(resolve(here, 'data/guides.json'), 'utf8'));

rmSync(out, { recursive: true, force: true });
mkdirSync(out, { recursive: true });
await build({
  entryPoints: [resolve(here, plain ? 'src/plain.js' : 'src/main.js')],
  outfile: resolve(out, 'app.js'),
  bundle: true,
  format: 'iife',
  platform: 'browser',
  target: ['es2022', 'safari16'],
  minify: !process.env.EXPLAIN_DEBUG,
  legalComments: 'eof',
  define: { 'process.env.NODE_ENV': '"production"' },
  logLevel: 'warning',
});
for (const prefix of ['', 'en', 'ru']) {
  const folder = resolve(out, prefix);
  mkdirSync(folder, { recursive: true });
  const assets = prefix ? '../' : '';
  const html = renderPage(guides, {
    bridge: !plain, lang: prefix || 'en',
    css: assets + `app.css?v=${rev(resolve(out, 'app.css'))}`,
    js: assets + `app.js?v=${rev(resolve(out, 'app.js'))}`,
  });
  writeFileSync(resolve(folder, 'index.html'), html);
}

for (const guide of plain ? [] : ['network', 'four-d', 'rsa', 'openshift', 'prius', 'posture', 'balloons']) {
  const destination = resolve(out, guide);
  mkdirSync(destination, { recursive: true });
  await build({
    entryPoints: {
      app: resolve(here, guide, 'main.js'),
      ...(guide === 'prius' ? { solar: resolve(here, guide, 'solar.js') } : {}),
    },
    outdir: destination,
    bundle: true,
    loader: { '.txt': 'text', '.mp3': 'dataurl' },
    format: 'iife',
    platform: 'browser',
    target: ['es2020', 'safari15'],
    minify: !process.env.EXPLAIN_DEBUG,
    legalComments: 'eof',
    logLevel: 'warning',
  });
  const assets = ['app.js', 'app.css'];
  if (guide === 'prius') {
    const solar = readFileSync(resolve(here, 'prius/solar.html'), 'utf8')
      .replace(/"solar\.(js|css)"/g, (_, ext) => `"solar.${ext}?v=${rev(resolve(destination, 'solar.' + ext))}"`);
    writeFileSync(resolve(destination, 'solar.html'), solar);
    const kit = resolve(here, 'prius/kit');
    const files = ['README.md', 'project.properties', 'prius.yaml', 'card.yaml', 'secrets.example.yaml', 'telemetry.h'];
    execFileSync('tar', ['-czf', resolve(destination, 'monitor.tar.gz'), '--mtime=@0', '--owner=0', '--group=0',
      '--transform=s,^sensors.cpp$,src/main.cpp,', '--transform=s,^telemetry.h$,src/telemetry.h,',
      '-C', resolve(kit, 'monitor'), 'sensors.cpp', ...files]);
    for (const name of ['dock.scad', 'dock.stl', 'cool.cpp']) {
      copyFileSync(resolve(here, 'prius/kit', name), resolve(destination, name));
    }
  }
  if (guide === 'rsa') copyFileSync(resolve(here, 'rsa/A'), resolve(destination, 'A'));
  if (guide === 'network') {
    copyFileSync(resolve(here, 'network/network.svg'), resolve(destination, 'network.svg'));
    assets.push('network.svg');
  }
  if (guide === 'four-d') {
    // Remux once so native playback crosses chapters without decoder restarts.
    const sources = resolve(here, 'four-d/films');
    const list = exhibits.map(e => "file 'file:" + e.id + ".mp4'").join('\n');
    const metadataPath = resolve(destination, 'chapters.ffmeta');
    let seconds = 0;
    const chapters = exhibits.map(e => {
      const start = seconds;
      seconds += e.length;
      return `[CHAPTER]\nTIMEBASE=1/1\nSTART=${start}\nEND=${seconds}\ntitle=${e.title}`;
    });
    writeFileSync(metadataPath, [';FFMETADATA1', ...chapters].join('\n')+'\n');
    try {
      execFileSync('ffmpeg', ['-hide_banner', '-loglevel', 'error', '-y',
        '-f', 'concat', '-safe', '0', '-protocol_whitelist', 'file,pipe', '-i', 'pipe:0',
        '-f', 'ffmetadata', '-i', metadataPath, '-map', '0:v:0', '-map_chapters', '1',
        '-c', 'copy', '-movflags', '+faststart', resolve(destination, 'flight.mp4')],
        { cwd: sources, input: list+'\n' });
    } finally {
      rmSync(metadataPath);
    }
    assets.push('flight.mp4');
  }
  let page = readFileSync(resolve(here, guide, 'index.html'), 'utf8');
  for (const asset of assets) page = page.replace(`"${asset}"`, `"${asset}?v=${rev(resolve(destination, asset))}"`);
  writeFileSync(resolve(destination, 'index.html'), guide === 'rsa' ? renderShell(page, 'ru') : page);
  if (guide === 'rsa') {
    for (const lang of ['en', 'ru']) {
      const folder = resolve(out, lang, 'rsa');
      mkdirSync(folder, { recursive: true });
      const localized = renderShell(page, lang).replaceAll('"app.', '"/rsa/app.');
      writeFileSync(resolve(folder, 'index.html'), localized);
    }
  }
}
if (!plain) renderFieldwork(resolve(here, 'fieldwork'), resolve(out, 'fieldwork'));
console.log('built', out);
