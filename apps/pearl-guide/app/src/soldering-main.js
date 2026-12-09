import { startGuide } from './boot.js';
import { CHAPTERS, GUIDE, KIT, buildScene } from './soldering/index.js';
// The TV decodes the same authored 3D shots as Full HD films. Desktop and phone keep orbit and zoom.
const preference = new URLSearchParams(location.search).get('cinema');
const cinemaOnly =
    preference === '1' ||
    (preference !== '0' && /BRAVIA|Android TV|SmartTV|TV Bro|AFT[A-Z]/i.test(navigator.userAgent));
const chapters = cinemaOnly
    ? CHAPTERS.map((chapter) => {
          let from = 0;
          return {
              ...chapter,
              beats: chapter.beats.map((beat) => {
                  const film = beat.film || { src: `films/crossing-${chapter.id}.mp4`, from };
                  from += beat.d;
                  return { ...beat, film };
              }),
          };
      })
    : CHAPTERS;

startGuide({
    chapters,
    buildScene,
    cinemaOnly,
    loop: true,
    chapterLoop: true,
    onGraphicsFailure: preference === null ? () => {
        const url = new URL(location.href);
        url.searchParams.set('cinema', '1');
        location.replace(url);
    } : undefined,
    canvasLabel: 'Перекрёсток в 3D. Потяни, чтобы повернуть, или увеличь двумя пальцами.',
    sheets: {
        keys: { done: 'explain.soldering.done', kit: 'pearl.stage0.kit' },
        chapters: { title: 'Главы', lede: GUIDE.lede },
        kit: KIT,
        files: false,
        carry: false,
    },
});
