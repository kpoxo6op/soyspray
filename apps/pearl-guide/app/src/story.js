import { Vector3 } from 'three';
import { easeInOut, easeOut, lerp, smooth, span } from './anim.js';
import { buildTimeline as timelineOf } from './director.js';
export { makeDirector } from './director.js';
const MM = 0.001;
const TAU = Math.PI * 2;
const v3 = (x, y, z) => new Vector3(x, y, z);

const MAT_Y = 0.002;
const FLOAT_Y = 0.9; // Pearl's pod floor while it floats in chapter 1

const BAL_R = 0.28;
const TANK = [0.4, -0.12];
const NOZZLE = [TANK[0] + 0.078, 0.428, TANK[1]];
const SCALE_AT = [-0.16, 0.06];
const spin = (t, rps = 7) => (t * rps * TAU) % TAU;

function cupOnThread(S, top, cupY) {
    S.a('thread')
        .show()
        .obj.userData.setEnds(top, v3(top.x, cupY + 81 * MM, top.z));
    S.a('cup').show().at(top.x, cupY, top.z);
}

const meet = {
    id: 'meet',
    preview: true,
    title: 'Meet Pearl',
    goal: 'One orb, two steering motors and a lift motor.',
    work: 'Design preview',
    bench: false,
    setup(S, k) {
        S.internals(false);
        S.a('coins').show(0);
        const yaw = 0.42 + 0.22 * Math.sin(k * 0.21);
        S.a('pearl')
            .show()
            .at(0, FLOAT_Y + 0.006 * Math.sin(k * 1.1), 0)
            .turn(yaw);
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
    ],
};
const step = (text, cam, pose, labels) => ({ text, cam, pose, labels, d: Math.ceil(text.length / 14) + 2 });
function lesson(id, title, goal, work, beats, bench = true) {
    beats.at(-1).check = true;
    return { id, title, goal, work, beats, bench };
}
const action = (u) => smooth(span(u, 0.14, 0.72));
const table = { minAspect: 1.21, p: [0, 0.315, 0.15], t: [0, 0.008, 0], fov: 36 };
const detail = { minAspect: 1.15, p: [0, 0.087, 0.077], t: [0, 0.01, 0], fov: 33 };
function tools(S, u) {
    for (const [i, name] of ['cutters', 'stripper'].entries()) {
        const t = S.a(name)
            .show()
            .at(-0.054, 0.01, i ? 0.036 : -0.036);
        t.obj.userData.open(0.06 + 0.045 * Math.cos(u * 6));
    }
}

const buy = lesson(
    'buy',
    'Lay out the tools',
    'Keep the battery, USB cable and propellers away from the work area.',
    'Cold bench',
    [
        step(
            'Clear the mat. Put on glasses. Find the blue flush cutters and the numbered jaws of the wire stripper.',
            table,
            tools,
            (S) => [tag('flush cutters', S.node('cutters'), 't'), tag('wire stripper', S.node('stripper'), 'b')],
        ),
        step(
            'Sort four motors. Set one aside as a spare. Keep the shafts straight and leave each pair of leads intact.',
            table,
            (S) => {
                for (let i = 0; i < 4; i++)
                    S.a(['motor1', 'motor2', 'motor_rig', 'spare'][i])
                        .show()
                        .at(-0.045 + i * 0.03, 0.012, 0);
            },
        ),
        step(
            'Count five driver boards. Mark one for practice. Photograph both faces of the others with their labels upright.',
            detail,
            (S) => {
                for (let i = 0; i < 3; i++)
                    S.a('driver' + (i + 1))
                        .show()
                        .at((i - 1) * 0.022, 0.003, 0);
            },
            () => [tag('example boards', v3(0, 0.006, 0), 'b')],
        ),
        step(
            'Keep the CXG E60WT unplugged. Check the fitted tip is secure and the stand holds the hot end clear.',
            { ...table, t: [0.11, 0.015, 0], p: [0.11, 0.43, 0.19], minAspect: 1.06 },
            (S) => {
                S.a('iron').show().at(-0.012, 0.016, 0.045).turn(0.36);
            },
            () => [tag('CXG E60WT', v3(0.137, 0.028, -0.011)), tag('fitted tip', v3(0.003, 0.016, 0.04), 'b')],
        ),
        step(
            'Clip a spare board by two bare edges. Check it stays still under light pressure. Keep metal off the pads.',
            detail,
            (S) => {
                S.a('driver1').show().at(0, 0.004, 0);
                clampBoard(S, 0, 0.005, 0);
            },
        ),
    ],
);
function clampBoard(S, x, y, z) {
    S.a('jawL')
        .show()
        .at(x - 0.005, y, z)
        .turn(Math.PI);
    S.a('jawR')
        .show()
        .at(x + 0.005, y, z);
}
const METER = [0, MAT_Y, -0.074];
function probes(S, a, red, black, value, unit) {
    S.a('multimeter')
        .show()
        .at(...METER)
        .obj.userData.set({ value: (a > 0.97 && value) || '-AI-', unit: a > 0.97 && value ? unit : '' });
    const up = 0.03 * (1 - a);
    const tilt = (p, rz) => [p[0], p[1] + 0.0004 + up, p[2], rz];
    const tops = [];
    for (const [n, [x, y, z, rz]] of [
        ['probeR', tilt(red, -0.3)],
        ['probeB', tilt(black, 0.3)],
    ]) {
        S.a(n).show().at(x, y, z).turn(0, -0.35, rz);
        // the handle's top, 80 mm up the probe after the roll (rz) and the lean back (-0.35)
        tops.push(
            v3(
                x - 0.08 * Math.sin(rz),
                y + 0.08 * Math.cos(rz) * Math.cos(0.35),
                z - 0.08 * Math.cos(rz) * Math.sin(0.35),
            ),
        );
    }
    const jack = (dx) => v3(METER[0] + dx, METER[1] + 0.006, METER[2] + 0.091); // V and COM sockets on the meter's face
    S.a('cordR').show().obj.userData.setEnds(tops[0], jack(0.075));
    S.a('cordB').show().obj.userData.setEnds(tops[1], jack(-0.075));
}

const points = [-10.16, 0, 10.16].map((x) => [x * MM, MAT_Y + 0.0005, 0.04]);
const close = { minAspect: 1.18, p: [0, 0.062, 0.099], t: [0, 0.006, 0.04], fov: 32 };
const macro = { p: [0.006, 0.033, 0.071], t: [0, 0.005, 0.04], fov: 32 };
const tag = (text, at, side = 't') => ({ id: text, text, at, side });

function pair(S, gap = 0, joined = false) {
    for (const sign of [-1, 1]) {
        S.a(sign < 0 ? 'resA' : 'resB')
            .show()
            .at(sign * (0.00508 + gap), MAT_Y + 0.004, 0.04);
    }
    if (joined) {
        S.a('wireP')
            .show()
            .at(0, MAT_Y + 0.0005, 0.069)
            .turn(Math.PI / 2);
        S.a('jointP')
            .show()
            .at(...points[1]);
    }
}

function heat(S, u, [x, y, z]) {
    const tip = smooth(span(u, 0.2, 0.39)) - smooth(span(u, 0.58, 0.73));
    const feed = smooth(span(u, 0.36, 0.45)) - smooth(span(u, 0.51, 0.58));
    if (tip)
        S.a('iron')
            .show()
            .at(x + 0.0004 + 0.012 * (1 - tip), y + 0.0002 + 0.012 * (1 - tip), z)
            .turn(-0.42, 0, 0.77);
    if (feed)
        S.a('feed')
            .show()
            .at(x - 0.0004 - 0.008 * (1 - feed), y + 0.0004 + 0.004 * (1 - feed), z)
            .turn(Math.PI, 0, 0.3);
    const amount = smooth(span(u, 0.45, 0.52));
    if (amount) S.a('jointP').show().at(x, y, z).size(amount);
}

function readPair(text, left, right, reading, check = false) {
    return {
        d: 10,
        text,
        cam: close,
        check,
        pose(S, u) {
            pair(S, 0, true);
            probes(
                S,
                smooth(span(u, 0.08, 0.34)),
                points[right],
                points[left],
                left === 0 && right === 2 ? '20.0' : '10.0',
                'kΩ',
            );
        },
        labels: (S, u) =>
            u > 0.35
                ? [
                      tag(reading, v3(...points[1]), 'b'),
                      tag('ABC'[left], v3(...points[left]), 'l'),
                      tag('ABC'[right], v3(...points[right]), 'r'),
                  ]
                : [],
    };
}

const meterCam = { minAspect: 1.08, p: [0, 0.34, 0.08], t: [0, 0.02, -0.045], fov: 36 };
const meter = lesson(
    'meter',
    'Read the meter',
    'Learn the idle display and the difference between ohms and kilohms.',
    'Unpowered parts only',
    [
        step(
            'Plug black into COM and red into INPUT on the M126. Power it on. Wait for the automatic display.',
            meterCam,
            (S, u) => {
                S.a('multimeter')
                    .show()
                    .at(...METER)
                    .obj.userData.set({
                        blackLift: 18 * (1 - smooth(span(u, 0.05, 0.32))),
                        redLift: 18 * (1 - smooth(span(u, 0.34, 0.58))),
                        power: u > 0.61 && u < 0.72,
                        value: u > 0.68 ? '-AI-' : '',
                    });
            },
        ),
        step(
            'Touch the tips together for near zero ohms. Separate them for idle. Stop if the reading stays near zero.',
            meterCam,
            (S, u) => {
                const gap = 0.016 * (1 - smooth(span(u, 0.08, 0.28)) + smooth(span(u, 0.68, 0.86)));
                probes(S, 1, [gap, 0.01, 0.038], [-gap, 0.01, 0.038], gap < 0.0002 ? '0.0' : null, 'Ω');
            },
        ),
        step(
            'Read the bands or bag. Set out two 10 kΩ resistors. Keep fingers off the metal during each measurement.',
            close,
            (S) => pair(S, 0.004),
        ),
        step(
            'Touch a probe to each bare leg. Read the kΩ symbol. Repeat on the other resistor. Record both values in Bench.',
            meterCam,
            (S, u) => {
                pair(S, 0.004);
                const x = u < 0.5 ? -0.00908 : 0.00908;
                probes(
                    S,
                    smooth(span(Math.abs(u - 0.5), 0, 0.11)),
                    [x + 0.00508, 0.003, 0.04],
                    [x - 0.00508, 0.003, 0.04],
                    '10.0',
                    'kΩ',
                );
            },
        ),
    ],
);
function prep(S, u, strip) {
    const squeeze = smooth(span(u, 0.14, 0.37));
    const pull = action(span(u, 0.38, 0.92));
    const target = strip ? -0.002 : 0;
    const t = S.a(strip ? 'stripper' : 'cutters')
        .show()
        .at(target + (strip ? 0.009 * pull : 0), 0.013, strip ? 0.019 : 0.013)
        .turn(-Math.PI / 2, -Math.PI / 2, 0);
    t.obj.userData.open(0.14 * (1 - squeeze) + 0.015);
    S.a(strip ? 'wireP' : 'blank')
        .show()
        .at(-0.03, 0.013, 0);
    S.a(strip ? 'jacket' : 'offwire')
        .show()
        .at(target + pull * (strip ? 0.009 : 0.006), 0.013 - (strip ? 0 : 0.01 * pull), 0);
}
const wire = lesson(
    'wire',
    'Prepare a wire',
    'Cut and strip a scrap of 28 AWG silicone wire before using any motor leads.',
    'Glasses on',
    [
        step(
            'Use scrap wire. Hold both sides clear of the jaws. Put the flat face against the end you want to keep.',
            table,
            tools,
        ),
        step(
            'Catch the scrap so it cannot fly. Close the cutters once across the wire. Inspect the end for crushed insulation.',
            { ...detail, p: [0.066, 0.055, 0.05] },
            (S, u) => prep(S, u, false),
        ),
        step(
            'Find 28 on the stripper. Rest the wire in that notch with 2 mm of insulation beyond the cutting edge.',
            { p: [-0.015, 0.052, 0.019], t: [-0.015, 0.01, 0], fov: 37 },
            (S) => {
                S.a('stripper').show().at(0, 0.01, 0).obj.userData.open(0.055);
            },
            () => [tag('28 AWG', v3(-0.019, 0.012, 0), 'b')],
        ),
        step(
            'Squeeze gently and pull straight along the wire. If strands come away, cut back and try again on scrap.',
            { ...detail, p: [0.066, 0.055, 0.05] },
            (S, u) => prep(S, u, true),
        ),
        step(
            'Check the copper under bright light. All strands should be intact. Twist them lightly into one bundle.',
            { p: [0.006, 0.026, 0.021], t: [-0.002, 0.005, 0], fov: 29 },
            (S) => S.a('wireP').show().at(-0.03, 0.005, 0),
            () => [tag('2 mm', v3(-0.001, 0.005, 0))],
        ),
    ],
);
const solder = {
    id: 'solder',
    title: 'Fine soldering on a spare board',
    goal: 'Use one spare driver. Keep the other four untouched.',
    work: 'Fine work · check tip clearance first',
    bench: true,
    beats: [
        {
            d: 10,
            text: 'Use one spare DRV8833. Record adjacent pad readings first. This example board has a different layout.',
            cam: { p: [0.02, 0.062, 0.057], t: [0, 0.004, 0], fov: 32 },
            pose(S) {
                S.a('driver1').show().at(0, MAT_Y, 0);
            },
            labels: (S) => [tag('example pad', S.node('driver1', 'A driver VIN'))],
        },
        {
            d: 10,
            text: 'Use glasses, fume extraction and a stable stand. If any are missing, stay with cold checks. Clip the bare edges.',
            cam: { p: [0.03, 0.088, 0.103], t: [0, 0.006, 0], fov: 33 },
            pose(S) {
                S.a('driver1')
                    .show()
                    .at(-0.02, MAT_Y + 0.004, 0);
                clampBoard(S, -0.02, 0.007, 0);
                S.a('wireP').show().at(0.034, 0.0025, 0.005).turn(Math.PI);
            },
            labels: (S) => [tag('2 mm', S.a('wireP').obj.userData.copper)],
        },
        step(
            'With the CXG cold, check the tip reaches one pad and wire together. If it touches a neighbour, wait for a finer tip.',
            { p: [0.012, 0.027, 0.029], t: [0, 0.005, 0], fov: 31 },
            (S, u) => {
                const board = S.a('driver1').show().at(0, MAT_Y, 0);
                board.obj.updateMatrixWorld(true);
                const pad = S.node('driver1', 'A driver VIN').getWorldPosition(new Vector3());
                board.at(-pad.x, MAT_Y, -pad.z);
                S.a('wireP')
                    .show()
                    .at(0.029, pad.y + 0.0003, 0)
                    .turn(Math.PI);
                S.a('iron')
                    .show()
                    .at(0.0004, pad.y + 0.00065 + 0.007 * (1 - action(u)), 0)
                    .turn(-0.42, 0, 0.77);
            },
        ),
        step(
            'Keep the board unpowered. With the iron cold and unplugged, secure the chosen tip. Heat, clean and tin it.',
            detail,
            (S, u) => {
                S.a('iron').show().at(0, 0.015, 0).turn(-0.4, 0, 0.4);
                S.a('feed')
                    .show()
                    .at(-0.018 * (1 - action(u)), 0.015, 0)
                    .turn(Math.PI, 0, 0.28);
            },
        ),
        {
            d: 10,
            text: 'Heat pad and wire together. Feed solder to the joint. Remove solder, then iron. Let it cool if it takes over 2 s.',
            cam: { p: [0.017, 0.052, 0.062], t: [0, 0.005, 0], fov: 31 },
            pose(S, u) {
                const d = S.a('driver1').show().at(0, MAT_Y, 0);
                d.obj.updateMatrixWorld(true);
                const pad = S.node('driver1', 'A driver VIN').getWorldPosition(new Vector3());
                d.at(-pad.x, MAT_Y, -pad.z);
                S.a('wireP')
                    .show()
                    .at(0.029, pad.y + 0.0003, 0)
                    .turn(Math.PI);
                heat(S, u, [0, pad.y, 0]);
            },
        },
        {
            d: 10,
            text: 'Inspect both sides for bridges. Check wire to pad for continuity. Compare adjacent pads with their pre-work readings.',
            cam: { p: [0.017, 0.052, 0.062], t: [0, 0.005, 0], fov: 30 },
            pose(S) {
                const d = S.a('driver1').show().at(0, MAT_Y, 0);
                d.obj.updateMatrixWorld(true);
                const pad = S.node('driver1', 'A driver VIN').getWorldPosition(new Vector3());
                d.at(-pad.x, MAT_Y, -pad.z);
                S.a('wireP')
                    .show()
                    .at(0.029, pad.y + 0.0003, 0)
                    .turn(Math.PI);
                S.a('jointP').show().at(0, pad.y, 0);
            },
        },
        step(
            'For a bridge, lay braid on the solder. Heat through it. Lift both together as it melts. Never pull stuck braid.',
            { ...detail, p: [0.006, 0.036, 0.037] },
            (S, u) => {
                S.a('leftBoard').show().at(-0.005, 0.004, 0.00127);
                const h = 0.006 + 0.009 * (1 - smooth(span(u, 0.02, 0.2)) + smooth(span(u, 0.58, 0.82)));
                S.a('wick').show().at(0, h, 0).turn(-0.83);
                S.a('iron')
                    .show()
                    .at(0, h + 0.0004 + 0.008 * (1 - smooth(span(u, 0.18, 0.36))), 0)
                    .turn(0.45, 0, 0.65);
            },
        ),
        {
            ...step(
                'Park and unplug the iron. Wash hands. Keep the practice board separate once adjacent readings match.',
                detail,
                (S) => S.a('driver1').show().at(0, 0.004, 0),
            ),
            check: true,
        },
    ],
};
const divider = lesson(
    'divider',
    'Join two resistors',
    'A and C are the free ends. B is the midpoint. Keep this sample isolated.',
    'Current tip · loose leads only',
    [
        step(
            'Work on loose wire and resistors only. Use glasses, a stable stand and fume extraction. Keep USB and the cell away.',
            close,
            (S) => pair(S, 0.005),
        ),
        step(
            'Set the CXG for your solder alloy. Clean the tip. Feed a little solder onto its working face and park it.',
            detail,
            (S, u) => {
                S.a('iron').show().at(0, 0.015, 0).turn(-0.4, 0, 0.4);
                S.a('feed')
                    .show()
                    .at(-0.018 * (1 - action(u)), 0.015, 0)
                    .turn(Math.PI, 0, 0.28);
            },
        ),
        step(
            'Rest the side of the tip on bare copper. Feed solder to the strands. Lift the solder first, then the iron.',
            { ...detail, p: [0.007, 0.041, 0.054] },
            (S, u) => {
                S.a('wireP').show().at(-0.029, 0.012, 0);
                heat(S, u, [0, 0.012, 0]);
            },
        ),

        {
            d: 10,
            text: 'Bring the two inner legs together against the tinned tap wire. Keep both outer legs clear.',
            cam: close,
            pose(S, u) {
                pair(S, 0.005 * (1 - smooth(span(u, 0, 0.36))));
                S.a('wireP')
                    .show()
                    .at(0, 0.0025, 0.069 + 0.018 * (1 - smooth(span(u, 0.36, 0.62))))
                    .turn(Math.PI / 2);
            },
            labels: () => [tag('tap', v3(...points[1]), 'b')],
        },
        {
            d: 10,
            text: 'Clip the three ends still. Heat the centre, feed solder, then lift solder and tip in order. Let the joint cool.',
            cam: macro,
            pose(S, u) {
                pair(S);
                S.a('wireP')
                    .show()
                    .at(0, 0.0025, 0.069)
                    .turn(Math.PI / 2);
                heat(S, u, points[1]);
            },
        },
        step(
            'Park and unplug the CXG. Wash hands. Check the cool joint surrounds both legs and the tap without stray strands.',
            macro,
            (S) => pair(S, 0, true),
            () => [tag('B · tap', v3(...points[1]), 'b')],
        ),
        readPair(
            'With power still out, touch one outside leg and the tap. Expect the first resistor value.',
            0,
            1,
            '≈ 10 kΩ',
        ),
        readPair(
            'Move across to the other half. Near zero means a bypass. Open means a broken path or poor probe contact.',
            1,
            2,
            '≈ 10 kΩ',
        ),
        readPair(
            'Measure end to end. Expect the two readings added together. Label this practice piece and keep it disconnected.',
            0,
            2,
            '≈ 20 kΩ',
            true,
        ),
    ],
);

const ORB_MID = [0.0, 0.62, -0.05];
const ORB_LIFT = 0.8; // orb centre while the cup hangs below it

const float = {
    id: 'float',
    title: 'Measure lift if you have helium',
    goal: 'Optional. Use measured lift to check the mass budget.',
    work: '30 min, then a minute a day',
    bench: true,
    setup(S) {
        S.a('mat').show(0);
        S.a('helium_tank').show().at(TANK[0], 0, TANK[1]);
    },
    beats: [
        {
            d: 8,
            text: 'Secure the tank in a ventilated room. Never inhale helium. Follow its foil nozzle instructions.',
            cam: { p: [0.0, 0.62, 1.3], t: [0.22, 0.22, -0.05], fov: 32 },
            act(S) {
                S.a('balloon_flat')
                    .show()
                    .at(0.05, 0.0006, 0.02)
                    .turn(-Math.PI / 2);
            },
            labels: (S, u) =>
                u > 0.3
                    ? [
                          {
                              id: 'tab',
                              text: 'fill tab',
                              at: S.node('balloon_flat', null, [0, 0.006, -0.236]),
                              side: 't',
                          },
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
                S.a('balloon_flat')
                    .show(1 - smooth(span(u, 0.0, 0.15)))
                    .at(0.05, 0.0006, 0.02)
                    .turn(-Math.PI / 2);
                const s = lerp(0.25, 1, f);
                // the orb grows from the nozzle; the bottom pole stays on it
                S.a('orb')
                    .show(smooth(span(u, 0.0, 0.12)))
                    .at(NOZZLE[0] - 0.02, NOZZLE[1] + BAL_R * s - 0.01, NOZZLE[2])
                    .size([s, s * lerp(0.55, 1, f), s])
                    .turn(0, 0, -0.5 * (1 - f));
            },
        },
        {
            d: 9,
            text: 'Close the valve per the tank label. Remove the nozzle, tether the orb and measure its widest point.',
            cam: { p: [0.0, 0.62, 1.7], t: [0.0, 0.58, -0.05], fov: 32 },
            act(S, u) {
                const m = easeInOut(span(u, 0.0, 0.35));
                S.a('orb')
                    .show()
                    .at(
                        lerp(NOZZLE[0] - 0.02, ORB_MID[0], m),
                        lerp(NOZZLE[1] + BAL_R - 0.01, ORB_MID[1], m) + 0.005 * Math.sin(u * 6),
                        lerp(NOZZLE[2], ORB_MID[2], m),
                    );
                const d = u < 1 ? smooth(span(u, 0.45, 0.6)) : 0;
                S.a('dim')
                    .show(d)
                    .at(ORB_MID[0], ORB_MID[1], ORB_MID[2] + BAL_R + 0.03)
                    .size([Math.max(d, 0.01), 1, 1]);
            },
            labels: (S, u) =>
                u > 0.6
                    ? [
                          {
                              id: 'w',
                              text: 'about 56 cm',
                              at: v3(ORB_MID[0], ORB_MID[1] + 0.03, ORB_MID[2] + 0.3),
                              side: 't',
                              strong: true,
                          },
                      ]
                    : [],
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
                const y =
                    lerp(ORB_MID[1], ORB_LIFT - 0.05, easeInOut(span(u, 0, 0.12))) +
                    rise +
                    0.003 * Math.sin(k * 1.4) * (u > 0.86 ? 0.3 : 1);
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
                    S.a(c)
                        .show()
                        .at(
                            ORB_MID[0] + (i % 2 ? 0.004 : -0.004),
                            lerp(restY + 0.12, restY, f),
                            ORB_MID[2] + (i % 3) * 0.003,
                        );
                });
            },
            labels: (S, u) =>
                u > 0.88 ? [{ id: 'lv', text: 'hangs still', at: S.node('cup'), side: 'r', strong: true }] : [],
        },
        {
            d: 9,
            text: 'Secure the orb. Zero the empty scale. Weigh everything it carried, including thread. This is net lift.',
            cam: { p: [-0.1, 0.22, 0.36], t: [SCALE_AT[0] + 0.03, 0.04, SCALE_AT[1] - 0.03], fov: 32 },
            act(S, u) {
                S.a('scale').show().at(SCALE_AT[0], 0, SCALE_AT[1]);
                const sc = S.a('scale').obj.userData;
                const w = easeInOut(span(u, 0.05, 0.4));
                const px = SCALE_AT[0];
                const pz = SCALE_AT[1] + sc.panZ;
                const cupY = lerp(0.1, sc.panTop, w);
                S.a('cup').show().at(px, cupY, pz);
                ['coin1', 'coin2', 'coin3', 'coin4', 'coin7', 'coin8'].forEach((c, i) =>
                    S.a(c)
                        .show()
                        .at(px + (i % 2 ? 0.004 : -0.004), cupY + 0.002 + i * 0.0026, pz + (i % 3) * 0.003),
                );
                sc.setReading(u > 0.45 ? '52.40' : '0.00');
                S.a('orb')
                    .show(1 - smooth(u * 4))
                    .at(ORB_MID[0], ORB_LIFT + 0.2 * u, ORB_MID[2]);
                S.a('thread').show(0);
            },
            labels: (S, u) =>
                u > 0.5 ? [{ id: 'r', text: 'example 52.40 g', at: S.node('scale'), side: 'r', strong: true }] : [],
        },
        {
            d: 10,
            text: 'Subtract the complete pod and attachment mass from lift. Enter both in Bench to see the balance.',
            cam: { p: [-0.12, 0.2, 0.3], t: [SCALE_AT[0] + 0.02, 0.03, SCALE_AT[1] - 0.02], fov: 32 },
            labels: (S) => [
                { id: 'r', text: '52.40 g lift', at: S.node('scale'), side: 'r', strong: true },
                { id: 'p', text: '38 g example · 14.4 g spare', at: S.node('cup'), side: 'l' },
            ],
        },
        {
            d: 9,
            text: 'Log width, lift and room temperature daily for two weeks. Keep the orb secured. No flight test yet.',
            cam: { p: [0.0, 0.66, 1.75], t: [0.0, 0.55, -0.05], fov: 32 },
            act(S, u, k) {
                S.a('scale').show(0);
                for (const c of ['coin1', 'coin2', 'coin3', 'coin4', 'coin7', 'coin8']) S.a(c).show(0);
                S.a('orb')
                    .show()
                    .at(ORB_MID[0], ORB_LIFT + 0.004 * Math.sin(k), ORB_MID[2]);
                const tab = v3(ORB_MID[0], ORB_LIFT - BAL_R - 0.012, ORB_MID[2]);
                cupOnThread(S, tab, tab.y - 0.3);
            },
            check: true,
        },
    ],
};

const wide = { minAspect: 1.13, p: [0.114, 0.15, 0.272], t: [-0.014, 0.044, 0], fov: 36 };
function dryFit(S, side, rear, hatch) {
    S.a('mat').show(0);
    // STL centres sit 8.1 and 3.6 mm from their duct axes. Undo
    // print-bed centring before inserting along the three socket axes.
    const y = 0.044;
    S.a('shell').show().at(0, y, 0);
    for (const sign of [1, -1]) {
        const arm = S.a(sign === 1 ? 'print_duct' : 'print_duct2');
        arm.show()
            .at(-0.008, y + 0.013, -sign * (0.0439 + 0.019 * (1 - side)))
            .turn(sign === 1 ? 0 : Math.PI, 0, (-sign * Math.PI) / 2);
    }
    S.a('print_tail')
        .show()
        .at(-0.0606 - 0.018 * (1 - rear), y + 0.007, 0);
    S.a('print_hatch')
        .show()
        .at(-0.0015, y - 0.0005 - 0.026 * (1 - hatch), 0);
}
const fit = {
    id: 'print',
    title: 'Dry-fit the pod',
    goal: 'Match a motor to a duct, route the leads and check the hatch without power.',
    work: 'No battery, glue or props',
    bench: true,
    beats: [
        {
            d: 10,
            text: 'Use spare PETG for the gauge and matching duct. Start at the largest hole. Never force a motor.',
            cam: { minAspect: 1.15, p: [0.006, 0.094, 0.066], t: [0, 0.003, 0], fov: 34 },
            pose(S) {
                S.a('gauge').show().at(0, MAT_Y, 0);
            },
            labels: () =>
                [-19, -9, 1].map((x, i) => tag(['6.0', '6.2', '6.4 mm'][i], v3(x * MM, 0.007, 0), ['l', 'b', 't'][i])),
        },
        {
            d: 10,
            text: 'Slide the can in by hand. Choose the smallest free fit. If 6.4 mm binds, stop and check for burrs.',
            cam: { minAspect: 1.2, p: [0.02, 0.05, 0.064], t: [0, 0.01, 0], fov: 35 },
            pose(S, u) {
                S.a('gauge').show().at(0, 0.012, 0);
                S.a('motor_rig')
                    .show()
                    .at(0.001, 0.025 + 0.01 * (1 - smooth(span(u, 0.08, 0.52))), 0)
                    .turn(0, Math.PI, 0);
            },
        },
        {
            d: 10,
            text: 'Try both insulated leads together through the 2.6 mm tunnel. If they snag, stop. Keep sleeves outside the arm.',
            cam: { minAspect: 1.2, p: [0.026, 0.018, 0.052], t: [0.015, 0.005, 0], fov: 30 },
            pose(S, u) {
                S.a('gauge').show().at(0, MAT_Y, 0);
                for (const [i, n] of ['swRed', 'swBlack'].entries())
                    S.a(n)
                        .show()
                        .at(0.0095 + 0.001 * i, 0.0045, 0.038 - 0.022 * smooth(span(u, 0.08, 0.68)))
                        .turn(Math.PI / 2);
            },
            labels: () => [tag('2.6 mm', v3(0.01, 0.0045, 0.005), 'l'), tag('2.8 mm', v3(0.016, 0.0045, 0.005), 'b')],
        },
        {
            d: 10,
            text: 'Pass scrap wires in from the shell end to check the bore. Feed the real leads from the motor end later.',
            cam: { p: [0.028, 0.085, 0.084], t: [0, 0.009, 0.007], fov: 35 },
            pose(S, u) {
                S.a('test_duct').show().at(0, MAT_Y, 0);
                for (const [i, n] of ['swRed', 'swBlack'].entries())
                    S.a(n)
                        .show()
                        .at(-0.0005 + 0.001 * i, 0.006, 0.06 - 0.023 * smooth(span(u, 0.1, 0.66)))
                        .turn(Math.PI / 2);
            },
            labels: () => [tag('arm bore', v3(0, 0.006, 0.0278), 'r')],
        },
        {
            d: 10,
            text: 'Support the shell by hand. Align the side arms, both wide rims facing the camera opening. Feed wires before seating.',
            cam: wide,
            pose(S, u) {
                dryFit(S, smooth(span(u, 0.12, 0.78)), 0, 0);
            },
            labels: () => [tag('camera', v3(0.036, 0.048, 0), 't'), tag('arm', v3(-0.004, 0.057, 0.027), 'b')],
        },
        {
            d: 10,
            text: 'Slide the lift duct into the rear socket with the wide rim up. Stop at resistance. Check all three joins for cracks.',
            cam: { minAspect: 1.35, p: [-0.165, 0.172, 0.197], t: [-0.034, 0.048, 0], fov: 36 },
            pose(S, u) {
                dryFit(S, 1, smooth(span(u, 0.12, 0.72)), 0);
            },
            labels: () => [tag('lift duct', v3(-0.057, 0.063, 0))],
        },
        {
            d: 10,
            text: 'Point the pull tab towards the lift duct. Align the two lip cut-outs with the board stops. Lift the empty hatch.',
            cam: { minAspect: 1.3, p: [0.096, 0.03, 0.137], t: [0, 0.047, 0], fov: 37 },
            pose(S, u) {
                dryFit(S, 1, 1, smooth(span(u, 0.28, 0.85)));
            },
            labels: () => [tag('pull tab', v3(-0.038, 0.043, 0), 'l')],
        },
        {
            d: 10,
            text: 'Support the hatch and reopen it. Check for pinched wires. Record the fit. Do not hang the pod or power the motors.',
            cam: wide,
            check: true,
            pose(S, u) {
                dryFit(S, 1, 1, 1 - smooth(span(u, 0.24, 0.7)));
            },
        },
    ],
};

function motors(S, side, lift) {
    dryFit(S, 1, 1, 1);
    for (const sign of [-1, 1]) {
        const z = sign * 0.052;
        S.a(sign === 1 ? 'canR' : 'canL')
            .show()
            .at(-0.006 + 0.021 * (1 - side), 0.057, z)
            .turn(0, 0, -Math.PI / 2);
        for (let i = 0; i < 2; i++)
            path(
                S,
                (sign === 1 ? 0 : 2) + i,
                [-0.008, 0.0565 + i * 0.001, z],
                [-0.008, 0.0565 + i * 0.001, sign * 0.014],
                side,
            );
    }
    S.a('canT')
        .show()
        .at(-0.057, 0.053 + 0.02 * (1 - lift), 0);
    for (let i = 0; i < 2; i++) path(S, 4 + i, [-0.057, 0.0525 + i * 0.001, 0], [-0.019, 0.0525 + i * 0.001, 0], lift);
}
const cans = lesson(
    'motors',
    'Seat the motors',
    'Check each can and lead pair separately. Leave shafts bare.',
    'Supported fit only',
    [
        step(
            'Measure the can and shaft. Check the hub specification separately. Keep the propellers in their bag.',
            detail,
            (S, u) => {
                S.a('canL').show().at(0, 0.013, 0).turn(0, 0.4, -1.25);
            },
            () => [tag('6 × 10 mm nominal', v3(0, 0.014, 0))],
        ),
        step(
            'Label the side pairs L and R from the camera’s view. Pass both wires through each arm before seating the can.',
            wide,
            (S, u) => motors(S, action(u), 0),
        ),
        step(
            'Guide each side can by its body with the shaft facing forward. Press only on the can. Stop if the mount flexes.',
            { ...wide, p: [0.155, 0.095, 0.157], t: [-0.006, 0.057, 0.04] },
            (S, u) => motors(S, action(u), 0),
        ),
        step(
            'Feed the rear leads towards the pod. Seat the lift motor with its shaft up. Leave slack at the end cap.',
            { ...wide, p: [-0.12, 0.16, 0.102], t: [-0.045, 0.057, 0] },
            (S, u) => motors(S, 1, action(u)),
        ),
        step(
            'Check that each shaft turns freely by hand. Remove loose cans. Record lead reach and any insulation damage.',
            wide,
            (S) => motors(S, 1, 1),
        ),
    ],
    false,
);
const stackCam = { minAspect: 1.22, p: [0.048, 0.074, 0.126], t: [0, 0.031, 0], fov: 32 };
function stack(S, level, spread = 0, base = 0.01) {
    S.a('floor')
        .show()
        .at(0, base + 0.0078, 0);
    if (level >= 1)
        S.a('cell')
            .show()
            .at(0, base + 0.0086 + spread, 0);
    if (level >= 2)
        S.a('bridge')
            .show()
            .at(0, base + 0.0202 + spread * 2, 0)
            .turn(0, Math.PI);
    if (level >= 3)
        for (const [i, n] of ['dummy', 'dummy2'].entries())
            S.a(n)
                .show()
                .at(0.014 * i, base + 0.0202 + spread * 3, 0);
}
function insert(S, f, h) {
    S.a('mat').show(0);
    S.a('shell').show(0.24).at(0, 0.044, 0);
    stack(S, 3, 0, 0.044 - 0.029 * (1 - f));
    if (h >= 0)
        S.a('print_hatch')
            .show()
            .at(-0.0015, 0.0435 - 0.017 * (1 - h), 0);
}
const insideCam = { minAspect: 1.12, p: [0.075, 0.014, 0.142], t: [0, 0.048, 0], fov: 34 };
const fitInside = lesson(
    'spin',
    'Fit the electronics tray',
    'Use two board blanks and the orange cell blank. Support the loose parts.',
    'No real cell or electronics',
    [
        step(
            'Lay the grid flat. Centre the 30 × 20 × 5 mm cell blank on it with the raised connector facing up.',
            stackCam,
            (S, u) => stack(S, 1, 0.013 * (1 - action(u))),
        ),
        step(
            'Lower the bridge with its feet down. Both feet should land on the grid. Check the connector stays clear.',
            stackCam,
            (S, u) => stack(S, 2, 0.009 * (1 - action(u))),
        ),
        step(
            'Rest one board blank across each window. The edges should sit flat with a gap between the boards.',
            stackCam,
            (S, u) => stack(S, 3, 0.008 * (1 - action(u))),
            () => [tag('12.7 × 20.32 mm', v3(0.005, 0.035, 0))],
        ),
        step(
            'Lift the parts apart. Look for rub marks over the connector. The drawing allows only 0.4 mm here.',
            stackCam,
            (S, u) => stack(S, 3, 0.009 * action(u)),
        ),
        step(
            'Hold the shell upside down. Support all layers as you slide the tray through the underside. Stop if it snags.',
            insideCam,
            (S, u) => insert(S, action(u), -1),
        ),
        step(
            'Bring the hatch to the rim. Reopen it. Check the corners, the wire exits and the space behind the camera.',
            insideCam,
            (S, u) => insert(S, 1, Math.sin(Math.PI * u)),
        ),
        step(
            'Remove the stack. It has no retainer. Keep the blanks for fitting and keep live parts out.',
            insideCam,
            (S, u) => insert(S, 1 - action(u), -1),
        ),
    ],
    false,
);
const cap = lesson(
    'lock',
    'Check the cap',
    'Test the empty shell over the mat. Keep the balloon separate.',
    'Hand support throughout',
    [
        step('Line up the cap slots with both lugs. Lower the socket straight onto the neck.', wide, (S, u) => {
            dryFit(S, 1, 1, 1);
            S.a('print_collar')
                .show()
                .at(0, 0.0745 + 0.026 * (1 - action(u)), 0);
        }),
        step(
            'From above, turn the cap anticlockwise up to 25°. Stop at resistance. Inspect the two lugs for stress marks.',
            { ...wide, p: [0.02, 0.284, 0.08] },
            (S, u) => {
                dryFit(S, 1, 1, 1);
                S.a('print_collar')
                    .show()
                    .at(0, 0.0745, 0)
                    .turn((Math.PI / 7.2) * action(u));
            },
        ),
        step(
            'Reverse the turn and lift the cap. The slot has no positive catch. Keep the shell supported.',
            wide,
            (S, u) => {
                dryFit(S, 1, 1, 1);
                S.a('print_collar')
                    .show()
                    .at(0, 0.0745 + 0.026 * smooth(span(u, 0.54, 0.92)), 0)
                    .turn((Math.PI / 7.2) * (1 - smooth(span(u, 0.1, 0.5))));
            },
        ),
    ],
    false,
);
function path(S, i, a, b, u) {
    S.a('path' + i)
        .show()
        .obj.userData.setEnds(v3(...a), v3(...a).lerp(v3(...b), u));
}
const schematic = { minAspect: 1.32, p: [0, 0.195, 0.046], t: [0, 0, 0], fov: 36 };
function plan(S, u, route) {
    for (const [i, n] of ['leftBoard', 'rightBoard'].entries())
        S.a(n)
            .show()
            .at(-0.007, 0.002, i ? 0.026 : -0.026);
    for (const [i, n] of ['motor1', 'motor2', 'motor_rig'].entries())
        S.a(n)
            .show()
            .at(i === 2 ? -0.054 : -0.04, 0.006, [0.032, -0.032, 0][i]);
    S.a('camera').show().at(0.041, 0.005, 0);
    const groups = [
        [0.026, 0.032],
        [-0.026, -0.032],
        [-0.022, 0],
    ];
    for (const [i, [z, to]] of groups.entries()) {
        if (route !== 3 && i !== route) continue;
        for (const sign of [-1, 1]) {
            const j = i * 2 + (sign + 1) / 2,
                offset = sign * 0.0013;
            if (route === 3) path(S, j, [0.031, 0.006, (i - 1) * 0.005 + offset], [0, 0.006, z + offset], action(u));
            else path(S, j, [-0.014, 0.006, z + offset], [i === 2 ? -0.05 : -0.036, 0.006, to + offset], action(u));
        }
    }
}
const connections = lesson(
    'routes',
    'Trace the motor pairs',
    'Use the layout as a circuit diagram. Lines show functions only. Leave the iron off.',
    'Planning only',
    [
        step(
            'Label the two boards L and R. Copy their exact pad names into Bench. Confirm each input pair and matching output.',
            schematic,
            (S, u) => plan(S, u, -1),
            () => [
                tag('L', v3(-0.007, 0.006, -0.026)),
                tag('R', v3(-0.007, 0.006, 0.026), 'b'),
                tag('control', v3(0.041, 0.006, 0), 'r'),
            ],
        ),
        ...[
            'R channel A drives the right motor. Trace both leads. Neither lead goes to ground.',
            'L channel A drives the left motor. Mark the first wire at each end so you can trace the pair.',
            'L channel B drives lift. Keep R channel B idle. Verify its input state against the actual module circuit.',
        ].map((t, i) =>
            step(
                t,
                schematic,
                (S, u) => plan(S, u, i),
                () => [
                    tag(
                        ['R · A', 'L · A', 'L · B'][i],
                        v3(-0.007, 0.006, i === 0 ? 0.026 : -0.026),
                        i === 0 ? 'b' : 't',
                    ),
                ],
            ),
        ),
        step(
            'Match all six control lines to the plan in Bench. Trace each one separately. Resolve sleep and fault pins first.',
            schematic,
            (S, u) => plan(S, u, 3),
        ),
    ],
);
function installed(S, u) {
    insert(S, 1, -1);
    S.a('camera')
        .show()
        .at(0.0195 + 0.023 * (1 - u), 0.0561, 0)
        .turn(Math.PI / 2, Math.PI / 2, 0);
}
function bus(S, u) {
    S.a('camera').show().at(0.023, 0.004, 0);
    S.a('sensor').show().at(-0.023, 0.004, 0);
    for (let i = 0; i < 4; i++) {
        const z = (i - 1.5) * 0.003;
        path(S, i, [0.014, 0.005, z], [-0.016, 0.005, z], smooth(span(u, i * 0.12, 0.42 + i * 0.12)));
    }
}
const electronics = lesson(
    'control',
    'Plan the control stack',
    'Check the controller, camera, antenna and downward sensor against the available space.',
    'Layout only',
    [
        step(
            'Identify the XIAO ESP32-S3 Sense and its camera connector. Stop if the controller or its pin labels differ.',
            insideCam,
            (S, u) => installed(S, action(u)),
            () => [tag('camera end', v3(0.034, 0.053, 0), 'r')],
        ),
        step(
            'Plan the lens facing forward. Keep the USB opening clear and leave the antenna away from motor wires and metal.',
            insideCam,
            (S, u) => installed(S, 1),
            () => [tag('front', v3(0.036, 0.055, 0), 'r'), tag('roof', v3(0, 0.071, 0))],
        ),
        step(
            'Centre the range sensor over the hatch opening with its optics down. Check the window from underneath.',
            { ...wide, p: [0.024, -0.096, 0.064] },
            (S, u) => {
                insert(S, 1, action(u));
                S.a('sensor')
                    .show()
                    .at(0.006, 0.051 - 0.017 * (1 - action(u)), 0)
                    .turn(0, Math.PI);
            },
            () => [tag('sensor window', v3(0.006, 0.043, 0), 'r')],
        ),
        step(
            'Trace sensor supply and ground, then clock and data. Check pull-ups and logic voltage. Leave the SD slot empty.',
            { ...schematic, p: [0, 0.12, 0.035] },
            bus,
            () => [tag('range', v3(-0.023, 0.006, 0), 'l'), tag('controller', v3(0.023, 0.006, 0), 'r')],
        ),
        step(
            'Mark each wire length with the hatch open. Close and reopen it. Reject any route that pinches or pulls on a pad.',
            wide,
            (S, u) => insert(S, 1, Math.sin(Math.PI * u)),
        ),
    ],
    false,
);
const power = lesson(
    'power',
    'Check the power path',
    'Verify ratings with all sources disconnected.',
    'Stop before power',
    [
        step(
            'Match each unplugged socket contact to its loose wire by continuity. Wire colour alone cannot confirm polarity.',
            detail,
            (S) => S.a('lead1').show().at(0, 0.004, 0),
        ),
        step(
            'Check the pack label and protection data. Leave it unplugged. Never solder the cell or its attached leads.',
            detail,
            (S) => S.a('battery').show().at(0, 0.005, 0),
        ),
        step(
            'Leave the 8.9 × 4.1 mm switch recess empty. A 10 mm body will not seat. Verify DC current and cutoff access.',
            { ...detail, p: [0, 0.109, 0.082] },
            (S) => S.a('print_hatch').show().at(0, 0.003, 0),
        ),
        step(
            'A full 4.2 V cell exceeds the 3.7 V motor marking. Verify drive limits and all three start currents together.',
            schematic,
            (S, u) => plan(S, u, -1),
        ),
        step(
            'Stop here. Module pinouts, protection, current limits, independent cutoff and tray retention remain unverified.',
            wide,
            (S) => insert(S, 1, 0),
        ),
    ],
    false,
);
const verify = lesson(
    'verify',
    'Check the assembled circuits',
    'Release criteria for the wired pod. Power tests need verified hardware and controls.',
    'Preview only',
    [
        step(
            'With every source removed, trace each wire end to end. A new short to an adjacent pad needs inspection.',
            schematic,
            (S, u) => plan(S, u, 3),
        ),
        step(
            'Confirm both driver returns and controller ground share a return path. Check each supply branch separately.',
            schematic,
            (S, u) => plan(S, u, -1),
        ),
        step(
            'Check disconnect operation with the pack absent. Verify isolation in OFF and continuity in ON on the bare lead.',
            detail,
            (S) => S.a('lead1').show().at(0, 0.004, 0),
        ),
        step(
            'Fit insulated joints outside the arms. Keep leads clear of blades. Check slack again with the hatch closed.',
            wide,
            (S, u) => motors(S, 1, 1),
        ),
        step(
            'Weigh the complete pod including fasteners and wiring. Record every part once in Bench. Keep trim separate.',
            wide,
            (S) => {
                motors(S, 1, 1);
                S.a('print_collar').show().at(0, 0.0745, 0);
            },
        ),
    ],
    false,
);
const finish = lesson(
    'finish',
    'Check the complete blimp',
    'Review the proposed assembly and restrained tests. Leave this build unpowered.',
    'Design preview · no flight',
    [
        step(
            'Before closing, require secure board and cell mounts, insulated joints and strain relief on each motor pair.',
            wide,
            (S, u) => insert(S, 1, action(u)),
        ),
        step(
            'Check the guards. A 31 mm prop in a 35 mm opening leaves 2 mm per side when centred. Keep props off.',
            wide,
            (S, u) => dryFit(S, 1, 1, action(u)),
        ),
        step(
            'Require a retained cap, a tested foil attachment and a separate tether. Check balance with inert weight first.',
            wide,
            (S) => {
                dryFit(S, 1, 1, 1);
                S.a('print_collar')
                    .show()
                    .at(0, 0.0745, 0)
                    .turn(Math.PI / 7.2);
            },
        ),
        step(
            'Commissioning requires a current-limited test supply, a restraint and a working cutoff. Leave this pod off.',
            wide,
            (S) => motors(S, 1, 1),
        ),
        step(
            'The first powered checks require bare shafts. Verify idle at startup, motor direction and stop on link loss.',
            wide,
            (S) => motors(S, 1, 1),
        ),
        step(
            'Before any guarded thrust test, verify hub fit, blade direction and clearance through a full turn by hand.',
            wide,
            (S) => motors(S, 1, 1),
        ),
        step(
            'A restrained test must confirm forward thrust, opposite steering responses and lift without excessive pitch.',
            wide,
            (S) => motors(S, 1, 1),
        ),
        ...meet.beats.map((b, i) => ({
            ...b,
            pose(S, u) {
                meet.setup(S, u * 6);
                for (const p of ['propL', 'propR', 'propT']) S.a(p).spin(0);
            },
            text: i
                ? 'Verify motor stop on signal loss and reset on a restrained rig before propeller tests. Keep Pearl grounded.'
                : 'Check the pod hangs level below the orb. Excess lift can carry Pearl upwards even with all motors stopped.',
        })),
    ],
    false,
);
export const CHAPTERS = [
    meet,
    buy,
    fit,
    cans,
    fitInside,
    cap,
    meter,
    wire,
    divider,
    connections,
    electronics,
    power,
    float,
    solder,
    verify,
    finish,
];
for (const c of [connections, electronics, power, verify, finish]) c.preview = true;
export const buildTimeline = (chapters = CHAPTERS) => timelineOf(chapters);
export const GUIDE = {
    title: 'Assemble Pearl',
    lede: 'Start with the pod and motors. Use the fitted CXG tip on loose leads. Fine board work starts in chapter 14.',
};
