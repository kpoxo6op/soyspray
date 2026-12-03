import {
  group,
  path,
  words,
  circle,
  documentArt,
  seal,
  key,
  byte,
  lock,
  ink,
  dim,
  gold,
  blue,
  green,
  red
} from './art.js';
import {} from './timeline.js';

function exchange(c) {
  const { svg, w, m } = c,
    { L, R, Y } = c.ends();
  words(svg, L, Y + 1, '6', 24, gold, 'mono');
  words(svg, R, Y + 1, '15', 22, gold, 'mono');
  words(svg, L, 246, 'Тайное число', 15, gold);
  words(svg, R, 246, 'Тайное число', 15, gold);
  words(svg, w / 2, 28, 'Обмен открытыми значениями', 16, dim);
  const a = group(svg),
    b = group(svg);
  words(a, 0, 0, '8', 30, blue, 'mono');
  words(b, 0, 0, '19', 30, blue, 'mono');
  m.move(a, [L, 104], [R, 104], 0.17, 0.55, 40);
  m.move(b, [R, 81], [L, 81], 0.45, 0.84, 35);
  m.reveal(a, 0.06, 0.15);
  m.reveal(b, 0.36, 0.44);
  m.say(0, 'Открытая основа — 5. Браузер берёт тайную степень 6, сервер — 15.');
  m.say(0.23, '5⁶ при делении на 23 даёт остаток 8. Браузер отправляет восьмёрку.');
  m.say(0.61, 'Сервер вычислил 5¹⁵ и отправил остаток 19. Оба тайных числа остались дома.');
}
function shared({ svg, w, m }) {
  const xs = [w * 0.25, w * 0.75];
  for (const [i, x] of xs.entries()) {
    words(svg, x, 48, i ? 'Сервер' : 'Браузер', 17, dim);
    words(svg, x, 110, i ? '8¹⁵' : '19⁶', 43, ink, 'display');
    const arrow = path(svg, 'M' + x + ' 130 v42 m-5 -7 l5 7 5 -7', blue, 2);
    m.trace(arrow, 0.16, 0.44);
    const value = words(svg, x, 224, '2', 50, gold, 'mono');
    m.reveal(value, 0.42, 0.67);
  }
  const eq = words(svg, w / 2, 220, '=', 33, dim);
  m.reveal(eq, 0.64, 0.81);
  m.say(
    0.26,
    'Оба вычисления начинаются с 5. В одном случае степени идут как 15 × 6, в другом — как 6 × 15.'
  );
  m.say(
    0.67,
    'Поэтому остаток один: 2. В TLS 1.3 алгоритм X25519 даёт общий секрет похожим способом, на эллиптической кривой.'
  );
}
function certificates(c) {
  const { svg, m, w } = c,
    { L, R, Y } = c.ends();
  byte(group(svg, L, Y - 6, 0.54));
  key(group(svg, R, Y - 5, 0.43), 'private');
  for (let i = 0; i < 3; i++) {
    const g = group(svg);
    documentArt(group(g, 0, 0, 0.55));
    seal(group(g, 5, 9, 0.45), blue);
    m.move(
      g,
      [R + (i - 1) * 7, 99 + (i - 1) * 5],
      [L + (i - 1) * 18, 103 - i * 4],
      0.17 + i * 0.11,
      0.59 + i * 0.09,
      30
    );
  }
  words(svg, R, 155, 'Закрытый ключ', 14, gold);
  const arrived = words(svg, L, 53, 'Три сертификата', 15, blue);
  m.reveal(arrived, 0.72, 0.86);
}
function nameCheck({ svg, w, m }) {
  const mid = w / 2;
  words(svg, mid, 53, 'В адресной строке', 16, dim);
  words(svg, mid, 89, 'explain.soyspray.vip', 29, ink);
  const doc = group(svg, mid, 202);
  words(doc, 0, -21, 'В сертификате', 16, dim);
  words(doc, 0, 12, 'explain.soyspray.vip', 29, blue);
  const link = path(svg, 'M' + mid + ' 103 v49', blue, 2.4);
  m.trace(link, 0.16, 0.52);
  const ok = words(svg, mid, 274, '✓  Имя совпало', 21, green);
  m.reveal(ok, 0.53, 0.78);
}
function possession(c, client) {
  const { svg, w, m } = c,
    { L, R, Y } = c.ends(),
    from = client ? L : R,
    to = client ? R : L;
  key(group(svg, from, Y - 6, 0.44), 'private');
  key(group(svg, to, Y - 6, 0.44), 'public');
  const proof = group(svg);
  seal(group(proof, 0, 0, 1.6), gold);
  words(proof, 0, client ? 30 : -30, 'Подпись', 17, gold);
  m.move(proof, [from, 122], [to, 122], 0.26, 0.7, 47);
  m.reveal(proof, 0.12, 0.25);
  const verify = words(svg, to, client ? 62 : 151, '✓  Проверена', 15, green);
  m.reveal(verify, 0.74, 0.9);
  if (client) {
    const cert = group(svg);
    documentArt(group(cert, 0, 0, 0.5));
    m.move(cert, [from, 82], [to, 82], 0.07, 0.45, 21);
    m.say(
      0.76,
      'Портал проверил личный сертификат по своему списку доверия и подпись клиента. Закрытый ключ остался у сотрудника.'
    );
  }
}
function arrow(svg, m, a, b, y, color, start, end) {
  const dir = Math.sign(b - a);
  const line = path(
    svg,
    'M' + a + ' ' + y + ' H' + b + ' l' + -dir * 8 + ' -5 m' + dir * 8 + ' 5 l' + -dir * 8 + ' 5',
    color,
    2
  );
  m.trace(line, start, end);
}
function trafficKeys(c) {
  const { svg, w, m } = c,
    { L, R, Y } = c.ends();
  // Both peers derive both keys locally. Only application records travel between them.
  for (const x of [L, R]) {
    words(svg, x, 45, 'Секрет', 17, dim);
    for (const [i, offset] of [-20, 20].entries()) {
      const color = i ? gold : blue;
      const branch = path(svg, 'M' + x + ' 55 Q' + x + ' 74 ' + (x + offset) + ' 88', color, 1.8);
      m.trace(branch, 0.1 + i * 0.19, 0.39 + i * 0.19);
      const token = group(svg, x + offset, 108);
      if (i) path(token, 'M0 -10 l10 10 -10 10 -10 -10 z', color, 2, '#3a362c');
      else circle(token, 0, 0, 9, '#204457', color, 2);
      m.reveal(token, 0.33 + i * 0.19, 0.46 + i * 0.19);
    }
  }
  const legend = group(svg, w / 2, 295);
  circle(legend, -102, 0, 5, blue);
  words(legend, -51, 5, 'для запроса', 14, dim);
  path(legend, 'M11 -6 l6 6 -6 6 -6 -6 z', gold, 1.5, gold);
  words(legend, 62, 5, 'для ответа', 14, dim);
  m.reveal(legend, 0.51, 0.68);
  m.say(0, 'У браузера и сервера уже есть один и тот же секрет.');
  m.say(0.4, 'Каждый сам вычисляет оба ключа: один для запроса, другой для ответа.');
  m.say(0.76, 'Обе стороны подтвердили обмен сообщениями Finished. Теперь можно отправить A.');
}
function record(c, reply) {
  const { svg, w, m, state } = c,
    { L, R, Y } = c.ends(),
    from = reply ? R : L,
    to = reply ? L : R,
    cy = Y - 8;
  byte(group(svg, from, cy, 0.52));
  const token = group(svg);
  lock(group(token, 0, 0, 0.85));
  const hex = reply ? state.records?.reply.hex : state.records?.request.hex;
  words(token, 0, -34, hex || 'Шифротекст', 18, blue, 'mono');
  m.move(token, [from, 128], [to, 128], 0.19, 0.71, 42);
  m.reveal(token, 0.08, 0.19);
  const a = group(svg, to, cy, 0.54);
  byte(a);
  m.reveal(a, 0.73, 0.85);
  const ok = words(svg, to, 154, '✓  Метка', 15, green);
  m.reveal(ok, 0.71, 0.83);
}
function integrity({ svg, w, m, state }) {
  const mid = w / 2,
    value = state.records?.request;
  words(
    svg,
    mid,
    108,
    state.intact ? value?.bits || '••••••••' : value?.changed || '•••••••×',
    34,
    blue,
    'mono'
  );
  words(svg, mid, 62, 'Байт шифротекста', 17, dim);
  words(svg, mid, 156, 'Метка: ' + (value?.tag || '…'), 18, dim, 'mono');
  const line = path(svg, 'M' + mid + ' 169 v32', blue, 2);
  m.trace(line, 0.22, 0.52);
  const ok = state.intact;
  const verified = value?.[ok ? 'accepts' : 'rejects'];
  const answer = verified ? (ok ? '✓  Метка совпала' : '×  Запись отклонена') : 'Пример проверки';
  const res = words(svg, mid, 246, answer, 27, ok ? green : red);
  m.reveal(res, 0.53, 0.72);
  if (!ok) {
    m.say(0, 'В шифротексте изменился один бит. Старая метка осталась.');
    m.say(0.59, 'Проверка с тем же ключом не прошла. Приложение не получит байт.');
  }
}
function inspection({ svg, w, m, small }) {
  const points = [w * 0.15, w * 0.5, w * 0.85],
    y = 173;
  points.forEach((x, i) => {
    words(svg, x, y + 58, ['Браузер', 'Прокси', 'Сайт'][i], small ? 16 : 20);
    circle(svg, x, y, 6, i === 1 ? gold : blue);
  });
  const tok = group(svg);
  lock(group(tok, 0, 0, 0.8));
  m.move(tok, [points[0], 137], [points[1], 137], 0.09, 0.36, 27);
  const visible = group(svg, points[1], 101);
  byte(visible);
  m.reveal(visible, 0.37, 0.53);
  const other = group(svg);
  lock(group(other, 0, 0, 0.8));
  m.move(other, [points[1], 137], [points[2], 137], 0.59, 0.86, 27);
  m.reveal(other, 0.55, 0.64);
  arrow(svg, m, points[0] + 9, points[1] - 10, y, blue, 0.08, 0.34);
  arrow(svg, m, points[1] + 9, points[2] - 10, y, gold, 0.58, 0.85);
}
export const channel = {
  exchange,
  shared,
  certificate: certificates,
  'site-name': nameCheck,
  signature: (c) => possession(c, false),
  keys: trafficKeys,
  request: (c) => record(c, false),
  integrity,
  reply: (c) => record(c, true),
  inspection,
  'client-cert': (c) => possession(c, true)
};
