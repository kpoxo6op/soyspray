// Drawings share a baseline and use real geometry so moving objects attach to their owners.
export const ink = '#f4ebd7',
  dim = '#aec0cb',
  gold = '#ffca70',
  blue = '#96daf4',
  green = '#a5ddbe',
  red = '#ffac9c';
const ns = 'http://www.w3.org/2000/svg';
export function el(parent, tag, attrs = {}) {
  const n = document.createElementNS(ns, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  parent.append(n);
  return n;
}
export function group(parent, x = 0, y = 0, scale = 1) {
  return el(parent, 'g', { transform: 'translate(' + x + ' ' + y + ') scale(' + scale + ')' });
}
export function path(p, d, stroke = dim, width = 2, fill = 'none', extra = {}) {
  return el(p, 'path', {
    d,
    fill,
    stroke,
    'stroke-width': width,
    'stroke-linecap': 'round',
    'stroke-linejoin': 'round',
    ...extra
  });
}
export function words(p, x, y, text, size = 17, color = ink, type = '', anchor = 'middle') {
  const n = el(p, 'text', { x, y, 'text-anchor': anchor, 'font-size': size, fill: color, class: type });
  n.textContent = text;
  return n;
}
export function circle(p, x, y, r, fill, stroke = 'none', sw = 1.5) {
  return el(p, 'circle', { cx: x, cy: y, r, fill, stroke, 'stroke-width': sw });
}
export function laptop(p) {
  path(p, 'M-48 17 L-39 -33 Q-38 -39 -33 -40 L39 -34 Q43 -33 42 -28 L35 17 Z', '#c4d7da', 2.2, '#304350');
  path(p, 'M-41 11 L-34 -33 L35 -28 L29 14 Z', '#768d98', 1.3, '#13212c');
  path(p, 'M-48 17 L35 17 L54 34 L-31 39 L-57 26 Z', '#c1ced0', 2, '#485c66');
  path(
    p,
    'M-57 26 L-32 36 L54 32 M-34 20 L28 21 M-29 23 L31 24 M-19 28 L-2 29 L3 32 L-13 32',
    '#82959c',
    1
  );
  path(p, 'M-39 -40 L-33 -42 L39 -36', '#617985', 1);
}
export function server(p) {
  path(p, 'M-30 -38 L-10 -49 L33 -39 L15 -28 Z', '#c6d1ce', 1.8, '#586965');
  path(p, 'M15 -28 L33 -39 L33 31 L15 43 Z', '#9baea9', 1.8, '#263c41');
  path(p, 'M-30 -38 L15 -28 L15 43 L-30 30 Z', '#ced5c9', 2, '#3b5052');
  path(p, 'M-26 -33 L12 -25 V8 L-26 1 Z', '#83979a', 1, '#172832');
  for (let i = 0; i < 2; i++) {
    const y = 5 + i * 11;
    path(p, 'M-25 ' + y + ' l34 8 v8 l-34 -8 z', '#788b89', 1, '#263c40');
    path(p, 'M-17 ' + (y + 6) + ' l17 4', '#9ea99b', 1.8);
    circle(p, 4, y + 10, 1.4, gold);
  }
  for (let i = 0; i < 5; i++)
    path(p, 'M' + (19 + i * 2.4) + ' ' + (-20 - i * 1.4) + ' v19', '#758882', 0.9);
}
export function documentArt(p) {
  path(p, 'M-27 -34 H12 L27 -19 V34 H-27 Z', ink, 2.2, '#294152');
  path(p, 'M12 -34 V-19 H27 M-17 -15 H2 M-17 -6 H17 M-17 3 H8', '#a2bdcc', 1.6);
}
export function seal(p, color = gold) {
  const pts = Array.from({ length: 24 }, (_, i) => {
    const r = i % 2 ? 10 : 12,
      a = (i * Math.PI) / 12;
    return [r * Math.cos(a), r * Math.sin(a)].join(' ');
  });
  path(p, 'M' + pts.join(' L') + ' Z', color, 1.4, '#263743');
  circle(p, 0, 0, 7.4, 'none', color, 1.2);
  path(p, 'M-3 0 l2.2 2.5 l4 -5', color, 1.5);
}
export function key(p, kind) {
  const priv = kind === 'private',
    c = priv ? gold : blue;
  path(
    p,
    priv
      ? 'M-34 -4 L-25 -15 L-12 -14 L-4 -5 H28 L34 0 L29 6 H23 V11 H17 V6 H11 V9 H5 V5 H-5 L-13 15 H-25 L-34 6 Z'
      : 'M-34 0 Q-33 -15 -19 -15 Q-9 -15 -4 -6 H29 L34 0 L29 6 H22 V11 H16 V6 H9 V9 H3 V5 H-4 Q-9 15 -20 15 Q-33 14 -34 0 Z',
    c,
    2.4,
    priv ? '#654b30' : '#284e62'
  );
  circle(p, -21, 0, 5, '#172630', c, 1.6);
  path(p, 'M-3 -1 H24', c, 1.2);
}
export function byte(p) {
  words(p, 0, 10, 'A', 45, gold, 'display');
}
export function lock(p) {
  path(p, 'M-10 -4 V-12 Q-10 -25 0 -25 Q10 -25 10 -12 V-4', blue, 3);
  path(p, 'M-15 -5 H15 V18 H-15 Z', blue, 2, '#24485a');
  circle(p, 0, 5, 2.5, blue);
  path(p, 'M0 7v4', blue, 2);
}
export function eye(p) {
  path(p, 'M-21 0 Q0 -23 21 0 Q0 21 -21 0 Z', ink, 2, '#243641');
  circle(p, 0, 0, 5, ink);
}
