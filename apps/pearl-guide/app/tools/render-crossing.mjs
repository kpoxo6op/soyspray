// Render the same chapter poses that the interactive player scrubs. Serve dist locally first.
// PLAYWRIGHT_PATH=/path/to/playwright CHROME=/usr/bin/google-chrome node tools/render-crossing.mjs http://localhost:4173/soldering/ [chapter ...]
import { createRequire } from 'node:module';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { resolve } from 'node:path';
import { rename, rm } from 'node:fs/promises';
import { build } from 'esbuild';

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_PATH || 'playwright');
const [url, ...selected] = process.argv.slice(2);
if (!url) throw new Error('Supply the served soldering page URL');
const browser = await chromium.launch({
    executablePath: process.env.CHROME,
    args: ['--enable-gpu', '--use-angle=gl', '--ignore-gpu-blocklist', '--disable-accelerated-video-decode'],
});
try {
    const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
    const bundle = await build({
        entryPoints: ['tools/render-crossing-frame.js'],
        bundle: true,
        write: false,
        format: 'iife',
        define: {
            __PEARL_BUNDLED__: 'true',
            __PEARL_ASSETS__: JSON.stringify({ bench: 'data/bench.glb' }),
            'import.meta.url': 'document.baseURI',
        },
    });
    await page.route('**/render-crossing.html', (route) =>
        route.fulfill({
            contentType: 'text/html',
            body: '<style>*{margin:0}#stage{width:1920px;height:1080px}</style><div id="stage"></div><div id="labels"></div>',
        }),
    );
    await page.goto(new URL('render-crossing.html', url).href);
    await page.addScriptTag({ content: bundle.outputFiles[0].text });
    const chapters = await page.evaluate(() => window.prepareCrossing());
    let ff;
    await page.exposeFunction('encodedBytes', async (data) => {
        if (!ff.stdin.write(Buffer.from(data, 'base64'))) await once(ff.stdin, 'drain');
    });
    for (const id of chapters.filter((id) => !selected.length || selected.includes(id))) {
        const path = resolve('films', 'crossing-' + id + '.mp4'),
            temp = path + '.tmp.mp4';
        ff = spawn(
            'ffmpeg',
            [
                '-hide_banner',
                '-loglevel',
                'error',
                '-y',
                '-r',
                '24',
                '-f',
                'h264',
                '-i',
                'pipe:0',
                '-c:v',
                'copy',
                '-movflags',
                '+faststart',
                temp,
            ],
            { stdio: ['pipe', 'inherit', 'inherit'] },
        );
        const finished = once(ff, 'exit');
        try {
            await page.evaluate((id) => window.encodeCrossing(id), id);
            ff.stdin.end();
            const [code] = await finished;
            if (code !== 0) throw new Error('ffmpeg exited ' + code);
            await rename(temp, path);
            console.log('Rendered', id);
        } catch (error) {
            ff.kill();
            await rm(temp, { force: true });
            throw error;
        }
    }
} finally {
    await browser.close();
}
