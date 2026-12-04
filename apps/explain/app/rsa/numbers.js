import { tr } from '../src/language.js';
import { group, path, words, circle, ink, dim, gold, blue, green, red } from './art.js';
import { ease, fraction } from './timeline.js';

function product({ svg, w, m }) {
  const mid = w / 2,
    pitch = Math.min(26, w * 0.063),
    cx = mid - 5 * pitch;
  for (let row = 0; row < 3; row++)
    for (let col = 0; col < 11; col++) {
      const dot = circle(svg, cx + col * pitch, 79 + row * 29, 6.8, [blue, gold, green][row]);
      m.reveal(dot, 0.08 + row * 0.14 + col * 0.009, 0.16 + row * 0.14 + col * 0.009);
    }
  const formula = words(svg, mid, 215, '3 × 11 = 33', 40, ink, 'display');
  m.reveal(formula, 0.55, 0.74);
  const n = words(svg, mid, 251, tr('33 есть в обоих ключах', 'Both keys include 33'), 17, dim);
  m.reveal(n, 0.73, 0.85);
}
function factors({ svg, w, m }) {
  const mid = w / 2;
  words(svg, mid, 73, '33', 49, ink, 'mono');
  for (const [x, value] of [
    [w * 0.28, '3'],
    [w * 0.72, '11']
  ]) {
    const branch = path(svg, 'M' + mid + ' 90 Q' + mid + ' 130 ' + x + ' 160', blue, 2);
    m.trace(branch, 0.16, 0.45);
    const n = words(svg, x, 207, value, 43, gold, 'mono');
    m.reveal(n, 0.38, 0.59);
  }
  const txt = words(svg, mid, 267, '3 × 11 = 33', 24, dim, 'mono');
  m.reveal(txt, 0.6, 0.78);
}
function remainder({ svg, w, m }) {
  const cx = w / 2,
    cy = 146,
    r = 93;
  const at = (i) => [cx + r * Math.sin((i * 2 * Math.PI) / 33), cy - r * Math.cos((i * 2 * Math.PI) / 33)];
  circle(svg, cx, cy, r, 'none', '#536879', 2);
  for (let i = 0; i < 33; i++) {
    const [x, y] = at(i);
    circle(svg, x, y, i === 0 ? 4.6 : 2.4, i === 0 ? ink : dim);
  }
  words(svg, cx, cy - r - 16, '0', 16, dim);
  const [x, y] = at(5);
  words(svg, x + 20, y + 4, '5', 17, gold);
  const dot = circle(svg, 0, 0, 8, gold),
    num = words(svg, cx, cy + 10, '0', 42, ink, 'mono');
  m.track((t) => {
    const step = Math.round(ease(fraction(t, 0.14, 0.83)) * 38);
    const [x, y] = at(step);
    dot.setAttribute('cx', x);
    dot.setAttribute('cy', y);
    num.textContent = step;
  });
  const equation = words(svg, cx, 285, '38 = 33 + 5', 26, gold, 'mono');
  m.reveal(equation, 0.79, 0.92);
}
function multiples({ svg, w, m }) {
  const x0 = w * 0.14,
    step = w * 0.14;
  words(svg, w * 0.25, 48, '3 − 1 = 2', 22, ink, 'mono');
  words(svg, w * 0.74, 48, '11 − 1 = 10', 22, ink, 'mono');
  path(svg, 'M' + x0 + ' 129 H' + (x0 + 5 * step), '#66818d', 2);
  for (let i = 0; i <= 5; i++) {
    const g = group(svg, x0 + i * step, 129);
    circle(g, 0, 0, 4, blue);
    words(g, 0, -17, String(i * 2), 20, blue, 'mono');
    m.reveal(g, 0.12 + i * 0.062, 0.23 + i * 0.062);
  }
  const arc = path(svg, 'M' + x0 + ' 145 Q' + w * 0.5 + ' 219 ' + (x0 + 5 * step) + ' 145', gold, 3);
  m.trace(arc, 0.5, 0.8);
  const last = words(
    svg,
    w / 2,
    244,
    tr('10 делится и на 2, и на 10', 'Both 2 and 10 divide 10'),
    21,
    gold
  );
  m.reveal(last, 0.74, 0.88);
}
function exponents({ svg, w, m }) {
  const mid = w / 2,
    s = w * 0.036,
    from = mid - 10.5 * s;
  const trial = words(svg, mid, 71, '3 × 1 = 3', 39, ink, 'display');
  path(svg, 'M' + from + ' 158 H' + (from + 21 * s), dim, 1.6);
  for (let i = 0; i < 22; i++) {
    const x = from + i * s;
    path(svg, 'M' + x + ' 152 v12', i === 21 ? gold : dim, 1.3);
    if ([0, 10, 20].includes(i)) words(svg, x, 189, String(i), 17, dim, 'mono');
  }
  const ball = circle(svg, from, 142, 6, gold);
  m.track((t) => {
    const partner = 1 + Math.round(6 * ease(fraction(t, 0.12, 0.67)));
    trial.textContent = '3 × ' + partner + ' = ' + 3 * partner;
    ball.setAttribute('cx', from + 3 * partner * s);
  });
  const ans = words(svg, mid, 243, '21 = 2 × 10 + 1', 28, gold, 'mono');
  m.reveal(ans, 0.6, 0.75);
  const more = words(
    svg,
    mid,
    276,
    tr('После двух десятков осталась единица', 'Two tens, with one left over'),
    15,
    dim
  );
  m.reveal(more, 0.74, 0.86);
}
function power(c, verify) {
  const { svg, w, m, state } = c,
    mid = w / 2;
  const heading = verify ? '16³' : '4⁷',
    value = verify ? '4 096' : '16 384',
    remainder = verify ? '4' : '16',
    q = verify ? '124' : '496';
  words(
    svg,
    mid,
    63,
    verify ? tr('Открытая степень 3', 'Public exponent 3') : tr('Закрытая степень 7', 'Private exponent 7'),
    18,
    verify ? blue : gold
  );
  const x = w * 0.32;
  words(svg, x, 133, heading, 48, ink, 'display');
  const expand = words(svg, w * 0.64, 133, '= ' + value, 37, ink, 'display');
  m.reveal(expand, 0.15, 0.36);
  const line = path(svg, 'M' + (mid - 95) + ' 162 h190', '#607581', 1.5);
  m.trace(line, 0.35, 0.49);
  const result = words(svg, mid, 210, '33 × ' + q + ' + ' + remainder, 33, gold, 'mono');
  m.reveal(result, 0.42, 0.66);
  const outcome = verify
    ? state.original
      ? tr('4 = 4  ·  совпало', '4 = 4  ·  match')
      : tr('4 ≠ 5  ·  отказ', '4 ≠ 5  ·  rejected')
    : tr('Подпись: остаток 16', 'Signature: remainder 16');
  const g = words(svg, mid, 269, outcome, 22, verify ? (state.original ? green : red) : gold);
  m.reveal(g, 0.66, 0.81);
  if (verify && !state.original) {
    m.say(
      0,
      tr(
        'Браузер теперь ожидает 5. Подпись осталась прежней.',
        'The browser now expects 5. The signature hasn’t changed.'
      )
    );
    m.say(
      0.66,
      tr(
        'Проверка подписи дала 4. Браузер получил другое число и остановился.',
        'The signature check gave 4. The browser expected a different number and stopped.'
      )
    );
  }
}
function cycle({ svg, w, m }) {
  const cx = w / 2,
    cy = 148,
    r = 82,
    values = [4, 16, 31, 25, 1];
  const at = (a) => [cx + r * Math.sin((a * 2 * Math.PI) / 5), cy - r * Math.cos((a * 2 * Math.PI) / 5)];
  circle(svg, cx, cy, r, 'none', '#617986', 2);
  values.forEach((v, i) => {
    const [x, y] = at(i);
    circle(svg, x, y, 18, '#172632');
    words(svg, x, y + 7, String(v), 22, i ? ink : gold, 'mono');
  });
  const mark = circle(svg, 0, 0, 22, 'none', blue, 2);
  const n = words(svg, cx, cy + 8, '4¹', 26, blue, 'mono');
  const powers = ['4¹', '4²', '4³', '4⁴', '4⁵', '4⁶'];
  m.track((t) => {
    const pos = ease(fraction(t, 0.12, 0.66)) * 5,
      [x, y] = at(pos);
    mark.setAttribute('cx', x);
    mark.setAttribute('cy', y);
    n.textContent = t > 0.82 ? '4²¹' : powers[Math.round(pos)];
  });
  const summary = words(svg, cx, 282, '4¹ → 4⁶ → 4¹¹ → 4¹⁶ → 4²¹', 19, gold, 'mono');
  m.reveal(summary, 0.7, 0.86);
}
export const numbers = {
  primes: product,
  factor: factors,
  modulo: remainder,
  period: multiples,
  inverse: exponents,
  sign: (c) => power(c, false),
  verify: (c) => power(c, true),
  'why-four': cycle
};
