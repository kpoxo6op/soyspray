// Transform only authored prose. Keep original inline elements so links, emphasis,
// glossary notes and their event handlers survive repeated layout changes.
const prose = '.passage, .aside, .idea, .carry, .ex, .q li > span, .words dd > .meaning, .glossary dd > p, .shelf-book > .src';
const originals = new Map();
const negative = /^(?:not|never|no|nor|nothing|neither|nobody|none|cannot|\p{L}+n['’]t|не|нет|ни|никогда|ничто|ничего|никто|никого|никак|нельзя)$/iu;
const connector = /^(?:if|then|but|because|although|unless|when|while|yet|and|or|so|however|если|то|но|ведь|хотя|когда|пока|или|и|а|поэтому|чтобы|что|потому)$/iu;
const subordinate = /^(?:if|but|because|although|unless|when|while|yet|если|но|хотя|когда|пока|чтобы|поэтому|потому)$/iu;
let stylesheet;

function partsOf(nodes) {
 const parts = [];
 for (const node of nodes) {
  if (node.matches?.('.mn') && parts.length) {
   parts.at(-1).note = node;
  } else if (node.nodeType === Node.TEXT_NODE || node.matches?.('.lead')) {
   for (const text of node.textContent.match(/\s+|\S+/gu) ?? []) parts.push({text});
  } else {
   parts.push({text:node.textContent, node});
  }
 }
 return parts;
}

function formatParagraph(paragraph) {
 const nodes = [...paragraph.childNodes];
 const parts = partsOf(nodes);
 const text = parts.map(part => part.text).join('');
 const language = paragraph.closest('[lang]').lang;
 const starts = new Set();
 if (typeof Intl.Segmenter === 'function') {
  for (const sentence of new Intl.Segmenter(language, {granularity:'sentence'}).segment(text)) {
   starts.add(sentence.index);
  }
 }
 const lines = document.createDocumentFragment();
 let line, length = 0, offset = 0, previous = '', number = 0;
 for (const part of parts) {
  const word = part.text.match(/^([^\p{L}\p{N}]*)([\p{L}\p{N}]+(?:['’][\p{L}]+)*)([^\p{L}\p{N}]*)$/u);
  const key = word?.[2] ?? '';
  const space = !part.text.trim();
  const sentence = starts.has(offset) || (!starts.size && /[.!?…][’”»)]*$/u.test(previous));
  const clause = /[;:][’”»)]*$/u.test(previous) || (length >= 18 && (subordinate.test(key) || (previous.endsWith(',') && (connector.test(key) || length >= 35))));
  if (!line || (!space && (sentence || clause))) {
   line = document.createElement('span');
   line.className = 'code-line' + (number && !sentence ? ' clause' : '');
   line.dataset.line = ++number;
   lines.append(line);
   length = 0;
  }
  const color = negative.test(key) ? 'negation' : connector.test(key) ? 'connector' : /^\p{N}+$/u.test(key) ? 'number' : '';
  if (part.node) line.append(part.node);
  else if (color) {
   const token = document.createElement('span');
   token.className = 'syntax-' + color;
   token.textContent = key;
   line.append(word[1], token, word[3]);
  } else line.append(part.text);
  if (part.note) line.append(part.note);
  offset += part.text.length;
  length += part.text.length;
  if (!space) previous = part.text;
 }
 originals.set(paragraph, nodes);
 paragraph.replaceChildren(lines);
 paragraph.classList.add('code-prose');
}

export function render(enabled) {
 if (enabled && !originals.size) {
  if (!stylesheet) {
   stylesheet = document.createElement('link');
   stylesheet.rel = 'stylesheet';
   stylesheet.href = document.querySelector('#code-format').dataset.css;
   document.head.append(stylesheet);
  }
  document.querySelectorAll(prose).forEach(formatParagraph);
 } else if (!enabled) {
  for (const [paragraph, nodes] of originals) {
   paragraph.replaceChildren(...nodes);
   paragraph.classList.remove('code-prose');
  }
  originals.clear();
 }
}
