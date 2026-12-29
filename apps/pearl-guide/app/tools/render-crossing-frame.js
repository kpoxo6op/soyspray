// Browser half of the offline TV encoder. Captions stay in the player for legibility at any screen size.
import { DefaultLoadingManager, Color } from 'three';
import { Stage } from '../src/stage.js';
import { loadAssets } from '../src/assets.js';
import { makeDirector } from '../src/director.js';
import { buildScene, buildSolderTimeline } from '../src/soldering/index.js';

window.prepareCrossing = async () => {
    const stage = new Stage({
        container: document.querySelector('#stage'),
        labelLayer: document.querySelector('#labels'),
    });
    const assets = await loadAssets();
    const textures = new Promise((resolve) => {
        DefaultLoadingManager.onLoad = resolve;
    });
    const scene = buildScene(stage, assets);
    await textures;
    stage.scene.background = new Color(0x211e1a);
    stage.setInsets(65, 155);
    const timeline = buildSolderTimeline(),
        direct = makeDirector(stage, scene, timeline);
    const canvas = document.createElement('canvas');
    canvas.width = 1920;
    canvas.height = 1080;
    const ctx = canvas.getContext('2d', { alpha: false });
    window.encodeCrossing = async (id) => {
        const chapter = timeline.chapters.find((c) => c.id === id);
        let packets = [],
            failure;
        const encoder = new VideoEncoder({
            output: (chunk) => {
                const bytes = new Uint8Array(chunk.byteLength);
                chunk.copyTo(bytes);
                packets.push(bytes);
            },
            error: (err) => {
                failure = err;
            },
        });
        const config = {
            codec: 'avc1.640028',
            width: 1920,
            height: 1080,
            bitrate: 4600000,
            framerate: 24,
            latencyMode: 'realtime',
            avc: { format: 'annexb' },
        };
        if (!(await VideoEncoder.isConfigSupported(config)).supported) throw new Error('H.264 encoder unavailable');
        encoder.configure(config);
        for (let f = 0; f < Math.round((chapter.end - chapter.start) * 24); f++) {
            const t = chapter.start + f / 24;
            const { beat } = direct(t);
            if (!beat.film) {
                stage.controls.update();
                stage.render();
                ctx.drawImage(stage.canvas, 0, 0);
                for (const label of stage.labels.values()) {
                    const v = label.at.clone().project(stage.camera);
                    if (v.z > 1) continue;
                    const x = (v.x + 1) * 960,
                        y = (1 - v.y) * 540;
                    const side = label.side === 'l' ? -1 : 1;
                    ctx.font = '600 25px sans-serif';
                    const w = ctx.measureText(label.text).width + 24;
                    const vertical = label.side === 't' || label.side === 'b';
                    const dx = vertical ? -w / 2 : side === 1 ? 45 : -45 - w;
                    const dy = vertical ? (label.side === 't' ? -108 : 69) : -39;
                    const left = Math.max(18, Math.min(1900 - w, x + dx));
                    const top = Math.max(58, Math.min(865, y + dy));
                    ctx.beginPath();
                    ctx.moveTo(x, y);
                    ctx.lineTo(vertical ? left + w / 2 : side === 1 ? left : left + w, top + 20);
                    ctx.strokeStyle = '#edbc77';
                    ctx.lineWidth = 2;
                    ctx.stroke();
                    ctx.beginPath();
                    ctx.arc(x, y, 4, 0, Math.PI * 2);
                    ctx.fillStyle = '#f4c88d';
                    ctx.fill();
                    ctx.fillStyle = 'rgba(23,24,23,.94)';
                    ctx.fillRect(left, top, w, 39);
                    ctx.fillStyle = '#fff6e9';
                    ctx.fillText(label.text, left + 12, top + 28);
                }
            }
            const frame = new VideoFrame(canvas, { timestamp: Math.round((f * 1000000) / 24) });
            encoder.encode(frame, { keyFrame: f % 48 === 0 });
            frame.close();
            if (f % 24 === 23) {
                await encoder.flush();
                if (failure) throw failure;
                const blob = new Blob(packets);
                packets = [];
                const encoded = await new Promise((resolve) => {
                    const reader = new FileReader();
                    reader.onload = () => resolve(reader.result.split(',')[1]);
                    reader.readAsDataURL(blob);
                });
                await window.encodedBytes(encoded);
            }
        }
        await encoder.flush();
        encoder.close();
    };
    return timeline.chapters.filter((c) => c.beats.some((b) => b.pose)).map((c) => c.id);
};
