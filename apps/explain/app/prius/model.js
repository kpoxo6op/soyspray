import * as T from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';

// Coordinates in millimetres, with Y up and the cable ties at the back.
export function dock(container) {
  const scene = new T.Scene(),
    camera = new T.OrthographicCamera(-80, 80, 80, -80, 0.1, 800);
  const renderer = new T.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(2, devicePixelRatio));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = T.PCFShadowMap;
  const canvas = renderer.domElement;
  canvas.setAttribute(
    'aria-label',
    'Model of a blue servo above the A/C end of a three-button key. The controller is off the dock.',
  );
  container.append(canvas);
  const controls = new OrbitControls(camera, canvas);
  controls.enablePan = controls.enableZoom = false;
  controls.minPolarAngle = 0.05;
  controls.maxPolarAngle = 1.42;
  function draw() {
    renderer.render(scene, camera);
  }
  controls.addEventListener('change', draw);
  function reset() {
    controls.target.set(41, 11, 52);
    camera.position.set(127, 169, 199);
    controls.update();
  }
  reset();
  const keyLight = new T.DirectionalLight(0xfff9ea, 2.2);
  keyLight.position.set(-45, 180, 100);
  keyLight.target.position.set(41, 0, 50);
  keyLight.castShadow = true;
  Object.assign(keyLight.shadow.camera, { left: -85, right: 85, top: 85, bottom: -85, near: 1, far: 350 });
  keyLight.shadow.mapSize.set(1024, 1024);
  keyLight.shadow.normalBias = 0.13;
  scene.add(keyLight, keyLight.target, new T.HemisphereLight(0xfffcf4, 0xe3d4c2, 1.85));
  const rim = new T.DirectionalLight(0xb2dbff, 2.3);
  rim.position.set(40, 30, -90);
  scene.add(rim);
  function group(parent = scene, x = 0, y = 0, z = 0) {
    const g = new T.Group();
    g.position.set(x, y, z);
    parent.add(g);
    return g;
  }
  function mesh(p, geom, color, x, y, z) {
    const m = new T.Mesh(geom, new T.MeshStandardMaterial({ color, roughness: 0.56 }));
    m.position.set(x, y, z);
    m.castShadow = m.receiveShadow = true;
    p.add(m);
    return m;
  }
  function box(p, c, x, y, z, w, h, d, r = 0.3) {
    return mesh(p, new RoundedBoxGeometry(w, h, d, 3, r), c, x, y, z);
  }
  function disc(p, c, x, y, z, r, h) {
    return mesh(p, new T.CylinderGeometry(r, r, h, 32), c, x, y, z);
  }
  function label(p, txt, x, y, z, w, d, color = '#fff', front = false) {
    const c = document.createElement('canvas');
    c.width = 512;
    c.height = Math.round((512 * d) / w);
    const ctx = c.getContext('2d');
    ctx.fillStyle = color;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.font = 'bold ' + Math.min(c.height * 0.86, 840 / txt.length) + 'px Arial';
    ctx.fillText(txt, 256, c.height / 2 + 1);
    const map = new T.CanvasTexture(c);
    map.colorSpace = T.SRGBColorSpace;
    const panel = new T.Mesh(
      new T.PlaneGeometry(w, d),
      new T.MeshBasicMaterial({ map, transparent: true, depthWrite: false }),
    );
    panel.position.set(x, y, z);
    if (!front) panel.rotation.x = -Math.PI / 2;
    p.add(panel);
  }
  const ivory = 0xf9f5e7,
    coal = 0x222732,
    black = 0x10141b,
    silver = 0xbfc6c8,
    blue = 0x1657be,
    red = 0xec502c;
  const deck = group(),
    motor = group(),
    fob = group(),
    fences = group();
  const floor = new T.Mesh(new T.PlaneGeometry(280, 280), new T.ShadowMaterial({ opacity: 0.15 }));
  floor.rotation.x = -Math.PI / 2;
  floor.position.set(41, -5, 52);
  floor.receiveShadow = true;
  scene.add(floor);
  box(deck, 0x237565, 41, -1.6, 52.5, 82, 3.2, 105, 1.55);
  box(deck, 0x217766, 29.5, 9.5, 12.5, 17, 19, 15, 1);
  for (let i = 0; i < 13; i++) box(deck, 0x9bc5ad, 78, 0.05, 30 + 5 * i, 3, 0.12, 0.52);
  for (let i = 0; i < 10; i++) box(deck, 0x9bc5ad, 29 + 5 * i, 0.05, 98, 0.55, 0.12, 3);
  for (const x of [37.5, 78.5]) box(fences, 0x50aa8d, x, 3, 49, 7, 6, 42, 1);
  box(fences, 0x50aa8d, 58, 3, 78, 22, 6, 7, 1);
  // A rounded rectangular extrusion keeps the broad top flat.
  function shell(c, w, d, y, h) {
    const shape = new T.Shape(),
      r = 10,
      a = w / 2,
      b = d / 2;
    shape.moveTo(-a + r, -b);
    shape.lineTo(a - r, -b);
    shape.quadraticCurveTo(a, -b, a, -b + r);
    shape.lineTo(a, b - r);
    shape.quadraticCurveTo(a, b, a - r, b);
    shape.lineTo(-a + r, b);
    shape.quadraticCurveTo(-a, b, -a, b - r);
    shape.lineTo(-a, -b + r);
    shape.quadraticCurveTo(-a, -b, -a + r, -b);
    const s = mesh(
      fob,
      new T.ExtrudeGeometry(shape, { depth: h, bevelSegments: 5, bevelSize: 1.6, bevelThickness: 1.3 }),
      c,
      58,
      y,
      42,
    );
    s.rotation.x = -Math.PI / 2;
  }
  shell(black, 29, 59, 1.3, 5);
  shell(silver, 29.6, 59.6, 6.7, 0.25);
  shell(coal, 29, 59, 8.3, 5.2);
  disc(fob, black, 51, 15.45, 36, 5.6, 1.8);
  label(fob, 'A/C', 51, 16.41, 36, 9, 4, '#86efff');
  for (const [i, word] of ['OPEN', 'LOCK'].entries()) {
    const z = 49 + i * 11;
    box(fob, black, 58, 14.9, z, 20, 1.8, 10.6, 0.8);
    box(fob, 0x313640, 58, 15.6, z, 19, 1.5, 9.6, 0.7);
    label(fob, word, 58, 16.4, z, 15, 4.2);
  }
  box(fob, silver, 67, 7, 10, 9, 4, 5, 1);
  box(fob, black, 67, 9.1, 10, 6, 0.2, 2);
  label(deck, 'A / C     •     0 1', 41, 0.09, 91, 34, 5, '#e2eee6');
  box(motor, blue, 32.5, 25, 16.5, 23, 12, 23, 0.8);
  box(motor, 0x0c419a, 32.5, 25, 24, 32, 12, 2);
  box(motor, blue, 32.5, 25, 26.5, 23, 12, 3);
  for (const z of [8.5, 16.5]) {
    box(motor, coal, 32.5, 31.5, z, 24.6, 1, 2.6);
    for (const x of [20.6, 44.4]) box(motor, coal, x, 24, z, 0.9, 15, 2.6);
  }
  for (const [color, z, r, h] of [
    [blue, 29.5, 5.9, 3],
    [ivory, 32, 2.4, 3],
    [ivory, 35, 3.7, 4],
    [silver, 37.4, 1.6, 1],
  ]) {
    disc(motor, color, 38, 25, z, r, h).rotation.x = Math.PI / 2;
  }
  const arm = group(motor, 38, 25, 35.5);
  box(arm, ivory, 7.7, 0, 0, 16, 4, 2.2, 1);
  for (let i = 5; i < 13; i += 2.4) disc(arm, 0xb8b5a6, i, 0, 1.12, 0.65, 0.1).rotation.x = Math.PI / 2;
  box(arm, red, 14, -1, 0, 4, 4.5, 3.6, 1);
  arm.rotation.z = -0.32;
  for (const x of [8, 23]) for (const z of [52, 68]) box(deck, 0x0b3a33, x, 0.03, z, 2.5, 0.1, 5);
  for (let i = 0; i < 3; i++) {
    const path = [
      [21, 24 + i * 1.3, 11],
      [10, 18 + i * 1.8, 11],
      [4 + i * 2, 7, 27],
      [10 + i * 2, 2, 50],
      [18 + i * 2, 2, 70],
      [8, 1, 74 + i * 2],
      [-5, 0, 68 + i * 2],
    ];
    mesh(
      motor,
      new T.TubeGeometry(new T.CatmullRomCurve3(path.map((v) => new T.Vector3(...v))), 30, 0.7, 8, false),
      [0x562f1a, 0xd53420, 0xff9623][i],
      0,
      0,
      0,
    );
  }
  new ResizeObserver(() => {
    const w = container.clientWidth,
      h = container.clientHeight;
    if (!w || !h) return;
    const unit = Math.max(151 / w, 144 / h);
    Object.assign(camera, {
      left: (-w * unit) / 2,
      right: (w * unit) / 2,
      top: (h * unit) / 2,
      bottom: (-h * unit) / 2,
    });
    camera.updateProjectionMatrix();
    renderer.setSize(w, h);
    draw();
  }).observe(container);
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const info = document.querySelector('#demoStatus'),
    apart = document.querySelector('#apart');
  let frame = 0;
  function arrange(open) {
    cancelAnimationFrame(frame);
    apart.setAttribute('aria-pressed', String(open));
    apart.textContent = open ? 'Assemble' : 'Pull apart';
    arm.rotation.z = -0.32;
    motor.position.y = open ? 17 : 0;

    fob.position.set(open ? 13 : 0, open ? 11 : 0, open ? 8 : 0);
    fences.position.y = open ? 3 : 0;
    info.textContent = open
      ? 'Blue servo · removable key · three loose guides'
      : 'Model only · Drag to turn the dock.';
    draw();
  }
  apart.onclick = () => arrange(apart.getAttribute('aria-pressed') === 'false');
  document.querySelector('#reset').onclick = () => {
    arrange(false);
    reset();
  };
  document.querySelector('#demo').onclick = () => {
    arrange(false);
    reset();
    const start = performance.now();
    function step(t) {
      const dt = t - start;
      const f = Math.max(0, Math.min(1, dt / 400, (2600 - dt) / 400));
      arm.rotation.z = -0.32 - 0.087 * (reduced.matches ? Number(f > 0.5) : f);
      info.textContent =
        dt < 400
          ? '1 · Move down'
          : dt < 2200
            ? '2 · Hold A/C for 1.8 seconds'
            : dt < 2600
              ? '3 · Release'
              : 'Released · The demo sends no command.';
      draw();
      if (dt < 2600) frame = requestAnimationFrame(step);
    }
    frame = requestAnimationFrame(step);
  };
}
