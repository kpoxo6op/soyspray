const $ = (id) => document.getElementById(id);
export function renderGuide({ chapters, key, short, contents }) {
  const digits = (i) => String(i + 1).padStart(2, '0');
  $('chapters').innerHTML = chapters
    .map(
      ({ id, title, section }, i) =>
        `<section id="${id}"><div class="kicker">${digits(i)} &nbsp; / &nbsp; ${section}</div><h2>${title}</h2>${contents[i]}
<div class="end"><button class="tick" aria-pressed="false">Mark complete</button>${chapters[i + 1] ? `<a href="#${chapters[i + 1].id}">${short[i + 1]} →</a>` : '<a href="#top">Back to top ↑</a>'}</div></section>`,
    )
    .join('');
  $('map').innerHTML = chapters
    .map(({ id }, i) => `<a href="#${id}"><span>${digits(i)}</span> ${short[i]}</a>`)
    .join('');
  const links = [...$('map').children];
  const ticks = [...document.querySelectorAll('.tick')];
  let done = new Set();
  function load() {
    try {
      done = new Set(JSON.parse(localStorage.getItem(key) || '[]'));
    } catch {}
    update();
  }
  function update() {
    let n = 0;
    ticks.forEach((button, i) => {
      const checked = done.has(chapters[i].id);
      n += Number(checked);
      button.setAttribute('aria-pressed', String(checked));
      button.textContent = checked ? '✓ Complete' : 'Mark complete';
      links[i].firstElementChild.textContent = checked ? '✓' : digits(i);
    });
    $('progress').textContent = n + ' of ' + chapters.length + ' complete';
  }
  ticks.forEach(
    (button, i) =>
      (button.onclick = () => {
        const id = chapters[i].id;
        if (done.has(id)) done.delete(id);
        else done.add(id);
        try {
          localStorage.setItem(key, JSON.stringify([...done]));
        } catch {}
        update();
      }),
  );
  load();
  window.addEventListener('storage', load);
  function section() {
    let active = -1;
    chapters.forEach(({ id }, i) => {
      if ($(id).getBoundingClientRect().top < innerHeight * 0.4) active = i;
    });
    links.forEach((link, i) => link.classList.toggle('active', i === active));
  }
  window.addEventListener('scroll', section, { passive: true });
  section();
  if (chapters.some((c) => '#' + c.id === location.hash))
    requestAnimationFrame(() => $(location.hash.slice(1)).scrollIntoView());
}
