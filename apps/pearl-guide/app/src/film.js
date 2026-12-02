// Rendered film over the 3D stage. A beat may carry `film: { src, from }`: while that beat is on screen, a <video>
// covers the stage and shows the clip from `from` seconds plus the beat's local time, kept in step with the player
// (play, pause, scrub). Films come from the crossing scene or the original Blender lessons.

export function createFilm({ container, base = '' }) {
  const video = document.createElement('video');
  video.className = 'film';
  video.muted = true;
  video.playsInline = true;
  video.preload = 'auto';
  video.setAttribute('aria-hidden', 'true');
  video.hidden = true;
  container.appendChild(video);
  document.body.classList.add('tvui');   // Shared cinema transport and captions.
  // ?stats shows the browser's own playback counters in a corner, to measure smoothness on the TV
  if (/[?&]stats\b/.test(location.search)) {
    const box = document.createElement('div');
    box.style.cssText = 'position:fixed;right:12px;top:60px;z-index:9;font:600 22px monospace;color:#7f7;background:#000c;padding:6px 10px';
    document.body.appendChild(box);
    let lastT = performance.now(), lastF = 0, lastD = 0;
    setInterval(() => {
      const q = video.getVideoPlaybackQuality ? video.getVideoPlaybackQuality() : null;
      const now = performance.now();
      const tot = q ? q.totalVideoFrames : (video.webkitDecodedFrameCount || 0);
      const drop = q ? q.droppedVideoFrames : (video.webkitDroppedFrameCount || 0);
      const fps = ((tot - lastF) * 1000) / (now - lastT);
      box.textContent = `video ${fps.toFixed(1)} fps  dropped ${drop - lastD}/2s  total ${tot}/${drop}  ${video.videoWidth}x${video.videoHeight}`;
      lastT = now; lastF = tot; lastD = drop;
    }, 2000);
  }
  let src = '';
  let previousBeat = null;
  let previousDirection = 0;
  let pendingSeek = true;
  let metadata = false;
  video.addEventListener('loadedmetadata', () => { metadata = true; });
  return {
    seek() { pendingSeek = true; },
    // The decoder is the forward clock, even when it is stalled. Only a user
    // seek or a discontinuous edit moves the decoder's position.
    time(beat) {
      if (pendingSeek || !metadata || video.seeking || video.readyState < 2) return null;
      if (video.ended) return beat.end;
      return Math.min(beat.end, beat.start + video.currentTime - (beat.film.from || 0));
    },
    update(beat, local, direction, speed) {
      const f = beat && beat.film;
      if (!f) {
        if (!video.hidden) {
          video.pause();
          previousBeat = null;
          video.hidden = true;
          document.body.classList.remove('has-film');
        }
        return false;
      }
      const want = base + f.src;
      if (src !== want) {
        src = want;
        metadata = false;
        pendingSeek = true;
        video.src = want;
      }
      if (video.hidden) {
        video.hidden = false;
        document.body.classList.add('has-film');
      }
      const target = (f.from || 0) + local;
      const forward = direction > 0;
      if (previousBeat !== beat) {
        const contiguous = previousBeat && previousBeat.end === beat.start &&
          previousBeat.film.src === f.src &&
          Math.abs((previousBeat.film.from || 0) + previousBeat.d - (f.from || 0)) < .001;
        if (!contiguous) pendingSeek = true;
        previousBeat = beat;
      }
      if (previousDirection < 0 && direction >= 0) pendingSeek = true;
      previousDirection = direction;
      if (forward && video.playbackRate !== speed) video.playbackRate = speed;
      if (!forward && !video.paused) video.pause();
      if (metadata && !video.seeking) {
        // HTML video cannot run backwards. Decode discrete frames while rewinding;
        // scrubbing or pausing lands on the requested frame.
        const tolerance = direction < 0 ? .12 : .04;
        if ((pendingSeek || !forward) && Math.abs(video.currentTime - target) > tolerance) video.currentTime = target;
        pendingSeek = false;
      }
      if (forward && metadata && video.paused && !video.ended) video.play().catch(() => {});
      return true;
    },
    video,
  };
}
