import { startGuide } from './boot.js';
import { CHAPTERS, GUIDE } from './story.js';
import { KIT } from './kit.js';
import { bench } from './files.js';
import { buildScene } from './scene.js';

if (location.hash === '#load') history.replaceState(null, '', '#print');
startGuide({
    chapters: CHAPTERS,
    buildScene,
    canvasLabel: 'Pearl, 3D view. Drag to turn, scroll or pinch to zoom.',
    loop: true,
    chapterLoop: true,
    sheets: {
        keys: { done: 'pearl.stage0.done', kit: 'pearl.stage0.kit' },
        chapters: GUIDE,
        kit: KIT,
        files: { title: 'Bench', render: bench },
        carry: true,
    },
});
