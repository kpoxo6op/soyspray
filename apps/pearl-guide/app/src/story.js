// Stage 0 as seven chapters of short beats. Each beat has one caption, a camera, optional labels and an act(u, k)
// that poses the cast for progress u (0..1) or k seconds into the beat. Nothing keeps state between frames:
// every frame resets the cast and replays the chapter up to the playhead, so scrubbing and rewinding are exact.

import { Vector3 } from 'three';
import { clamp, drop, easeIn, easeInOut, easeOut, lerp, mix3, smooth, span } from './anim.js';
import { buildTimeline as timelineOf } from './director.js';
export { makeDirector } from './director.js';
import { PARK_AT, PURGE_AT } from './p1s.js';

const MM = 0.001;
const TAU = Math.PI * 2;
const v3 = (x, y, z) => new Vector3(x, y, z);

// ---------------------------------------------------------------- shared positions (metres, bench top y = 0)
const MAT_Y = 0.002;
const FLOAT_Y = 0.9; // Pearl's pod floor while it floats in chapter 1
const BAL_C = 0.3183; // balloon centre above the pod floor (pearl.glb)
const BAL_R = 0.28;
const PLATE = { x: 0, z: 0, top: 0.0012 };
const PRINT_AT = {
  print_shell: [-0.07, -0.05],
  print_collar: [0.03, -0.05],
  print_tail: [0.1, -0.05],
  print_hatch: [-0.07, 0.05],
  print_duct: [0.0, 0.055],
  print_duct2: [0.05, 0.055],
};
const TANK = [0.4, -0.12];
const NOZZLE = [TANK[0] + 0.078, 0.428, TANK[1]];
const SCALE_AT = [-0.16, 0.06];
const SWITCH_LEVER = [-0.006, -0.0032, 0.0018]; // the switch lever's tip under the hatch (pod_v3.SWITCH_X)

const spin = (t, rps = 7) => (t * rps * TAU) % TAU;

function cupOnThread(S, top, cupY) {
  S.a('thread').show().obj.userData.setEnds(top, v3(top.x, cupY + 81 * MM, top.z));
  S.a('cup').show().at(top.x, cupY, top.z);
}

// ---------------------------------------------------------------- chapter 1
const meet = {
  id: 'meet',
  title: 'Meet Pearl',
  goal: 'The single-orb design and what you can test without power.',
  work: '1 min',
  bench: false,
  setup(S, k) {
    S.internals(false);
    S.a('coins').show(0);
    const yaw = 0.42 + 0.22 * Math.sin(k * 0.21);
    S.a('pearl').show().at(0, FLOAT_Y + 0.006 * Math.sin(k * 1.1), 0).turn(yaw);
    for (const p of ['propL', 'propR', 'propT']) S.a(p).spin(spin(S.t));
  },
  beats: [
    {
      d: 9,
      text: 'Pearl is a design for an indoor camera blimp. The white orb should inflate to about 56 cm across.',
      cam: { p: [1.1, 0.74, 1.3], t: [0, 1.13, 0], fov: 32 },
      cam2: { p: [0.98, 0.8, 1.38], t: [0, 1.13, 0], fov: 32 },
    },
    {
      d: 9,
      text: 'Find the forward camera, two steering fans and rear lift fan. This is a model. Flight is untested.',
      cam: { minAspect: 1.25, p: [0.21, 0.865, 0.2], t: [-0.004, 0.918, 0], fov: 30 },
      labels: (S) => [
        { id: 'cam', text: 'camera', at: S.node('pearl', 'A pod camera'), side: 'r' },
        { id: 'fanR', text: 'side fan', at: S.node('pearl', 'A pod side fan R'), side: 'b' },
        { id: 'fanL', text: 'side fan', at: S.node('pearl', 'A pod side fan L'), side: 'l' },
        { id: 'lift', text: 'lift fan', at: S.node('pearl', 'A pod lift fan'), side: 'l' },
        { id: 'lock', text: 'twist lock', at: S.node('pearl', 'A pod twist lock'), side: 't' },
      ],
    },
    {
      d: 8,
      text: 'Leave the trim pocket empty. A stopped fan cannot guarantee descent. Keep the orb tethered.',
      cam: { minAspect: 1.23, p: [0.13, 0.82, 0.21], t: [-0.012, 0.904, 0], fov: 30 },
      act(S, u) {
        const o = smooth(span(u, 0.1, 0.4)) * (1 - smooth(span(u, 0.86, 1))); // opens, then shuts again
        S.a('hatch').at(0, -0.016 * o, 0);
        if (u < 1) S.internals(o > 0);
      },
      labels: (S, u) => (u > 0.35 && u < 0.86 ? [{ id: 'coins', text: 'trim pocket', at: S.node('coins'), side: 'l' }] : []),
    },
    {
      d: 9,
      text: 'This is the proposed switch position. Leave it empty until the body, travel and motor current are checked.',
      cam: { p: [0.1, 0.8, 0.16], t: [-0.006, 0.9, 0], fov: 28 },
      labels: (S, u) => (u > 0.25 ? [{ id: 'sw', text: 'power switch', at: S.node('hatch', null, SWITCH_LEVER), side: 'b', strong: true }] : []),
    },
    {
      d: 9,
      link: {href: 'bench.html', text: 'Open the bench sheet'},
      text: 'Start with loose wire and two resistors in chapter 5. Leave the battery unplugged and the props in the bag.',
      cam: { p: [-0.95, 0.86, 1.42], t: [0, 1.12, 0], fov: 32 },
      cam2: { p: [-0.82, 0.9, 1.5], t: [0, 1.12, 0], fov: 32 },
    },
    {
      d: 9,
      text: "Next, dry-fit the pod. The camera, sensor and powered controls are later work. Helium is optional.",
      cam: { p: [-0.82, 0.9, 1.5], t: [0, 1.12, 0], fov: 32 },
      cam2: { p: [-0.7, 0.95, 1.58], t: [0, 1.12, 0], fov: 32 },
    },
  ],
};

// ---------------------------------------------------------------- chapter 2
const ONLINE = [
  ['balloon_flat', -0.58, 0.0, 0.0006, 0],
  ['scale', -0.4, 0.0, -0.17, 0],
  ['motor1', -0.41, 0.003, -0.05, 0, 0, Math.PI / 2],
  ['motor2', -0.41, 0.003, -0.025, 0, 0, Math.PI / 2],
  ['prop1', -0.335, 0, -0.07, 0],
  ['prop2', -0.3, 0, -0.07, 0.6],
  ['prop3', -0.335, 0, -0.035, 1.1],
  ['prop4', -0.3, 0, -0.035, 1.9],
  ['battery', -0.41, 0, 0.035, 0],
  ['lead1', -0.29, 0.0022, 0.03, 0],
  ['lead2', -0.29, 0.0022, 0.045, 0],
  ['driver1', -0.42, 0, 0.1, 0],
  ['driver2', -0.395, 0, 0.1, 0],
  ['driver3', -0.37, 0, 0.1, 0],
  ['wires', -0.33, 0, 0.1, 0],
  ['stripper', -0.42, 0.004, 0.16, 0],
];
const POSTED = [
  ['stand', 0.06, 0, -0.205, 0],
  ['third_hand', 0.28, 0, -0.2, -0.3],
  ['multimeter', -0.13, MAT_Y, 0.02, 0],
  ['iron', -0.05, MAT_Y + 0.012, -0.08, 0],
  ['solder_tube', -0.04, MAT_Y + 0.0075, -0.035, 0],
  ['flux_pen', -0.04, MAT_Y + 0.007, -0.005, 0],
  ['braid', 0.15, MAT_Y, -0.03, 0],
  ['cutters', -0.04, MAT_Y + 0.004, 0.045, 0],
  ['tweezers', -0.04, MAT_Y + 0.0004, 0.09, 0],
  ['practice_board', 0.14, MAT_Y, 0.05, 0.2],
  ['shrink', 0.14, MAT_Y, 0.105, 0],
];
const OTHER = [
  ['helium_tank', 0.5, 0, -0.16, -0.5],
  ['spool', 0.5, 0, 0.11, 0],
  ['cup', 0.36, 0, 0.02, 0],
  ['coin1', 0.37, 0, 0.16, 0],
  ['coin2', 0.37, 0.0027, 0.16, 0],
  ['coin3', 0.37, 0.0054, 0.16, 0],
  ['coin4', 0.395, 0, 0.17, 0],
  ['coin5', 0.395, 0.0027, 0.17, 0],
  ['coin6', 0.395, 0.0054, 0.17, 0],
  ['coin7', 0.42, 0, 0.16, 0],
  ['coin8', 0.42, 0.0016, 0.16, 0],
];

function lay(S, list, u, stagger = 0.045) {
  list.forEach(([name, x, y, z, ry = 0, rx = 0, rz = 0], i) => {
    const local = clamp((u - i * stagger) / 0.35);
    if (local <= 0) return;
    const { dy, alpha } = drop(local, 0.06);
    S.a(name).show(alpha).at(x, y + dy, z).turn(ry, rx, rz);
  });
}

const buy = {
  id: 'buy',
  title: 'Sort the kit',
  goal: 'Separate practice parts from the future flight hardware.',
  work: '10 minutes',
  bench: true,
  setup(S) {
    S.a('mat').show(0);
  },
  beats: [
    {
      d: 9,
      text: 'Set aside one of five driver boards and one of four 0610 motors. Only a sample is shown.',
      cam: { minAspect: 1.35, p: [-0.42, 0.62, 0.42], t: [-0.43, 0, -0.01], fov: 32 },
      act(S, u) {
        lay(S, ONLINE, u * 1.15, 0.04);
      },
      labels: (S, u) =>
        u > 0.7
          ? [
              { id: 'b', text: 'practice board', at: S.node('driver1'), side: 'l' },
              { id: 's', text: '0.01 g scale', at: S.node('scale'), side: 't' },
              { id: 'm', text: 'motors and props', at: S.node('motor2'), side: 'r' },
              { id: 'bat', text: '1S battery', at: S.node('battery'), side: 'r' },
            ]
          : [],
    },
    {
      d: 10,
      text: 'Find the pen iron, stable metal stand, meter, 28 AWG wire and Jaycar holder. Leave the loose magnetic arms aside.',
      cam: { minAspect: 1.3, p: [0.03, 0.74, 0.62], t: [0.04, 0, -0.06], fov: 32 },
      act(S, u) {
        lay(S, ONLINE, 1);
        S.a('mat').show(smooth(u * 3));
        lay(S, POSTED, u * 1.12, 0.045);
      },
      labels: (S, u) =>
        u > 0.75
          ? [
              { id: 'pen', text: 'pen iron', at: S.node('iron'), side: 't' },
              { id: 'mm', text: 'multimeter', at: S.node('multimeter'), side: 'l' },
              { id: 'kit', text: '28 AWG', at: S.node('wires'), side: 'r' },
              { id: 'th', text: 'holder', at: S.node('third_hand'), side: 't' },
            ]
          : [],
    },
    {
      d: 10,
      text: 'Save the tank for the optional lift test. Use existing filament for fit checks. No switch needed for practice.',
      cam: { p: [0.56, 0.86, 0.98], t: [0.42, 0.12, -0.03], fov: 32 },
      act(S, u) {
        lay(S, ONLINE, 1);
        S.a('mat').show();
        lay(S, POSTED, 1);
        lay(S, OTHER, u * 1.2, 0.05);
      },
      labels: (S, u) =>
        u > 0.6
          ? [
              { id: 'he', text: 'helium', at: S.node('helium_tank'), side: 'l' },
              { id: 'pla', text: 'matte white PLA', at: S.node('spool'), side: 'r' },
            ]
          : [],
    },
    {
      d: 9,
      text: 'Check off your parts in Kit. Two 10 kΩ resistors, scrap wire and a meter are enough for the first cold test.',
      cam: { minAspect: 1.5, p: [0.02, 1.3, 1.18], t: [0.02, 0.06, -0.06], fov: 34 },
      act(S) {
        lay(S, ONLINE, 1);
        S.a('mat').show();
        lay(S, POSTED, 1);
        lay(S, OTHER, 1);
      },
      check: true,
    },
  ],
};

// ---------------------------------------------------------------- chapter 3
// The P1S stands where the mat was. Beats write what they want into S.L; after() applies it once per frame, so
// the filament and PTFE tube are rebuilt only when something they follow has moved.
const BED_PRINT = 280.6; // bed top (mm) for the first layer: the nozzle tip less the plate and one layer
const DUCT_H = 0.012; // the side duct prints 12 mm tall
const p1sOf = (S) => S.a('p1s').obj.userData.p1s;
const coilOf = (S) => S.a('petg_coil').obj.userData.coil;
const READY = { title: 'Ready', line: 'External spool', buttons: ['Load', 'Unload'], sel: null };

const loadPrinter = {
  id: 'load',
  title: 'Load the printer',
  goal: 'Feed the leftover PETG into your P1S and print one side duct.',
  work: '30 min, plus 18 minutes of printing',
  bench: true,
  setup(S) {
    S.a('mat').show(0);
    S.a('p1s').show().at(0, 0, 0);
    S.L = { door: 0, head: [...PARK_AT], bed: 150, feed: 0, purge: 0, route: 0, coil: 0, plate: null, duct: null, screen: READY };
  },
  after(S) {
    const L = S.L;
    const P = p1sOf(S);
    P.door(L.door);
    P.bed(L.bed);
    P.head(L.head[0], L.head[1]);
    P.feed(L.feed);
    P.purge(L.purge);
    P.screen(L.screen);
    if (L.coil) {
      const c = typeof L.coil === 'number' ? { alpha: L.coil, dy: 0 } : L.coil;
      S.a('petg_coil').show(c.alpha).at(0, c.dy, 0);
      coilOf(S).route(L.route);
    }
    const plate = L.plate === 'bed' ? [0, L.bed * MM, 0, 0] : L.plate;
    if (plate) {
      S.a('plate').show().at(plate[0], plate[1], plate[2]).turn(0, 0, plate[3]);
      if (L.duct) S.a('petg_duct').show(L.duct.alpha ?? 1).at(plate[0], plate[1] + PLATE.top + (L.duct.dy ?? 0), plate[2]);
      if (L.duct?.clip != null) S.clip(plate[1] + PLATE.top + L.duct.clip);
    }
  },
  beats: [
    {
      d: 10,
      text: 'Use the external spool on the P1S. Filament goes in by hand, through the PTFE tube at the back, to the toolhead.',
      cam: { p: [-0.74, 1.06, -0.84], t: [-0.03, 0.29, -0.06], fov: 32 },
      cam2: { p: [-0.66, 1.1, -0.9], t: [-0.03, 0.29, -0.06], fov: 32 },
      labels: (S) => {
        const a = p1sOf(S).anchors;
        return [
          { id: 'tube', text: 'PTFE tube', at: a.inlet, side: 'l' },
          { id: 'head', text: 'toolhead', at: a.head, side: 't' },
          { id: 'chute', text: 'purge chute', at: a.chute, side: 'l' },
        ];
      },
    },
    {
      d: 9,
      text: 'Check the length needed for the slice and purge. Keep the PETG free to feed without tangling.',
      cam: { p: [-0.5, 0.44, -1.02], t: [-0.09, 0.05, -0.33], fov: 32 },
      act(S, u) {
        S.L.coil = drop(clamp(u / 0.35), 0.08);
      },
      labels: (S, u) => (u > 0.45 ? [{ id: 'len', text: 'about 2 m of PETG', at: v3(-0.138, 0.006, -0.326), side: 't', strong: true }] : []),
    },
    {
      d: 8,
      text: 'Snip the end at a slant with side cutters, then straighten the first 10 cm.',
      cam: { p: [0.15, 0.14, -0.29], t: [0.03, 0.0, -0.397], fov: 28 },
      act(S, u) {
        S.L.coil = 1;
        if (u >= 1) return; // the offcut and the cutters are put away
        // the jaws close across the strand 6 mm from its end; the offcut springs off and lands beside it
        const reach = easeInOut(span(u, 0.08, 0.34)) * (1 - easeInOut(span(u, 0.6, 0.85)));
        S.a('cutters').show().at(0.0248, 0.004 + 0.002 * (1 - reach), -0.402 + 0.006 + 0.08 * (1 - reach)).turn(-Math.PI / 2 + 0.25 * (1 - reach));
        const fall = easeOut(span(u, 0.42, 0.62));
        S.a('offcut').show(1 - smooth(span(u, 0.86, 1))).at(0.0278 + 0.012 * fall, 0.0009 + 0.007 * Math.sin(fall * Math.PI), -0.402 - 0.006 * fall).turn(0.2 * fall);
      },
      labels: (S, u) => (u > 0.4 && u < 0.95 ? [{ id: 'snip', text: 'cut at a slant', at: v3(0.025, 0.002, -0.402), side: 't', strong: true }] : []),
    },
    {
      d: 11,
      text: 'Push the end into the PTFE tube at the back. Keep pushing until it stops at the extruder.',
      cam: { p: [-0.7, 0.98, -0.82], t: [-0.06, 0.3, -0.12], fov: 32 },
      act(S, u) {
        S.L.coil = 1;
        S.L.route = easeInOut(span(u, 0.0, 0.3));
        S.L.feed = easeInOut(span(u, 0.32, 0.92));
      },
      labels: (S, u) => {
        const a = p1sOf(S).anchors;
        if (u < 0.35) return [{ id: 'tube', text: 'PTFE tube', at: a.inlet, side: 'l' }];
        return u > 0.9 ? [{ id: 'ext', text: 'stops at the extruder', at: a.head, side: 't', strong: true }] : [];
      },
    },
    {
      d: 9,
      text: 'Choose Load and follow the P1S prompts. Keep clear of the hot nozzle and moving parts.',
      cam: { p: [-0.05, 0.47, 0.52], t: [-0.09, 0.415, 0.2], fov: 26 },
      act(S, u) {
        const heat = span(u, 0.25, 0.9);
        const go = easeInOut(span(u, 0.25, 0.6)); // the toolhead moves over the purge chute while it heats
        S.L.head = [lerp(PARK_AT[0], PURGE_AT[0], go), lerp(PARK_AT[1], PURGE_AT[1], go)];
        if (u < 0.25) S.L.screen = { ...READY, sel: u > 0.1 ? 'Load' : null };
        else S.L.screen = { title: 'Heating', line: 'Load filament', nozzle: lerp(25, 250, smooth(heat)), target: 250, bar: heat };
      },
      labels: (S, u) => (u > 0.9 ? [{ id: 'hot', text: '250 °C', at: p1sOf(S).anchors.screen, side: 't', strong: true }] : []),
    },
    {
      d: 9,
      text: 'When prompted, feed from the back. The extruder grips the PETG and pulls it down to the nozzle.',
      cam: { p: [0.06, 0.8, 0.22], t: [-0.13, 0.35, -0.15], fov: 28 },
      act(S, u) {
        S.L.feed = 1 + easeInOut(span(u, 0.15, 0.85));
        S.L.screen = { title: 'Loading', line: 'Feeding', nozzle: 250, target: 250 };
      },
      labels: (S, u) => (u > 0.2 ? [{ id: 'ext', text: 'extruder', at: p1sOf(S).anchors.head, side: 't' }] : []),
    },
    {
      d: 10,
      text: 'PETG flows out of the nozzle and down the chute. Choose Done, or Retry if nothing comes out.',
      cam: { p: [-0.01, 0.33, 0.5], t: [-0.135, 0.285, -0.14], fov: 24 },
      act(S, u) {
        S.L.purge = u < 1 ? easeOut(span(u, 0.1, 0.7)) : 0;
        S.L.screen = u < 0.7 ? { title: 'Loading', line: 'Purging', nozzle: 250, target: 250 } : { title: 'Purged', line: 'Check the nozzle', nozzle: 250, target: 250, buttons: ['Done', 'Retry'], sel: 'Done' };
      },
      labels: (S, u) => {
        const a = p1sOf(S).anchors;
        const out = [];
        if (u > 0.3 && u < 0.98) out.push({ id: 'purge', text: 'PETG out of the nozzle', at: a.nozzle, side: 'r', strong: true });
        return out;
      },
    },
    {
      d: 10,
      text: 'In Bambu Studio choose Generic PETG under Prepare, and set the external spool to it under Device.',
      cam: { p: [0.2, 0.5, 0.72], t: [0.0, 0.27, -0.01], fov: 30 },
      act(S, u) {
        S.L.screen = { ...READY, line: 'External spool: PETG' };
        S.L.head = [lerp(PURGE_AT[0], PARK_AT[0], easeInOut(span(u, 0.0, 0.4))), lerp(PURGE_AT[1], PARK_AT[1], easeInOut(span(u, 0.0, 0.4)))];
        S.L.bed = lerp(150, BED_PRINT, easeInOut(span(u, 0.05, 0.45)));
        S.L.plate = 'bed';
        S.L.duct = { alpha: 0.25 + 0.2 * smooth(span(u, 0.4, 0.7)) };
      },
      labels: (S, u) => {
        if (u < 0.5) return [];
        const a = p1sOf(S).anchors;
        return [
          { id: 'fil', text: 'Generic PETG', at: S.node('petg_duct'), side: 'r', strong: true },
          { id: 'noz', text: 'nozzle 255 °C', at: a.head, side: 'l' },
          { id: 'bed', text: 'plate 70 °C', at: v3(0.1, BED_PRINT * MM, 0.12), side: 'r' },
        ];
      },
    },
    {
      d: 11,
      text: 'Slice the fit gauge first. Only print this sample duct once you know which bore suits your motor.',
      cam: { p: [0.26, 0.5, 0.66], t: [0.0, 0.285, 0.0], fov: 30 },
      act(S, u, k) {
        S.L.door = easeInOut(span(u, 0.0, 0.2));
        const p = span(u, 0.24, 0.92);
        const h = DUCT_H * easeInOut(p);
        S.L.bed = BED_PRINT - h / MM;
        S.L.plate = 'bed';
        S.L.screen = { title: 'Printing', line: 'Side duct', nozzle: 255, target: 255, bed: 70, bedTarget: 70, bar: p };
        if (u >= 0.95) {
          S.L.duct = { alpha: 1 };
          S.L.head = [...PARK_AT];
          return; // printed: no clipping, toolhead back out of the way
        }
        S.L.duct = { alpha: u < 0.24 ? 0.45 : 1, clip: u < 0.24 ? null : h + 0.0004 };
        if (u >= 0.24) S.L.head = [24 * Math.sin(k * 3.1), 2 + 22 * Math.cos(k * 2.3)];
      },
      labels: (S, u) => (u > 0.06 && u < 0.3 ? [{ id: 'door', text: 'door open', at: p1sOf(S).anchors.door, side: 'r', strong: true }] : []),
    },
    {
      d: 9,
      text: 'Let the plate cool, then lift it out and flex it. The duct pops off.',
      cam: { p: [0.22, 0.56, 1.06], t: [0.0, 0.24, 0.24], fov: 30 },
      cam2: { p: [0.16, 0.42, 0.98], t: [0.0, 0.07, 0.38], fov: 30 },
      act(S, u) {
        const y0 = (BED_PRINT * MM) - DUCT_H;
        S.L.bed = y0 / MM;
        const out = easeInOut(span(u, 0.05, 0.35));
        const down = easeInOut(span(u, 0.35, 0.55));
        const flex = Math.sin(span(u, 0.6, 0.85) * Math.PI);
        S.L.plate = [0, lerp(y0, 0, down), lerp(0, 0.34, out) + 0.06 * down, 0.06 * flex];
        S.L.duct = { dy: 0.01 * Math.sin(span(u, 0.66, 0.88) * Math.PI) };
        S.L.screen = { title: 'Finished', line: 'Side duct', nozzle: 40, target: 0, bed: 35, bedTarget: 0 };
      },
      labels: (S, u) => (u > 0.86 ? [{ id: 'duct', text: 'side duct', at: S.node('petg_duct'), side: 'r', strong: true }] : []),
    },
    {
      d: 9,
      text: 'Choose Unload. Wait for the prompt before pulling from the back. Check the cooled duct for split walls.',
      cam: { p: [0.78, 0.82, 0.95], t: [0.0, 0.2, 0.15], fov: 32 },
      act(S, u) {
        S.L.bed = BED_PRINT - DUCT_H / MM;
        S.L.plate = [0, 0, 0.4, 0];
        S.L.duct = {};
        S.L.feed = 2 * (1 - easeInOut(span(u, 0.05, 0.55)));
        S.L.route = 1 - easeInOut(span(u, 0.55, 0.8));
        S.L.screen = u < 0.55 ? { title: 'Unloading', line: 'Pull it out at the back', nozzle: 250, target: 250 } : READY;
      },
      check: true,
    },
  ],
};

// ---------------------------------------------------------------- chapter 4
const PRINTS = Object.keys(PRINT_AT);

function placePrints(S, alpha = 1) {
  for (const name of PRINTS) {
    const [x, z] = PRINT_AT[name];
    S.a(name).show(alpha).at(PLATE.x + x, PLATE.top, PLATE.z + z);
  }
}

const print = {
  id: 'print',
  title: 'Print the pod',
  goal: 'Six parts on your P1S, weighed and test-fitted.',
  work: '1 evening, plus 4 hours of printing',
  bench: true,
  setup(S) {
    S.a('mat').show(0);
    S.a('plate').show().at(PLATE.x, 0, PLATE.z);
    S.clip(null);
  },
  beats: [
    {
      d: 10,
      text: 'In Bambu Studio choose PLA Matte, the 0.12 mm Fine preset, Arachne walls and tree supports. The files are under Files.',
      cam: { minAspect: 1.44, p: [0.2, 0.3, 0.33], t: [0.01, 0.01, 0.0], fov: 30 },
      act(S, u) {
        placePrints(S, 0.22 + 0.18 * smooth(u * 2));
      },
      labels: (S) => [
        { id: 'sh', text: 'shell', at: S.node('print_shell'), side: 'l' },
        { id: 'cap', text: 'pole cap', at: S.node('print_collar'), side: 't' },
        { id: 'ha', text: 'hatch', at: S.node('print_hatch'), side: 'l' },
        { id: 'du', text: 'side ducts', at: S.node('print_duct2'), side: 'r' },
        { id: 'ta', text: 'lift duct', at: S.node('print_tail'), side: 'r' },
      ],
    },
    {
      d: 10,
      text: 'Preview all layers. Check the thin shell, arm bores and support access. Print one duct before duplicating it.',
      cam: { minAspect: 1.52, p: [0.17, 0.16, 0.24], t: [0.0, 0.015, -0.005], fov: 30 },
      cam2: { minAspect: 1.52, p: [0.22, 0.2, 0.2], t: [0.0, 0.015, -0.005], fov: 30 },
      act(S, u, k) {
        placePrints(S);
        const h = 0.0372 * easeInOut(span(u, 0.05, 0.92));
        if (u >= 0.95) return; // printed: nothing clipped, toolhead parked out of shot
        S.clip(PLATE.top + h);
        // the toolhead hops between parts at the current layer, as a time-lapse would show it
        const stops = PRINTS.map((n) => PRINT_AT[n]);
        const f = (k * 2.2) % stops.length;
        const i = Math.floor(f);
        const a = stops[i];
        const b = stops[(i + 1) % stops.length];
        const w = smooth((f - i) * 1.8);
        S.a('head').show().at(lerp(a[0], b[0], w) + 0.012 * Math.sin(k * 9), PLATE.top + h + 0.0004, lerp(a[1], b[1], w) + 0.01 * Math.cos(k * 7));
      },
    },
    {
      d: 9,
      text: 'Let the plate cool, then flex it and the parts pop off. Pull the supports out of the shell and the cap.',
      cam: { minAspect: 1.52, p: [0.18, 0.2, 0.26], t: [0.0, 0.02, 0.0], fov: 30 },
      act(S, u) {
        placePrints(S);
        const flex = Math.sin(span(u, 0.08, 0.4) * Math.PI);
        S.a('plate').turn(0, 0, 0.06 * flex);
        PRINTS.forEach((n, i) => {
          const hop = Math.sin(span(u, 0.12 + i * 0.06, 0.32 + i * 0.06) * Math.PI);
          const [x, z] = PRINT_AT[n];
          S.a(n).at(PLATE.x + x, PLATE.top + 0.01 * hop, PLATE.z + z);
        });
      },
    },
    {
      d: 8,
      text: 'Weigh each part and write it down. The shell is about 6 g and all six together about 16.5 g.',
      cam: { p: [-0.22, 0.2, 0.3], t: [-0.16, 0.03, 0.06], fov: 30 },
      act(S, u) {
        S.a('plate').show(1 - smooth(u * 4));
        S.a('scale').show().at(SCALE_AT[0], 0, SCALE_AT[1]);
        const sc = S.a('scale').obj.userData;
        const w = easeInOut(span(u, 0.08, 0.4));
        const from = [PLATE.x + PRINT_AT.print_shell[0], PLATE.top, PLATE.z + PRINT_AT.print_shell[1]];
        const to = [SCALE_AT[0], sc.panTop, SCALE_AT[1] + sc.panZ];
        const p = mix3(from, to, w);
        S.a('print_shell').show().at(p[0], p[1] + 0.05 * Math.sin(w * Math.PI), p[2]);
        sc.setReading(u > 0.45 ? '6.31' : '0.00');
        for (const n of PRINTS) if (n !== 'print_shell') S.a(n).show(1 - smooth(u * 3));
      },
      labels: (S, u) => (u > 0.5 ? [{ id: 'w', text: 'example 6.31 g', at: S.node('scale'), side: 'r', strong: true }] : []),
    },
    {
      d: 9,
      text: 'Backlight the shell. Look for gaps around the arm sockets and roof. Reprint split or missing walls.',
      cam: { p: [0.0, 0.16, 0.34], t: [0.0, 0.14, 0.0], fov: 30 },
      act(S, u) {
        S.a('lamp').show(smooth(u * 3)).at(0, 0.15, -0.16);
        S.a('print_shell').show().at(0, 0.12, 0.0).turn(0.3 * Math.sin(u * 2.4), -0.25, 0);
        S.glow('print_shell', u < 1 ? 0.9 * smooth(span(u, 0.1, 0.4)) : 0);
      },
    },
    {
      d: 9,
      text: "Line up the two lugs with the slots. Lower the cap and turn it 25° anticlockwise from above. Stop if it binds.",
      cam: { p: [0.1, 0.15, 0.19], t: [0.0, 0.035, 0.0], fov: 30 },
      act(S, u) {
        const down = easeInOut(span(u, 0.08, 0.45));
        const twist = easeInOut(span(u, 0.5, 0.7));
        const lift = easeInOut(span(u, 0.78, 1));
        // as on Pearl: the shell hangs from the cap, so the cap goes on top, socket down over the spigot
        S.a('plate').show(0);
        S.a('print_shell').show().at(0, 0.03 * lift, 0);
        S.a('print_collar').show().at(0, lerp(0.1, 0.0305, down) + 0.03 * lift, 0).turn(Math.PI / 7.2 * twist);
      },
      labels: (S, u) => (u > 0.66 && u < 0.95 ? [{ id: 'click', text: '25°', at: v3(0.0, 0.045, 0.036), side: 'r', strong: true }] : []),
    },
    {
      d: 9,
      text: 'Record six masses. Over the mat, check the empty shell stays engaged. A twist alone has no positive catch.',
      cam: { minAspect: 1.14, p: [0.06, 0.3, 0.36], t: [0.02, 0.02, 0.03], fov: 30 },
      act(S) {
        S.a('scale').show().at(SCALE_AT[0], 0, SCALE_AT[1]);
        const layout = { print_hatch: [0.1, -0.01], print_duct: [-0.02, 0.085], print_duct2: [0.035, 0.085], print_tail: [0.1, 0.075] };
        for (const [n, [x, z]] of Object.entries(layout)) S.a(n).show().at(x, 0, z);
        S.a('print_shell').show().at(0, 0, 0);
        S.a('print_collar').show().at(0, 0.0305, 0).turn(Math.PI / 7.2);
        S.a('scale').show(0);
      },
      check: true,
    },
  ],
};

// ---------------------------------------------------------------- chapter 5
const METER = [-0.08, MAT_Y, -0.1];
function probes(S, a, red, black) {
  S.a('multimeter').show().at(...METER);
  const up = 0.03 * (1 - a);
  const tilt = (p, rz) => [p[0], p[1] + 0.0004 + up, p[2], rz];
  const tops = [];
  for (const [n, [x, y, z, rz]] of [['probeR', tilt(red, 0.3)], ['probeB', tilt(black, -0.3)]]) {
    S.a(n).show().at(x, y, z).turn(0, -0.35, rz);
    // the handle's top, 80 mm up the probe after the roll (rz) and the lean back (-0.35)
    tops.push(v3(x - 0.08 * Math.sin(rz), y + 0.08 * Math.cos(rz) * Math.cos(0.35), z - 0.08 * Math.cos(rz) * Math.sin(0.35)));
  }
  const jack = (dx) => v3(METER[0] + dx, METER[1] + 0.036, METER[2] + 0.058); // V and COM sockets on the meter's face
  S.a('cordR').show().obj.userData.setEnds(tops[0], jack(0.0));
  S.a('cordB').show().obj.userData.setEnds(tops[1], jack(-0.018));
}

const points = [-10.16, 0, 10.16].map(x => [x * MM, MAT_Y + .0005, .04]);
const close = { minAspect:1.18,p: [0,.062,.099], t: [0,.006,.04], fov: 32 };
const macro = { p: [.006,.033,.071], t: [0,.005,.04], fov: 32 };
const tag = (text, at, side = 't') => ({ id: text, text, at, side });

function pair(S, gap = 0, joined = false) {
  for (const sign of [-1,1]) {
    S.a(sign < 0 ? 'resA' : 'resB').show().at(sign * (.00508 + gap), MAT_Y + .004, .04);
  }
  if (joined) {
    S.a('wireP').show().at(0, MAT_Y + .0005, .069).turn(Math.PI / 2);
    S.a('jointP').show().at(...points[1]);
  }
}

function heat(S, u, [x,y,z]) {
  const tip = smooth(span(u,.20,.39)) - smooth(span(u,.58,.73));
  const feed = smooth(span(u,.36,.45)) - smooth(span(u,.51,.58));
  if (tip) S.a('iron').show().at(x+.0004+.012*(1-tip),y+.0002+.012*(1-tip),z).turn(-.42,0,.77);
  if (feed) S.a('feed').show().at(x-.0004-.008*(1-feed),y+.0004+.004*(1-feed),z).turn(Math.PI,0,.3);
  const amount = smooth(span(u,.45,.52));
  if (amount) S.a('jointP').show().at(x,y,z).size(amount);
}

function readPair(text, left, right, reading, check = false) {
  return {
    d: 10, text, cam: close, check,
    pose(S,u) {
      pair(S,0,true);
      probes(S,smooth(span(u,.08,.34)),points[left],points[right]);
    },
    labels: (S,u) => u > .35 ? [tag(reading,v3(...points[1]),'b')] : [],
  };
}

const solder = {
  id: 'solder',
  title: 'Make a battery divider',
  goal: 'Practise one driver pad and test two resistors with no power connected.',
  work: 'Start here · no switch or helium',
  bench: true,
  beats: [
    {
      d: 10, text: 'Set the LiPo and USB cable aside. Use only loose parts. If you lack eye protection or a stand, do cold checks only.',
      cam: {minAspect:1.4,p:[.04,.28,.36],t:[0,.01,0],fov:34},
      pose(S) {
        S.a('multimeter').show().at(...METER);
        S.a('wires').show().at(.04,MAT_Y,.04);
        S.a('driver1').show().at(.04,MAT_Y,0);
        pair(S,.006);
      },
      link: { href: 'bench.html', text: 'Open the bench sheet' },
    },
    {
      d: 10, text: 'Follow jack labels on your meter. Black COM, red V/Ω. Select Ω. Touch tips for near zero, separate for open.',
      cam: {p:[-.08,.35,.09],t:[-.08,.025,-.076],fov:36},
      pose(S,u) {
        const gap = .014*smooth(span(u,.42,.61));
        probes(S,1,[-.08-gap,.006,.005],[-.08+gap,.006,.005]);
      },
      labels: (S,u) => [tag(u<.5?'near 0 Ω':'open circuit',v3(-.08,.006,.005))],
    },
    {
      d: 10, text: 'Measure each loose resistor across its legs. Both should be near 10 kΩ. Check the meter prefix before continuing.',
      cam: close,
      pose(S,u) {
        pair(S,.004);
        const x = u < .5 ? -.00908 : .00908;
        probes(S,smooth(span(Math.abs(u-.5),0,.12)),[x-.00508,.003,.04],[x+.00508,.003,.04]);
      },
      labels: (S,u) => [tag('≈ 10 kΩ',v3(u<.5?-.009:.009,.004,.04),'b')],
    },
    {
      d: 10, text: 'Use one spare DRV8833. Record adjacent pad readings first. This example board has a different layout.',
      cam: {p:[.02,.062,.057],t:[0,.004,0],fov:32},
      pose(S) { S.a('driver1').show().at(0,MAT_Y,0); },
      labels: S => [tag('example pad',S.node('driver1','A driver VIN'))],
    },
    {
      d: 10, text: 'Glasses on, fumes drawn away, iron in its stand. Clip the board by bare edges. Strip 2 mm of scrap wire and tin it.',
      cam: {p:[.03,.088,.103],t:[0,.006,0],fov:33},
      pose(S) {
        S.a('driver1').show().at(-.02,MAT_Y,0);
        S.a('wireP').show().at(.034,.0025,.005).turn(Math.PI);
      },
      labels: S => [tag('2 mm',S.a('wireP').obj.userData.copper)],
    },
    {
      d: 10, text: 'Heat pad and wire together. Feed solder to the joint. Remove solder, then iron. Let it cool if it takes over 2 s.',
      cam: {p:[.017,.052,.062],t:[0,.005,0],fov:31},
      pose(S,u) {
        const d = S.a('driver1').show().at(0,MAT_Y,0);
        d.obj.updateMatrixWorld(true);
        const pad = S.node('driver1','A driver VIN').getWorldPosition(new Vector3());
        d.at(-pad.x,MAT_Y,-pad.z);
        S.a('wireP').show().at(.029,pad.y+.0003,0).turn(Math.PI);
        heat(S,u,[0,pad.y,0]);
      },
    },
    {
      d: 10, text: 'Inspect both sides for bridges. Check wire to pad for continuity. Compare adjacent pads with their pre-work readings.',
      cam: {p:[.017,.052,.062],t:[0,.005,0],fov:30},
      pose(S) {
        const d = S.a('driver1').show().at(0,MAT_Y,0);
        d.obj.updateMatrixWorld(true);
        const pad = S.node('driver1','A driver VIN').getWorldPosition(new Vector3());
        d.at(-pad.x,MAT_Y,-pad.z);
        S.a('wireP').show().at(.029,pad.y+.0003,0).turn(Math.PI);
        S.a('jointP').show().at(0,pad.y,0);
      },
    },
    {
      d: 10, text: 'Set the board aside. Bring the two inner resistor legs together. Wrap them around a stripped scrap wire as a tap.',
      cam: close,
      pose(S,u) {
        pair(S,.005*(1-smooth(span(u,0,.36))));
        S.a('wireP').show().at(0,.0025,.069+.018*(1-smooth(span(u,.36,.62)))).turn(Math.PI/2);
      },
      labels: () => [tag('tap',v3(...points[1]),'b')],
    },
    {
      d: 10, text: 'Hold the three ends still in the clips. Solder only the centre. Park the iron, let the joint cool and wash hands.',
      cam: macro,
      pose(S,u) {
        pair(S);
        S.a('wireP').show().at(0,.0025,.069).turn(Math.PI/2);
        heat(S,u,points[1]);
      },
    },
    readPair('With power still out, touch one outside leg and the tap. Expect the first resistor value.',0,1,'≈ 10 kΩ'),
    readPair('Move across to the other half. Near zero means a bypass. Open means a broken path or poor probe contact.',1,2,'≈ 10 kΩ'),
    readPair('Measure end to end. Expect the two readings added together. Label this practice piece and keep it disconnected.',0,2,'≈ 20 kΩ',true),
  ],
};

// ---------------------------------------------------------------- chapter 6
const ORB_MID = [0.0, 0.62, -0.05];
const ORB_LIFT = 0.8; // orb centre while the cup hangs below it

const float = {
  id: 'float',
  title: 'Measure lift if you have helium',
  goal: 'Optional. Skip to the dry fit if you have no tank.',
  work: '30 min, then a minute a day',
  bench: true,
  setup(S) {
    S.a('mat').show(0);
    S.a('helium_tank').show().at(TANK[0], 0, TANK[1]);
  },
  beats: [
    {
      d: 8,
      text: "Secure the tank in a ventilated room. Never inhale helium. Follow its foil nozzle instructions.",
      cam: { p: [0.0, 0.62, 1.3], t: [0.22, 0.22, -0.05], fov: 32 },
      act(S) {
        S.a('balloon_flat').show().at(0.05, 0.0006, 0.02).turn(-Math.PI / 2);
      },
      labels: (S, u) =>
        u > 0.3
          ? [
              { id: 'tab', text: 'fill tab', at: S.node('balloon_flat', null, [0, 0.006, -0.236]), side: 't' },
              { id: 'n', text: 'foil nozzle', at: v3(...NOZZLE), side: 'r' },
            ]
          : [],
    },
    {
      d: 10,
      text: 'Keep hold of the tab. Fill slowly to the maker’s limit. Leave seam wrinkles and stop before the foil feels tight.',
      cam: { p: [0.0, 0.7, 1.75], t: [0.3, 0.55, -0.1], fov: 34 },
      act(S, u) {
        const f = easeOut(span(u, 0.05, 0.85));
        S.a('balloon_flat').show(1 - smooth(span(u, 0.0, 0.15))).at(0.05, 0.0006, 0.02).turn(-Math.PI / 2);
        const s = lerp(0.25, 1, f);
        // the orb grows from the nozzle; the bottom pole stays on it
        S.a('orb').show(smooth(span(u, 0.0, 0.12))).at(NOZZLE[0] - 0.02, NOZZLE[1] + BAL_R * s - 0.01, NOZZLE[2]).size([s, s * lerp(0.55, 1, f), s]).turn(0, 0, -0.5 * (1 - f));
      },
    },
    {
      d: 9,
      text: 'Close the valve per the tank label. Remove the nozzle, tether the orb and measure its widest point.',
      cam: { p: [0.0, 0.62, 1.7], t: [0.0, 0.58, -0.05], fov: 32 },
      act(S, u) {
        const m = easeInOut(span(u, 0.0, 0.35));
        S.a('orb').show().at(lerp(NOZZLE[0] - 0.02, ORB_MID[0], m), lerp(NOZZLE[1] + BAL_R - 0.01, ORB_MID[1], m) + 0.005 * Math.sin(u * 6), lerp(NOZZLE[2], ORB_MID[2], m));
        const d = u < 1 ? smooth(span(u, 0.45, 0.6)) : 0;
        S.a('dim').show(d).at(ORB_MID[0], ORB_MID[1], ORB_MID[2] + BAL_R + 0.03).size([Math.max(d, 0.01), 1, 1]);
      },
      labels: (S, u) => (u > 0.6 ? [{ id: 'w', text: 'about 56 cm', at: v3(ORB_MID[0], ORB_MID[1] + 0.03, ORB_MID[2] + 0.3), side: 't', strong: true }] : []),
    },
    {
      d: 12,
      text: 'Hang a paper cup from the tie point. Add coins then paper scraps until it hangs still with the safety line slack.',
      cam: { p: [0.5, 0.62, 1.62], t: [0.0, 0.52, -0.05], fov: 34 },
      act(S, u, k) {
        // four $2 coins and two 10c coins go in; each one slows the climb until it hangs still
        const coins = ['coin1', 'coin2', 'coin3', 'coin4', 'coin7', 'coin8'];
        const times = [0.18, 0.3, 0.42, 0.54, 0.66, 0.84];
        let rise = 0;
        let vel = 0.012;
        let last = 0;
        for (const tc of times) {
          if (u < tc) break;
          rise += vel * (tc - last);
          vel *= 0.5;
          last = tc;
        }
        rise += vel * Math.max(0, u - last);
        const y = lerp(ORB_MID[1], ORB_LIFT - 0.05, easeInOut(span(u, 0, 0.12))) + rise + 0.003 * Math.sin(k * 1.4) * (u > 0.86 ? 0.3 : 1);
        S.a('orb').show().at(ORB_MID[0], y, ORB_MID[2]);
        const tab = v3(ORB_MID[0], y - BAL_R - 0.012, ORB_MID[2]);
        const cupY = tab.y - 0.3;
        if (u >= 1) return; // the next beat takes the cup down to the scale
        cupOnThread(S, tab, cupY);
        coins.forEach((c, i) => {
          const t0 = times[i];
          if (u < t0 - 0.08) return;
          const f = easeOut(span(u, t0 - 0.08, t0));
          const restY = cupY + 0.002 + i * 0.0026;
          S.a(c).show().at(ORB_MID[0] + (i % 2 ? 0.004 : -0.004), lerp(restY + 0.12, restY, f), ORB_MID[2] + (i % 3) * 0.003);
        });
      },
      labels: (S, u) => (u > 0.88 ? [{ id: 'lv', text: 'hangs still', at: S.node('cup'), side: 'r', strong: true }] : []),
    },
    {
      d: 9,
      text: "Secure the orb. Zero the empty scale. Weigh everything it carried, including thread. This is net lift.",
      cam: { p: [-0.1, 0.22, 0.36], t: [SCALE_AT[0] + 0.03, 0.04, SCALE_AT[1] - 0.03], fov: 32 },
      act(S, u) {
        S.a('scale').show().at(SCALE_AT[0], 0, SCALE_AT[1]);
        const sc = S.a('scale').obj.userData;
        const w = easeInOut(span(u, 0.05, 0.4));
        const px = SCALE_AT[0];
        const pz = SCALE_AT[1] + sc.panZ;
        const cupY = lerp(0.1, sc.panTop, w);
        S.a('cup').show().at(px, cupY, pz);
        ['coin1', 'coin2', 'coin3', 'coin4', 'coin7', 'coin8'].forEach((c, i) => S.a(c).show().at(px + (i % 2 ? 0.004 : -0.004), cupY + 0.002 + i * 0.0026, pz + (i % 3) * 0.003));
        sc.setReading(u > 0.45 ? '52.40' : '0.00');
        S.a('orb').show(1 - smooth(u * 4)).at(ORB_MID[0], ORB_LIFT + 0.2 * u, ORB_MID[2]);
        S.a('thread').show(0);
      },
      labels: (S, u) => (u > 0.5 ? [{ id: 'r', text: 'example 52.40 g', at: S.node('scale'), side: 'r', strong: true }] : []),
    },
    {
      d: 10,
      text: 'Subtract the complete pod and attachment mass from lift. Below 10 g spare, revisit weight before proceeding.',
      cam: { p: [-0.12, 0.2, 0.3], t: [SCALE_AT[0] + 0.02, 0.03, SCALE_AT[1] - 0.02], fov: 32 },
      labels: (S) => [
        { id: 'r', text: '52.40 g lift', at: S.node('scale'), side: 'r', strong: true },
        { id: 'p', text: '38 g estimate · 14.4 g spare', at: S.node('cup'), side: 'l' },
      ],
    },
    {
      d: 9,
      text: 'Log width, lift and room temperature daily for two weeks. Keep the orb secured. No flight test yet.',
      cam: { p: [0.0, 0.66, 1.75], t: [0.0, 0.55, -0.05], fov: 32 },
      act(S, u, k) {
        S.a('scale').show(0);
        for (const c of ['coin1', 'coin2', 'coin3', 'coin4', 'coin7', 'coin8']) S.a(c).show(0);
        S.a('orb').show().at(ORB_MID[0], ORB_LIFT + 0.004 * Math.sin(k), ORB_MID[2]);
        const tab = v3(ORB_MID[0], ORB_LIFT - BAL_R - 0.012, ORB_MID[2]);
        cupOnThread(S, tab, tab.y - 0.3);
      },
      check: true,
    },
  ],
};

// ---------------------------------------------------------------- chapter 7


const wide = {minAspect:1.13,p:[.13,.168,.31],t:[-.014,.044,0],fov:36};
function dryFit(S, side, rear, hatch) {
  S.a('mat').show(0);
  // STL centres sit 8.1 and 3.6 mm from their duct axes. Undo
  // print-bed centring before inserting along the three socket axes.
  const y = .044;
  S.a('print_shell').show().at(0,y,0);
  for (const sign of [1,-1]) {
    const arm = S.a(sign===1?'print_duct':'print_duct2');
    arm.show().at(-.008,y+.013,-sign*(.0439+.019*(1-side))).turn(sign===1?0:Math.PI,0,-sign*Math.PI/2);

  }
  S.a('print_tail').show().at(-.0606-.018*(1-rear),y+.007,0);
  S.a('print_hatch').show().at(-.0015,y-.0005-.026*(1-hatch),0);
}
const spinFan = {
  id: 'spin',
  title: 'Dry-fit the pod',
  goal: 'Match a motor to a duct, route the leads and check the hatch without power.',
  work: 'No battery, glue or props',
  bench: true,
  beats: [
    {
      d: 10, text: 'Print the gauge flat without supports in your duct material. Start at the largest round hole. Never force a motor.',
      cam: {minAspect:1.15,p:[.006,.094,.066],t:[0,.003,0],fov:34},
      pose(S) { S.a('gauge').show().at(0,MAT_Y,0); },
      labels: () => [-19,-9,1].map((x,i)=>tag(['6.0','6.2','6.4 mm'][i],v3(x*MM,.007,0),['l','b','t'][i])),
      link: {href:'bench.html',text:'Choose a fit and download parts'},
    },
    {
      d: 10, text: 'Slide the can in by hand. Choose the smallest free fit. If 6.4 mm binds, stop and check print size and burrs.',
      cam: {minAspect:1.2,p:[.02,.05,.064],t:[0,.01,0],fov:35},
      pose(S,u) {
        S.a('gauge').show().at(0,.012,0);
        S.a('motor_rig').show().at(.001,.025+.010*(1-smooth(span(u,.08,.52))),0).turn(0,Math.PI,0);
      },
    },
    {
      d: 10, text: 'Try both insulated leads together through the 2.6 mm tunnel. If they snag, stop. Keep sleeves outside the arm.',
      cam: {minAspect:1.2,p:[.026,.018,.052],t:[.015,.005,0],fov:30},
      pose(S,u) {
        S.a('gauge').show().at(0,MAT_Y,0);
        for (const [i,n] of ['swRed','swBlack'].entries()) S.a(n).show().at(.0095+.001*i,.0045,.038-.022*smooth(span(u,.08,.68))).turn(Math.PI/2);
      },
      labels: () => [tag('2.6 mm',v3(.010,.0045,.005),'l'),tag('2.8 mm',v3(.016,.0045,.005),'b')],
    },
    {
      d: 10, text: 'Pass scrap wires in from the shell end to check the bore. Feed the real leads from the motor end later.',
      cam: {p:[.028,.085,.084],t:[0,.009,.007],fov:35},
      pose(S,u) {
        S.a('test_duct').show().at(0,MAT_Y,0);
        for (const [i,n] of ['swRed','swBlack'].entries()) S.a(n).show().at(-.0005+.001*i,.006,.060-.023*smooth(span(u,.1,.66))).turn(Math.PI/2);
      },
      labels: () => [tag('arm bore',v3(0,.006,.0278),'r')],
    },
    {
      d: 10, text: 'Support the shell by hand. Align the side arms, both wide rims facing the camera opening. Feed wires before seating.',
      cam: wide,
      pose(S,u) { dryFit(S,smooth(span(u,.12,.78)),0,0); },
      labels: () => [tag('camera',v3(.036,.048,0),'t'),tag('arm',v3(-.004,.057,.027),'b')],
    },
    {
      d: 10, text: 'Slide the lift duct into the rear socket with the wide rim up. Stop at resistance. Check all three joins for cracks.',
      cam: {minAspect:1.35,p:[-.165,.172,.197],t:[-.034,.048,0],fov:36},
      pose(S,u) { dryFit(S,1,smooth(span(u,.12,.72)),0); },
      labels: () => [tag('lift duct',v3(-.057,.063,0))],
    },
    {
      d: 10, text: 'Point the pull tab towards the lift duct. Align the two lip cut-outs with the board stops. Lift the empty hatch.',
      cam: {minAspect:1.3,p:[.096,.03,.137],t:[0,.047,0],fov:37},
      pose(S,u) { dryFit(S,1,1,smooth(span(u,.28,.85))); },
      labels: () => [tag('pull tab',v3(-.038,.043,0),'l')],
    },
    {
      d: 10, text: 'Support the hatch and reopen it. Check for pinched wires. Record the fit. Do not hang the pod or power the motors.',
      cam: wide, check:true,
      pose(S,u) { dryFit(S,1,1,1-smooth(span(u,.24,.7))); },
      link:{href:'bench.html',text:'Record the fit'},
    },
  ],
};

export const CHAPTERS = [meet, buy, loadPrinter, print, solder, float, spinFan];

export const buildTimeline = (chapters = CHAPTERS) => timelineOf(chapters);

export const GUIDE = {
  title: 'Stage 0: before the pod',
  lede: 'Start at chapter 5 with a meter and scrap wire. Chapter 7 fits the pod. Skip helium if you have none.',
};
