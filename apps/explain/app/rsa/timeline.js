// A scene is drawn once, then sampled at any time for pause, replay and reduced motion.
export function fraction(t, a, b) {
  return Math.max(0, Math.min(1, (t - a) / (b - a)));
}
export function ease(v) {
  return v * v * (3 - 2 * v);
}
export function motion() {
  const tracks = [],
    captions = [];
  return {
    say(at, text) {
      captions.push({ at, text });
    },
    cues() {
      return captions.slice();
    },
    caption(t) {
      return captions.filter((c) => c.at <= t).at(-1)?.text;
    },
    track(fn) {
      tracks.push(fn);
    },
    reveal(node, a, b) {
      tracks.push((t) => node.setAttribute('opacity', ease(fraction(t, a, b))));
    },
    move(node, from, to, a, b, lift = 0) {
      tracks.push((t) => {
        const u = ease(fraction(t, a, b)),
          x = from[0] + (to[0] - from[0]) * u,
          y = from[1] + (to[1] - from[1]) * u - 4 * lift * u * (1 - u);
        node.setAttribute('transform', 'translate(' + x + ' ' + y + ')');
      });
    },
    trace(node, a, b) {
      const length = node.getTotalLength();
      node.setAttribute('stroke-dasharray', length + ' ' + (length + 1));
      tracks.push((t) => node.setAttribute('stroke-dashoffset', length * (1 - ease(fraction(t, a, b)))));
    },
    at(t) {
      for (const fn of tracks) fn(t);
    }
  };
}
