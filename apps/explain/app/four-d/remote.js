// TV remotes send directional keys and OK. Follow the actual screen layout, including
// the mobile gallery's reordered position. Native Tab navigation remains available.
export function remoteControls({ model, slider, tour, orbit, toggleMotion }) {
  let orbiting = false;
  const hint = document.getElementById('orbit-hint');
  function orbitMode(on) {
    orbiting = on;
    model.setAttribute('aria-pressed', String(on));
    hint.textContent = on ? 'Arrows to orbit · OK to finish' : 'Drag to orbit · OK for arrow controls';
  }
  model.addEventListener('blur', () => orbitMode(false));
  const direction = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
  function nextControl(current, x, y) {
    const box = current.getBoundingClientRect();
    let best = null,
      shortest = Infinity;
    for (const el of document.querySelectorAll('a[href],button,input,[tabindex="0"]')) {
      if (el === current || !el.getClientRects().length) continue;
      const other = el.getBoundingClientRect();
      const dx = (other.left + other.right - box.left - box.right) / 2;
      const dy = (other.top + other.bottom - box.top - box.bottom) / 2;
      const ahead = x * dx + y * dy;
      if (ahead < 1) continue;
      const off = x
        ? Math.max(0, box.top - other.bottom, other.top - box.bottom)
        : Math.max(0, box.left - other.right, other.left - box.right);
      const cost = ahead + off * 5 + Math.abs(x ? dy : dx) * 0.22;
      if (cost < shortest) {
        shortest = cost;
        best = el;
      }
    }
    best?.focus();
  }
  document.addEventListener('keydown', (e) => {
    const active = document.activeElement;
    if (e.key === 'MediaPlayPause' || (e.key === ' ' && active === document.body)) {
      e.preventDefault();
      if (!e.repeat) toggleMotion();
      return;
    }
    if (active === model && ['Enter', ' ', 'Escape'].includes(e.key)) {
      e.preventDefault();
      if (!e.repeat) orbitMode(e.key === 'Escape' ? false : !orbiting);
      return;
    }
    const delta = direction[e.key];
    if (!delta) return;
    if (active === slider && delta[0]) return;
    e.preventDefault();
    if (!active || active === document.body) {
      tour.focus();
      return;
    }
    if (active === model && orbiting) orbit(...delta);
    else nextControl(active, ...delta);
  });
  if (new URLSearchParams(location.search).has('tour')) tour.focus({ preventScroll: true });
}
