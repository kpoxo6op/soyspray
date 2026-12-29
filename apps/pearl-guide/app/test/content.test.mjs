// The writing rules from STANDARDS.md that a machine can check (rules.mjs), run over every caption, title, link and
// kit line of the Pearl guide.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { CHAPTERS, GUIDE, buildTimeline } from '../src/story.js';
import { GROUPS, KIT } from '../src/kit.js';
import { STL } from '../src/files.js';
import { checkCaptions, checkCopy, checkIds, checkLinks, checkOrder, checkTitles, kitStrings } from './rules.mjs';

const timeline = buildTimeline(CHAPTERS);

test('copy uses plain words: no stock phrases, exclamations, emoji or em dashes', () => {
  checkCopy([
    GUIDE.title, GUIDE.lede, KIT.title, KIT.lede,
    ...timeline.chapters.flatMap((c) => [c.title, c.goal, c.work, ...c.beats.map((b) => b.text)]),
    ...kitStrings(GROUPS),
    ...STL.map(f=>f.name),
  ]);
});

test('captions are one short instruction, on screen long enough to read', () => {
  checkCaptions(timeline);
});

test('titles are sentence case', () => {
  checkTitles([...timeline.chapters.map((c) => c.title), ...GROUPS.map((g) => g.title)]);
});

test('every chapter ends at a checkpoint you can see, count or weigh', () => {
  // the opening chapter shows Pearl and asks nothing of you yet
  for (const c of timeline.chapters.slice(1)) {
    const last = c.beats[c.beats.length - 1];
    assert.ok(last.check, `${c.title} ends without a checkpoint`);
    assert.equal(c.beats.filter((b) => b.check).length, 1, `${c.title} has one checkpoint`);
  }
});

test('the timeline runs in order with no gaps', () => {
  checkOrder(timeline);
});

test('chapter ids are link targets that do not clash with the panels', () => {
  checkIds(timeline.chapters);
});

test('saved solder and spin links resolve inside the interactive timeline', () => {
  for (const id of ['solder','spin']) assert.ok(timeline.chapters.find(ch => ch.id === id)?.beats.length);
  assert.deepEqual(checkLinks(timeline), []);
});
