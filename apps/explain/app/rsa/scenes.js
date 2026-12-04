import { tr } from '../src/language.js';
import {
  el,
  group,
  path,
  words,
  laptop,
  server,
  documentArt,
  seal,
  key,
  byte,
  ink,
  dim,
  gold,
  blue,
  green,
  red
} from './art.js';
import { numbers } from './numbers.js';
import { keyScenes } from './key-scenes.js';
import { byteScenes } from './byte-scenes.js';
import { channel } from './channel.js';
import { motion } from './timeline.js';

function endpoints(c) {
  const { svg, w, small } = c;
  const L = small ? 62 : 120,
    R = w - L,
    Y = 204,
    s = small ? 0.81 : 1.14;
  path(
    svg,
    'M' + L + ' ' + (Y + 38) + ' Q' + w / 2 + ' ' + (Y + 46) + ' ' + R + ' ' + (Y + 38),
    '#536573',
    1
  );
  laptop(group(svg, L, Y, s));
  server(group(svg, R, Y, s));
  words(svg, L, 280, tr('Браузер', 'Browser'), 16);
  words(svg, R, 280, tr('Сервер', 'Server'), 16);
  return { L, R, Y };
}
function bits(c) {
  const { svg, w, m } = c,
    { L, Y } = endpoints(c);
  byte(group(svg, L, Y - 5, 0.56));
  const legend = words(svg, w / 2, 49, tr('Один байт', 'One byte'), 20, dim);
  m.reveal(legend, 0.08, 0.18);
  const spread = Math.min(50, w * 0.095);
  for (const [i, b] of [...'01000001'].entries()) {
    const x = w / 2 + (i - 3.5) * spread,
      g = group(svg);
    words(g, 0, 0, b, 42, b === '1' ? gold : ink, 'mono');
    m.move(g, [L, Y - 5], [x, 116], 0.18 + i * 0.048, 0.42 + i * 0.048, 18);
    m.reveal(g, 0.17 + i * 0.048, 0.3 + i * 0.048);
  }
  const value = words(svg, w / 2, 155, '65', 25, gold, 'mono');
  m.reveal(value, 0.76, 0.9);
}
function copyKey(c) {
  const { svg, m, w } = c,
    { L, R, Y } = endpoints(c);
  byte(group(svg, L, Y - 6, 0.55));
  key(group(svg, R, Y - 59, 0.64), 'private');
  words(svg, R, Y - 82, tr('Закрытый ключ', 'Private key'), 15, gold);
  const packet = group(svg);
  documentArt(group(packet, 0, 0, 0.64));
  key(group(packet, 0, 0, 0.4), 'public');
  words(packet, 0, -34, tr('Сертификат', 'Certificate'), 15, ink);
  words(packet, 0, 38, tr('Открытый ключ', 'Public key'), 15, blue);
  m.move(packet, [R - 34, 60], [L, 71], 0.26, 0.77, 12);
  m.say(
    0,
    tr(
      'Сайт хранит закрытый ключ. В сертификате лежит копия открытого.',
      'The site keeps its private key. Its certificate contains a copy of the public key.'
    )
  );
  m.say(
    0.77,
    tr(
      'Браузер получил открытый ключ. Закрытый остался на сервере.',
      'The browser received the public key. The site kept the private key.'
    )
  );
}
function trust(c) {
  const { svg, m, w, state } = c;
  const x = w / 2 - Math.min(82, w * 0.23),
    start = 35,
    gap = 60;
  const names = ['explain.soyspray.vip', 'YR1', 'Root YR', 'ISRG Root X1'];
  const ys = names.map((_, i) => start + i * gap);
  for (let i = 0; i < 3; i++) {
    path(svg, 'M' + x + ' ' + (ys[i] + 13) + ' v37', '#4a5c68', 1.5);
    if (i !== 2 || state.trusted) {
      const run = path(svg, 'M' + x + ' ' + (ys[i] + 13) + ' v37', blue, 3);
      m.trace(run, 0.09 + i * 0.19, 0.26 + i * 0.19);
    }
  }
  path(svg, 'M' + (x - 22) + ' 22 h-6 v146 h6', '#81939f', 1.5);
  const source = words(svg, 0, 0, tr('Прислал сайт', 'From the site'), 15, dim);
  source.setAttribute('transform', 'translate(' + (x - 38) + ' 97) rotate(-90)');
  names.forEach((name, i) => {
    const y = ys[i];
    if (i === 3) key(group(svg, x, y, 0.44), 'public');
    else seal(group(svg, x, y, 0.92), i === 0 ? gold : blue);
    words(svg, x + 24, y + 6, name, c.small ? 18 : 23, i === 3 ? gold : ink, '', 'start');
    if (i === 3)
      words(
        svg,
        x + 24,
        y + 27,
        state.trusted
          ? tr('на устройстве заранее', 'already on the device')
          : tr('доверие убрано', 'trust removed'),
        15,
        state.trusted ? dim : red,
        '',
        'start'
      );
  });
  m.say(
    0,
    state.trusted
      ? tr('Браузер начинает с сертификата сайта.', 'The browser starts with the site certificate.')
      : tr(
          'Доверие к X1 убрано в этой модели. Сертификаты всё ещё у браузера.',
          'Trust in X1 was removed in this model. The browser still has all three certificates.'
        )
  );
  m.say(
    0.13,
    tr(
      'YR1 подписал сертификат сайта. Браузер проверяет эту подпись ключом YR1.',
      'YR1 signed the site certificate. The browser checks that signature with YR1’s key.'
    )
  );
  m.say(
    0.37,
    tr(
      'Ключом Root YR он проверяет подпись на сертификате YR1.',
      'Next, it uses Root YR’s key to check the signature on YR1’s certificate.'
    )
  );
  m.say(
    0.62,
    state.trusted
      ? tr(
          'Ключ X1 подтверждает подпись на сертификате Root YR. Этому ключу браузер уже доверяет.',
          'X1’s key verifies the signature on Root YR’s certificate. The browser already trusts X1.'
        )
      : tr(
          'Подписи остались прежними, но доверенного корня больше нет. Браузер останавливается.',
          'The signatures haven’t changed, but the trusted root is gone. The browser stops.'
        )
  );
  const status = group(svg, w / 2, 288);
  if (state.trusted) words(status, 0, 0, tr('✓  Корень найден', '✓  Root found'), 18, green);
  else {
    byte(group(status, -55, -1, 0.52));
    words(status, 17, 0, tr('у браузера', 'in the browser'), 17, ink);
  }
  m.reveal(status, 0.67, 0.77);
  if (!state.trusted) {
    const cut = words(svg, x, ys[2] + 39, '×', 32, red);
    m.reveal(cut, 0.56, 0.65);
  }
}
const drawings = {
  ...byteScenes,
  ...numbers,
  ...keyScenes,
  ...channel,
  byte: bits,
  'public-copy': copyKey,
  'trust-chain': trust
};

export function draw(svg, f, state) {
  svg.replaceChildren();
  const small = svg.getBoundingClientRect().width < 570,
    w = small ? 360 : 740;
  svg.setAttribute('viewBox', '0 0 ' + w + ' 310');
  const title = el(svg, 'title', { id: 'drawing-title' });
  title.textContent = f.title;
  const desc = el(svg, 'desc', { id: 'drawing-description' });
  desc.textContent = f.end;
  const m = motion();
  const c = { svg, w, m, small, state };
  c.ends = () => endpoints(c);
  drawings[f.id](c);
  m.at(0);
  return m;
}
