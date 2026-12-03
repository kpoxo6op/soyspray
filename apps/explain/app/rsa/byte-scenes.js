import { tr } from '../src/language.js';
import { group, path, words, eye, ink, dim, gold, blue, green } from './art.js';
import { ease, fraction } from './timeline.js';

const letter = 0x41;
const toyMask = 0xb6;
const binary = (value) => value.toString(2).padStart(8, '0');
const hex = (value) => value.toString(16).padStart(2, '0').toUpperCase();

function rule({ svg, w, m }) {
  // Zoom in on the first two columns of A and B6. They demonstrate both possible instructions.
  [0, 1].forEach((bit, i) => {
    const mask = 1 - i;
    const x = w * (i === 0 ? 0.28 : 0.72);
    words(svg, x, 40, mask ? tr('Перевернуть', 'Flip') : tr('Оставить', 'Keep'), 21, dim);
    words(svg, x, 96, String(bit), 48, gold, 'mono');
    words(svg, x, 144, tr('Маска ', 'Mask ') + mask, 21, blue);
    const line = path(svg, 'M' + x + ' 159 v42 m-6 -7 l6 7 6 -7', blue, 2);
    const start = i ? 0.42 : 0.09;
    m.trace(line, start, start + 0.19);
    const out = words(svg, x, 260, String(bit ^ mask), 48, ink, 'mono');
    m.reveal(out, start + 0.18, start + 0.28);
  });
  m.say(
    0,
    tr(
      'Для опыта дадим браузеру и серверу один секретный байт. Его биты подскажут, что делать с битами буквы.',
      'For this experiment, give the browser and server one shared secret byte. Its bits tell them what to do with the bits of the letter.'
    )
  );
  m.say(
    0.16,
    tr(
      'Слева в маске стоит 1. Переверни верхний бит: 0 становится 1.',
      'On the left the mask says 1. Flip the bit above it: 0 becomes 1.'
    )
  );
  m.say(
    0.47,
    tr(
      'Справа в маске 0. Оставь верхнюю единицу как есть.',
      'On the right the mask says 0. Leave the 1 above it alone.'
    )
  );
  m.say(
    0.82,
    tr(
      'Это правило называется XOR. Теперь применим его ко всем восьми битам A.',
      'This rule is called XOR. Now apply it to all eight bits of A.'
    )
  );
}

function columns({ svg, w, small, m }, input, mask, output, labels) {
  const gap = small ? 35 : 55;
  const left = (w - gap * 7) / 2;
  const line = path(svg, 'M' + (left - 16) + ' 181 h' + (gap * 7 + 32), dim, 1);
  const inputBits = binary(input),
    maskBits = binary(mask),
    outputBits = binary(output);
  words(svg, w / 2, 34, labels[0], 19, gold);
  words(svg, w / 2, 120, labels[1] + ' · ' + hex(mask), 19, blue);
  const resultLabel = words(svg, w / 2, 281, labels[2], 20, green);
  m.trace(line, 0.01, 0.12);
  for (let i = 0; i < 8; i++) {
    const x = left + i * gap;
    const start = [0.1, 0.34, 0.52, 0.57, 0.62, 0.67, 0.72, 0.77][i];
    const end = start + 0.11;
    words(svg, x, 79, inputBits[i], 35, gold, 'mono');
    words(svg, x, 160, maskBits[i], 30, blue, 'mono');
    const marker = path(svg, 'M' + (x - 8) + ' 170 h16', blue, 3);
    const outputDigit = words(svg, x, 0, inputBits[i], 35, ink, 'mono');
    m.track((t) => {
      const u = ease(fraction(t, start, end));
      marker.setAttribute('opacity', t >= start && t < end + 0.04 ? '1' : '0');
      outputDigit.setAttribute('opacity', u > 0 ? '1' : '0');
      outputDigit.setAttribute('y', 191 + u * 44);
      outputDigit.textContent = u < 0.35 ? inputBits[i] : outputBits[i];
    });
  }
  m.reveal(resultLabel, 0.88, 0.97);
}

function toy(c, decrypt) {
  const cipher = letter ^ toyMask;
  columns(c, decrypt ? cipher : letter, toyMask, decrypt ? letter : cipher, [
    decrypt ? tr('Сервер получил · F7', 'Server received · F7') : tr('Буква A · 41', 'Letter A · 41'),
    decrypt ? tr('Та же маска', 'Same mask') : tr('Маска', 'Mask'),
    decrypt
      ? tr('41 · снова буква A', '41 · the letter A again')
      : tr('F7 · байт для отправки', 'F7 · byte to send')
  ]);
  if (decrypt) {
    c.m.say(
      0,
      tr(
        'У сервера есть F7 и та же маска B6. Прочитаем первый столбец сверху вниз.',
        'The server has F7 and the same mask, B6. Read the first column from top to bottom.'
      )
    );
    c.m.say(
      0.15,
      tr(
        'Первый бит был 0. Браузер перевернул его в 1. Сервер переворачивает ещё раз и получает 0.',
        'The first bit was 0. The browser flipped it to 1. The server flips it again and gets 0.'
      )
    );
    c.m.say(
      0.38,
      tr(
        'Во втором столбце маска равна 0. И браузер, и сервер оставили единицу на месте.',
        'The second mask bit is 0. Both the browser and the server left that 1 alone.'
      )
    );
    c.m.say(
      0.88,
      tr(
        'Два переворота вернули исходный бит. Остальные биты с маской 0 вообще не менялись. Внизу опять 01000001 — буква A.',
        'Two flips restore a bit. Bits under a 0 never changed at all. The bottom row is 01000001 again: A.'
      )
    );
  } else {
    c.m.say(
      0,
      tr(
        'Сверху биты буквы A. Под ними маска для этого байта: 10110110.',
        'The top row holds the bits of A. Below is the mask for this byte: 10110110.'
      )
    );
    c.m.say(
      0.15,
      tr(
        'Первый бит буквы — 0. Под ним 1, поэтому в результат пишем 1.',
        'The first bit of A is 0. There’s a 1 underneath, so write 1 in the result.'
      )
    );
    c.m.say(
      0.38,
      tr(
        'Второй бит — 1. Под ним 0, поэтому переписываем 1. И так до конца строки.',
        'The second bit is 1. There’s a 0 underneath, so copy the 1. Continue across the row.'
      )
    );
    c.m.say(
      0.88,
      tr(
        'Получилось 11110111. Его короткая запись — F7. Это и есть зашифрованный байт.',
        'The result is 11110111, written F7 for short. This is the encrypted byte.'
      )
    );
  }
}

function wire(c) {
  const { svg, w, m } = c,
    { L, R, Y } = c.ends();
  for (const x of [L, R]) words(svg, x, Y + 3, 'B6', 24, blue, 'mono');
  words(svg, w / 2, 45, tr('Видно в сети', 'Visible on the wire'), 19, dim);
  eye(group(svg, w / 2, 76, 0.76));
  const packet = group(svg);
  words(packet, 0, 0, 'F7', 34, ink, 'mono');
  m.move(packet, [L, Y - 60], [R, Y - 60], 0.12, 0.81, 27);
  const seen = words(svg, w / 2, 114, 'F7', 22, ink, 'mono');
  m.reveal(seen, 0.59, 0.69);
}

function aes(c) {
  const r = c.state.records?.request;
  if (!r) {
    words(c.svg, c.w / 2, 155, tr('Для опыта нужен Web Crypto', 'This demo needs Web Crypto'), 21, dim);
    return;
  }
  columns(c, letter, r.mask, parseInt(r.hex, 16), [
    tr('Буква A · 41', 'Letter A · 41'),
    tr('Маска от AES', 'Mask from AES'),
    tr('Шифротекст · ', 'Ciphertext · ') + r.hex.toUpperCase()
  ]);
  c.m.say(
    0,
    tr(
      'Теперь страница шифрует A с помощью AES-GCM. Ключ длиннее: 128 бит. Обе стороны смогут вычислить одну и ту же маску.',
      'Now the page encrypts A using AES-GCM. The key is longer: 128 bits. Both sides can compute the same mask.'
    )
  );
  c.m.say(
    0.3,
    tr(
      'Длинный ключ и счётчик дают биты в синей строке. Для следующей записи счётчик начнётся с другого значения.',
      'The long key and a counter produce the blue row. The counter for the next record starts at a different value.'
    )
  );
  c.m.say(
    0.88,
    tr(
      'Снова XOR. Внизу — байт, который только что зашифровала страница. AES-GCM добавляет метку, по которой получатель проверит запись.',
      'XOR again. The bottom row is the byte the page just encrypted. AES-GCM adds a tag so the receiver can check the record.'
    )
  );
}

export const byteScenes = {
  'bit-rule': rule,
  'encrypt-a': (c) => toy(c, false),
  'wire-byte': wire,
  'decrypt-a': (c) => toy(c, true),
  'aes-mask': aes
};
