import './private.css';

// Keep the original text and whitespace while giving its paragraphs semantic roles.
function renderPassage(article, text) {
  const passage = document.createDocumentFragment();
  const blocks = text.split(/(\n\n+)/);
  blocks.forEach((block, index) => {
    if (index % 2) {
      passage.append(block);
      return;
    }
    const lines = block.split('\n');
    const group = document.createElement('section');
    lines.forEach((line, lineIndex) => {
      if (lineIndex) group.append('\n');
      const isPrompt = lineIndex === 0 && lines.length > 1 && /^(?:\d+[.)]\s*)?[“"]/.test(line);
      const isSubheading = lineIndex === 0 && lines.length === 1 && line.length < 65 && !/[.!?։:]$/.test(line);
      const element = document.createElement(isPrompt || isSubheading ? 'h2' : 'p');
      if (index === 0) element.className = 'personal-source';
      element.textContent = line;
      group.append(element);
    });
    passage.append(group);
  });
  article.replaceChildren(passage);
}

// A personal link carries its key in the fragment, which stays in the browser.
export async function openPrivateNotes() {
  if (!location.hash.startsWith('#notes=')) return false;
  const encoded = location.hash.slice(7);
  history.replaceState(null, '', location.pathname + location.search);
  const reader = document.createElement('main');
  reader.className = 'personal-reader';
  reader.setAttribute('lang', 'ru');
  document.documentElement.classList.add('personal-reading');
  document.title = 'Личные заметки · Explain';
  document.body.replaceChildren(reader);
  const back = document.createElement('a');
  back.href = '/openshift/';
  back.className = 'personal-back';
  back.textContent = '← К разбору OpenShift';
  reader.append(back);
  const status = document.createElement('p');
  status.setAttribute('role', 'status');
  status.textContent = 'Открываю заметки…';
  reader.append(status);
  try {
    if (!/^[A-Za-z0-9_-]{43}$/.test(encoded)) throw new Error();
    const raw = Uint8Array.from(atob(encoded.replaceAll('-', '+').replaceAll('_', '/') + '='), c => c.charCodeAt(0));
    const key = await crypto.subtle.importKey('raw', raw, 'AES-GCM', false, ['decrypt']);
    const response = await fetch('/openshift/personal/pages.bin', {cache:'no-store', credentials:'same-origin', redirect:'error'});
    if (!response.ok) throw new Error();
    const sealed = new Uint8Array(await response.arrayBuffer());
    const clear = await crypto.subtle.decrypt({name:'AES-GCM', iv:sealed.slice(0,12)}, key, sealed.slice(12));
    const notes = JSON.parse(new TextDecoder().decode(clear));
    const nav = document.createElement('nav');
    nav.className = 'personal-index';
    nav.setAttribute('aria-label', 'Разделы заметок');
    const label = document.createElement('label');
    label.htmlFor = 'personal-chapters';
    label.textContent = 'Оглавление';
    const select = document.createElement('select');
    select.id = label.htmlFor;
    notes.pages.forEach((page, index) => select.add(new Option(page.title, String(index))));
    nav.append(label, select);
    const context = document.createElement('p');
    context.className = 'personal-context';
    context.textContent = notes.title;
    const heading = document.createElement('h1');
    heading.tabIndex = -1;
    const article = document.createElement('article');
    article.className = 'personal-text';
    const footer = document.createElement('nav');
    footer.className = 'personal-turn';
    footer.setAttribute('aria-label', 'Переход по главам');
    const previous = document.createElement('button');
    previous.textContent = '← Назад';
    const next = document.createElement('button');
    next.textContent = 'Дальше →';
    footer.append(previous, next);
    reader.append(nav, context, heading, article, footer);
    function show(index, focusHeading) {
      const page = notes.pages[index];
      select.selectedIndex = index;
      heading.textContent = page.title;
      previous.disabled = index === 0;
      next.disabled = index === notes.pages.length - 1;
      renderPassage(article, page.text);
      if (focusHeading) {
        heading.focus({ preventScroll: true });
        window.scrollTo(0, 0);
      }
    }
    select.addEventListener('change', () => show(select.selectedIndex, true));
    previous.addEventListener('click', () => show(select.selectedIndex - 1, true));
    next.addEventListener('click', () => show(select.selectedIndex + 1, true));
    show(0, false);
    status.remove();
  } catch {
    status.textContent = 'Не удалось открыть заметки. Открой сохранённую личную ссылку ещё раз.';
  }
  return true;
}
