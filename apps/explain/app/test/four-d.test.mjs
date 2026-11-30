import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { exhibits } from '../four-d/story.js';
import { makeShape } from '../four-d/geometry.js';

test('each regular polytope has its complete boundary and selected solid', () => {
  for (const [id, counts] of [
    ['tesseract', [16, 32, 24, 8, 8, 12, 6]],
    ['5-cell', [5, 10, 10, 5, 4, 6, 4]],
    ['16-cell', [8, 24, 32, 16, 4, 6, 4]],
    ['120-cell', [600, 1200, 720, 120, 20, 30, 12]],
  ]) {
    const m = makeShape(id);
    assert.deepEqual(
      [
        m.vertices.length,
        m.edges.length,
        m.faces.length,
        m.cells,
        m.cell.size,
        m.cellEdges.length,
        m.cellFaces.length,
      ],
      counts,
      id,
    );
  }
});

test('the served film has a 60 fps frame for every chapter time slot', () => {
  const file = fileURLToPath(new URL('../dist/four-d/flight.mp4', import.meta.url));
  const probe = JSON.parse(
    execFileSync('ffprobe', ['-v', 'error', '-show_streams', '-show_chapters', '-of', 'json', file]),
  );
  const tracks = probe.streams.filter((s) => s.codec_type === 'video');
  assert.deepEqual(
    probe.chapters.map((c) => c.tags.title),
    exhibits.map((e) => e.title),
  );
  assert.equal(tracks.length, 1);
  const [video] = tracks;
  const seconds = exhibits.reduce((sum, chapter) => sum + chapter.length, 0);
  assert.equal(video.codec_name, 'h264');
  assert.equal(video.pix_fmt, 'yuv420p');
  assert.equal(video.width, 1920);
  assert.equal(video.height, 1080);
  assert.equal(video.avg_frame_rate, '60/1');
  assert.equal(Number(video.nb_frames), seconds * 60);
  assert.equal(Number(video.duration), seconds);
});
