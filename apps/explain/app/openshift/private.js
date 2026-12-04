// A personal link carries its key in the fragment, which stays in the browser.
export async function openPrivateNotes() {
  if (!location.hash.startsWith('#notes=')) return false;
  const encoded = location.hash.slice(7);
  history.replaceState(null, '', location.pathname + location.search);
  const reader = document.createElement('main');
  reader.setAttribute('lang', 'ru');
  reader.style.cssText = 'box-sizing:border-box;max-width:51rem;margin:0 auto;padding:clamp(20px,5vw,64px);color:#eaf3ed;background:#17251f;font:17px/1.65 system-ui,sans-serif;overflow-wrap:anywhere';
  document.documentElement.style.cssText = 'overflow:auto;height:auto;background:#17251f';
  document.body.style.cssText = 'display:block;margin:0;overflow:auto;height:auto;background:#17251f';
  document.title = 'Личные заметки · Explain';
  document.body.replaceChildren(reader);
  const back = document.createElement('a');
  back.href = '/openshift/';
  back.style.color = '#a1e8d3';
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
    const heading = document.createElement('h1');
    heading.textContent = notes.title;
    reader.append(heading);
    for (const [i, page] of notes.pages.entries()) {
      const section = document.createElement('details');
      section.open = i === 0;
      section.style.cssText = 'border-top:1px solid #4d6559;padding:16px 0';
      const summary = document.createElement('summary');
      summary.style.cssText = 'font-size:1.15em;font-weight:650;cursor:pointer';
      summary.textContent = page.title;
      section.append(summary);
      const body = document.createElement('div');
      body.style.cssText = 'white-space:pre-wrap;margin-top:12px';
      body.textContent = page.text;
      section.append(body);
      reader.append(section);
    }
    status.remove();
  } catch {
    status.textContent = 'Не удалось открыть заметки. Открой сохранённую личную ссылку ещё раз.';
  }
  return true;
}
