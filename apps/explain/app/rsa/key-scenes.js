import { tr } from '../src/language.js';
import {
  group,
  path,
  words,
  documentArt,
  seal,
  key,
  byte,
  eye,
  ink,
  dim,
  gold,
  blue,
  green
} from './art.js';
import {} from './timeline.js';

function clear(c) {
  const { svg, w, m } = c,
    { L, R, Y } = c.ends();
  byte(group(svg, L, Y - 5, 0.5));
  eye(group(svg, w / 2, 58, 0.8));
  words(svg, w / 2, 26, tr('Наблюдатель', 'Observer'), 16, dim);
  const a = group(svg);
  byte(a);
  m.move(a, [L, Y - 11], [R, Y - 8], 0.13, 0.79, 74);
  const copy = group(svg, w / 2, 111, 0.61);
  byte(copy);
  m.reveal(copy, 0.45, 0.57);
}
function bytes({ svg, w, m }) {
  const mid = w / 2,
    metal = group(svg, mid, 113, 1.9);
  key(metal, 'private');
  const names = ['7c', '0a', '91', 'ef', '38', '…'];
  const step = Math.min(55, w * 0.132);
  names.forEach((s, i) => {
    const n = group(svg);
    words(n, 0, 0, s, 30, gold, 'mono');
    m.move(n, [mid, 119], [mid + (i - 2.5) * step, 209], 0.2 + i * 0.035, 0.61 + i * 0.035, 8);
    m.reveal(n, 0.18 + i * 0.035, 0.36 + i * 0.035);
  });
  const sub = words(svg, mid, 242, tr('Фрагмент записи ключа', 'Part of the stored key'), 17, dim);
  m.reveal(sub, 0.68, 0.84);
}
function fingerprint({ svg, w, m }) {
  const mid = w / 2;
  const input = words(svg, mid, 90, tr('Привет 1', 'Hello 1'), 36, ink, 'display');
  const link = path(svg, 'M' + mid + ' 106 v47 m-5 -6 l5 6 5 -6', blue, 2);
  m.trace(link, 0.08, 0.34);
  const hash = words(svg, mid, 210, tr('5658e0be …', '724c531a …'), 32, blue, 'mono');
  m.reveal(hash, 0.26, 0.44);
  words(svg, mid, 251, tr('Первые знаки SHA-256', 'First digits of SHA-256'), 16, dim);
  m.track((t) => {
    input.textContent = t < 0.61 ? tr('Привет 1', 'Hello 1') : tr('Привет 2', 'Hello 2');
    hash.textContent = t < 0.66 ? tr('5658e0be …', '724c531a …') : tr('043c5a1f …', 'e31ee1d0 …');
  });
}
function pair({ svg, w, m }) {
  const mid = w / 2;
  words(svg, mid, 48, tr('Пара RSA', 'RSA key pair'), 20, ink);
  const pts = [
    [w * 0.23, 'public', tr('Открытый', 'Public'), tr('Проверяет', 'Verifies')],
    [w * 0.77, 'private', tr('Закрытый', 'Private'), tr('Подписывает', 'Signs')]
  ];
  for (const [x, kind, name, job] of pts) {
    const line = path(svg, 'M' + mid + ' 62 Q' + mid + ' 92 ' + x + ' 116', '#6a8090', 1.7);
    m.trace(line, 0.1, 0.38);
    const obj = group(svg);
    key(group(obj, 0, 0, 1.25), kind);
    m.move(obj, [mid, 68], [x, 135], 0.13, 0.52, 3);
    m.reveal(obj, 0.13, 0.28);
    const title = words(svg, x, 199, name, 22, kind === 'private' ? gold : blue);
    m.reveal(title, 0.43, 0.59);
    const action = words(svg, x, 229, job, 17, dim);
    m.reveal(action, 0.6, 0.79);
  }
}
function mark({ svg, w, m }, check) {
  const x = w * 0.25,
    y = 134,
    mid = w / 2;
  const paper = group(svg, x, y);
  documentArt(group(paper, 0, 0, 1.28));
  words(svg, x, 213, check ? tr('Моя запись', 'My record') : tr('Запись', 'Record'), 18, ink);
  const tool = group(svg);
  key(group(tool, 0, 0, 1.04), check ? 'public' : 'private');
  m.move(tool, [w * 0.73, 68], [w * 0.73, 104], 0.19, 0.45, 0);
  words(
    svg,
    w * 0.73,
    44,
    check ? tr('Открытый ключ', 'Public key') : tr('Закрытый ключ', 'Private key'),
    16,
    check ? blue : gold
  );
  const proof = group(svg);
  seal(group(proof, 0, 0, 1.9), gold);
  if (check) {
    m.move(proof, [w * 0.73, 205], [mid, 146], 0.13, 0.54, 13);
  } else {
    m.move(proof, [mid, 143], [w * 0.73, 190], 0.41, 0.7, 14);
    m.reveal(proof, 0.31, 0.47);
  }
  const feed = path(
    svg,
    'M' + (x + 38) + ' ' + y + ' Q' + mid + ' ' + (y - 18) + ' ' + (w * 0.73 - 23) + ' 120',
    '#8297a1',
    2
  );
  m.trace(feed, 0.14, 0.39);
  const caption = words(
    svg,
    check ? mid : w * 0.73,
    check ? 266 : 238,
    check ? tr('✓  Подпись подходит', '✓  Signature matches') : tr('Подпись', 'Signature'),
    check ? 23 : 18,
    check ? green : gold
  );
  m.reveal(caption, 0.62, 0.83);
}
function caRoot(c, corporate) {
  const { svg, w, m } = c,
    { L, R, Y } = c.ends();
  const doc = group(svg);
  documentArt(group(doc, 0, 0, 0.91));
  key(group(doc, 0, 0, 0.49), 'public');
  m.move(doc, [w / 2, 56], [L, 125], 0.18, 0.71, 12);
  words(
    svg,
    w / 2,
    19,
    corporate
      ? tr('Настройка администратора', 'Administrator’s settings')
      : tr('Установка браузера или ОС', 'Browser or OS installation'),
    17,
    dim
  );
  const name = words(
    svg,
    L,
    68,
    corporate ? tr('Корень компании', 'Company root') : 'ISRG Root X1',
    c.small ? 16 : 22,
    blue
  );
  m.reveal(name, 0.63, 0.8);
  const right = words(svg, R, 150, corporate ? tr('Портал', 'Portal') : tr('Сайт', 'Site'), 17, dim);
  m.reveal(right, 0.76, 0.9);
}
function delegation({ svg, w, m }) {
  const x = w * 0.19,
    ys = [55, 150, 245],
    names = ['ISRG Root X1', 'Root YR', 'YR1'];
  names.forEach((name, i) => {
    const g = group(svg, x, ys[i]);
    seal(group(g, 0, 0, 1.45), i === 0 ? gold : blue);
    words(svg, x + 36, ys[i] + 7, name, 26, ink, '', 'start');
    if (i < 2) {
      const line = path(svg, 'M' + x + ' ' + (ys[i] + 21) + ' v52', blue, 2.6);
      m.trace(line, 0.08 + i * 0.34, 0.36 + i * 0.34);
      const label = words(svg, x + 35, ys[i] + 54, tr('подписал', 'signed'), 16, dim, '', 'start');
      m.reveal(label, 0.21 + i * 0.34, 0.34 + i * 0.34);
    }
  });
}
function csr({ svg, w, m }) {
  const l = w * 0.2,
    r = w * 0.8;
  seal(group(svg, l, 191, 2), blue);
  words(svg, l, 257, tr('Центр YR1', 'CA YR1'), 18);
  key(group(svg, r, 188, 1.04), 'private');
  words(svg, r, 257, tr('Сайт', 'Site'), 18);
  const g = group(svg);
  documentArt(group(g, 0, 0, 0.79));
  key(group(g, 0, 0, 0.44), 'public');
  words(g, 0, -40, tr('Заявка', 'Request'), 16);
  m.move(g, [r, 110], [l, 110], 0.2, 0.72, 32);
  const dns = words(
    svg,
    w / 2,
    295,
    tr('Проверка домена через DNS', 'Checking the domain via DNS'),
    17,
    green
  );
  m.reveal(dns, 0.69, 0.87);
}
function issued({ svg, w, m }) {
  const x = w / 2,
    top = 60;
  // The outlines stand for a single signed document, not a user-interface panel.
  path(svg, 'M' + (x - 118) + ' ' + top + ' h213 l24 24 v146 h-237 z', ink, 2, '#203240');
  path(svg, 'M' + (x + 95) + ' ' + top + ' v24 h24', '#93a4ab', 1.5);
  words(svg, x, 115, 'explain.soyspray.vip', 22, ink);
  key(group(svg, x - 40, 155, 0.53), 'public');
  words(svg, x + 20, 161, 'RSA · 2048', 17, blue);
  const g = group(svg);
  seal(group(g, 0, 0, 1.55), gold);
  m.move(g, [x + 95, 27], [x + 82, 203], 0.19, 0.62, 8);
  const issuer = words(svg, x - 17, 210, tr('Подписал YR1', 'Signed by YR1'), 17, gold);
  m.reveal(issuer, 0.53, 0.69);
  const sub = words(svg, x, 265, tr('Сертификат сайта', 'Site certificate'), 19, dim);
  m.reveal(sub, 0.66, 0.83);
}
export const keyScenes = {
  clear,
  fingerprint,
  'key-bytes': bytes,
  'site-key': pair,
  'make-mark': (c) => mark(c, false),
  'check-mark': (c) => mark(c, true),
  'root-ca': (c) => caRoot(c, false),
  'work-root': (c) => caRoot(c, true),
  'issuing-ca': delegation,
  csr,
  issue: issued
};
