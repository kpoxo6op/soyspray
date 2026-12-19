import {
    CanvasTexture,
    CatmullRomCurve3,
    CylinderGeometry,
    ExtrudeGeometry,
    Group,
    Mesh,
    MeshStandardMaterial,
    PlaneGeometry,
    Shape,
    SRGBColorSpace,
    TubeGeometry,
    Vector3,
} from 'three';
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js';
import { m126 } from './soldering/m126.js';

const steel = 0x8493a1,
    dark = 0x212830,
    bright = 0xdee4ec,
    gold = 0xe2a552;
function part(g, geo, color, x, y, z, metalness = 0.08) {
    const mesh = new Mesh(geo, new MeshStandardMaterial({ color, metalness, roughness: 0.39 }));
    mesh.position.set(x, y, z);
    g.add(mesh);
    return mesh;
}
function block(g, c, x, y, z, w, h, d, r = 0.35) {
    return part(g, new RoundedBoxGeometry(w, h, d, 2, r), c, x, y, z);
}
function pin(g, c, x, y, z, r, h, b = r) {
    return part(g, new CylinderGeometry(r, b, h, 40), c, x, y, z, 0.36);
}
function line(g, c, r, ...points) {
    const path = new CatmullRomCurve3(points.map((p) => new Vector3(...p)));
    return part(g, new TubeGeometry(path, 36, r, 12), c, 0, 0, 0);
}
function mark(g, text, x, y, z, w, h) {
    const canvas = document.createElement('canvas');
    canvas.width = 768;
    canvas.height = 112;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#faf6e8';
    ctx.textAlign = 'center';
    ctx.font = 'bold 85px sans-serif';
    ctx.fillText(text, 384, 87, 760);
    const map = new CanvasTexture(canvas);
    map.colorSpace = SRGBColorSpace;
    const o = part(g, new PlaneGeometry(w, h), 0xffffff, x, y, z);
    Object.assign(o.material, { transparent: true, map });
    o.rotation.x = -Math.PI / 2;
}
function plate(g, c, outline, y, h) {
    const s = new Shape();
    outline.forEach(([x, z], i) => (i ? s.lineTo(x, -z) : s.moveTo(x, -z)));
    s.closePath();
    const geo = new ExtrudeGeometry(s, { depth: h, bevelThickness: 0.24, bevelSize: 0.22, bevelSegments: 3 });
    return part(g, geo, c, 0, y, 0, 0.32).rotateX(-Math.PI / 2);
}
// Pivot at x=0. The cutting edge is at x=-13 and the 28 AWG notch is at x=-19.
function jaws(strip) {
    const tool = new Group();
    const halves = [-1, 1].map((s) => {
        const half = new Group();
        tool.add(half);
        const color = strip ? 0x07877a : 0x1264bb;
        const edge = strip
            ? [
                  [-25, 0],
                  [-25, 9],
                  [-6, 10],
                  [5, 7],
                  [7, 2],
                  [0, 0],
              ]
            : [
                  [-17, 0],
                  [-15, 2],
                  [-6, 8],
                  [3, 7],
                  [7, 3],
                  [0, 0],
              ];
        const mirror = (pts) => pts.map(([x, z]) => [x, z * s]);
        plate(half, dark, mirror(edge), -2, 4);
        if (strip) {
            const teeth = [[-24, 0.3]];
            for (let i = 0; i < 6; i++) {
                const r = 0.32 + i * 0.098,
                    x = -22 + i * 3;
                for (let j = 0; j <= 10; j++)
                    teeth.push([x - r * Math.cos((j * Math.PI) / 10), 0.27 + r * Math.sin((j * Math.PI) / 10)]);
            }
            plate(half, steel, mirror([...teeth, [-5, 2], [-24, 2]]), 2, 0.18);
            if (s === -1) mark(half, '30  28  26  24  22  20', -14, 2.35, -5, 18, 2.3);
        } else
            plate(
                half,
                bright,
                mirror([
                    [-16, 0.25],
                    [-6, 2.6],
                    [-5, 0.25],
                ]),
                2,
                0.16,
            );
        plate(
            half,
            dark,
            mirror([
                [-3, 5],
                [4, -6],
                [42, -19],
                [40, -11],
                [13, -3],
            ]),
            s > 0 ? -2 : 0.15,
            1.8,
        );
        const length = strip ? 119 : 98;
        line(half, color, 6.6, [26, 0, -s * 10], [44, 0, -s * 16], [length * 0.8, 0, -s * 20], [length, 0, -s * 19]);
        block(half, color, length, 0, -s * 19, 8, 13, 13, 4);
        for (let i = 0; i < 6; i++) block(half, color, length - 3 - i * 2.3, 6.4, -s * 19.6, 1, 0.65, 7);
        for (let i = 0; i < 2; i++) block(half, dark, 27 + 3 * i, 0, -s * 11, 1.5, 13.6, 14, 1).rotation.y = s * 0.3;
        line(half, bright, 0.75, [11, 0, -s * 4], [17, 0, -s * 2], [23, 0, 0]);
        if (s === 1) mark(half, strip ? '8PK-3001D' : 'PLATO   170', 61, 6.79, -18, 36, 5);
        return half;
    });
    for (const [r, y, c] of [
        [7, 2, dark],
        [5, 3, steel],
        [3, 4, bright],
    ])
        pin(tool, c, 0, y, 0, r, 1.2);
    block(tool, dark, 0, 4.65, 0, 4, 0.25, 0.85).rotation.y = 0.8;
    tool.userData.open = (a) => halves.forEach((h, i) => (h.rotation.y = (i ? 1 : -1) * a));
    return tool;
}
function handpiece() {
    const g = new Group();
    // Axial sections run from a tinned chisel to a flexible strain relief.
    for (const [a, b, r, t, c] of [
        [2, 11, 0.72, 2, bright],
        [11, 27, 2, 2.4, steel],
        [27, 32, 3, 3, dark],
        [32, 44, 3.3, 3.3, steel],
        [44, 48, 6, 6, gold],
        [48, 55, 8, 7, dark],
        [55, 96, 7, 6, 0x174556],
        [96, 134, 6, 5, dark],
        [134, 154, 4, 2, 0x343943],
        [154, 204, 1.6, 1.6, dark],
    ]) {
        pin(g, c, (a + b) / 2, 0, 0, t, b - a, r).rotation.z = -Math.PI / 2;
    }
    block(g, bright, 1, 0, 0, 2, 0.68, 1.6, 0.16);
    for (let x = 56; x < 85; x += 2.4) pin(g, 0x123340, x, 0, 0, 7.15 - (x - 55) / 42, 0.95).rotation.z = Math.PI / 2;
    for (let x = 135; x < 152; x += 3) pin(g, dark, x, 0, 0, 4.45 - (x - 135) / 10, 1.35).rotation.z = Math.PI / 2;
    return g;
}
function board() {
    const g = new Group();
    block(g, 0x145b57, 0, 1, 0, 12.7, 1.2, 20.32);
    for (const s of [-1, 1])
        for (let i = 0; i < 8; i++) {
            pin(g, gold, 5 * s, 1.62, i * 2.54 - 8.89, 0.91, 0.1);
            pin(g, dark, 5 * s, 1.69, i * 2.54 - 8.89, 0.46, 0.1);
        }
    block(g, dark, 0, 2.24, 0, 4, 1.25, 6);
    for (let i = 0; i < 8; i++) for (const s of [-1, 1]) block(g, bright, 2.42 * s, 1.9, i * 0.72 - 2.52, 1, 0.5, 0.35);
    for (const z of [-6, 6]) for (const x of [-2, 0, 2]) block(g, x ? steel : 0xc59256, x, 2, z, 1.3, 0.75, 2.6);
    return g;
}
export function workshop(cast) {
    const meter = m126();
    meter.g.position.set(0, 0, 0);
    meter.g.userData.set = meter.set;
    for (const [id, g] of Object.entries({
        multimeter: meter.g,
        stripper: jaws(true),
        cutters: jaws(false),
        iron: handpiece(),
        canL: motor(),
        canR: motor(),
        canT: motor(),
        camera: controlBoard(false),
        sensor: controlBoard(true),
        jawL: clip(),
        jawR: clip(),
        wick: flexible(),
        leftBoard: board(),
        rightBoard: board(),
    })) {
        g.scale.setScalar(0.001);
        cast.add(id, g);
    }
}

function controlBoard(sensor) {
    const g = new Group();
    const w = sensor ? 13 : 17.8,
        d = sensor ? 18 : 21;
    block(g, sensor ? 0x203950 : 0x146960, 0, 0, 0, w, 1, d);
    for (const sign of [-1, 1])
        for (let i = -3; i <= 3; i++) {
            pin(g, gold, sign * (w / 2 - 0.94), 0.53, i * 2.54, 0.82, 0.15);
            pin(g, dark, sign * (w / 2 - 0.94), 0.62, i * 2.54, 0.46, 0.1);
        }
    if (sensor) {
        block(g, dark, 0, 1.1, 0, 5.2, 1.2, 2.7);
        for (const x of [-1.35, 1.35]) pin(g, 0x6a96b2, x, 1.77, 0, 0.59, 0.2);
    } else {
        block(g, steel, 0, 1.7, 8, 8.9, 3.2, 6, 1);
        block(g, dark, 0, 1.7, 11, 7, 1.9, 0.25);
        block(g, 0x163f38, 0, 2, -3, 12, 1, 13);
        block(g, 0x191e25, 0, 3.3, -3, 8, 2, 8);
        for (const [r, y, c] of [
            [3.6, 4.6, dark],
            [3.1, 5.2, steel],
            [2.7, 5.55, dark],
            [1.9, 5.7, 0x35588c],
        ])
            pin(g, c, 0, y, -3, r, 0.48);
        pin(g, bright, 0.76, 5.97, -3.61, 0.4, 0.1);
    }
    return g;
}
function clip() {
    const g = new Group();
    for (const sign of [-1, 1]) {
        block(g, steel, 6, sign * 1.9, 0, 12, 1, 3.5).rotation.z = sign * 0.14;
        block(g, dark, 3, sign * 1.25, 0, 6, 0.8, 3.6);
        block(g, 0x25495a, 15, sign * 2, 0, 13, 4, 6, 1);
    }
    pin(g, bright, 11, 0, 0, 2.1, 7).rotation.x = Math.PI / 2;
    line(g, dark, 2, [19, 0, 0], [29, 2, 0], [38, 11, -6], [45, 20, -19]);
    return g;
}
function flexible() {
    const g = new Group();
    for (let i = 0; i < 14; i++) block(g, i % 2 ? 0xca7234 : 0xefaa62, -6, 0.14, (i - 7) * 0.11, 13, 0.19, 0.12, 0.04);
    return g;
}

function motor() {
    const g = new Group();
    pin(g, steel, 0, 0, 0, 3, 9.4);
    pin(g, dark, 0, -4.8, 0, 3, 0.4);
    pin(g, bright, 0, 5, 0, 1.3, 0.8);
    pin(g, bright, 0, 7, 0, 0.4, 4);
    for (const sign of [-1, 1])
        line(g, sign > 0 ? 0xd53f26 : 0x254764, 0.38, [sign, -5, 0], [sign, -6, 0], [sign, -7, 1], [sign, -7, 3]);
    return g;
}

// Continue each moulded lead from its strain relief in a smooth arc.
export function meterLead(c, side) {
    const g = new Group();
    const links = Array.from({ length: 24 }, () => pin(g, c, 0, 0, 0, 0.00122, 1));
    const up = new Vector3(0, 1, 0);
    g.userData.setEnds = (tip, end) => {
        const curve = new CatmullRomCurve3([
            end,
            new Vector3(side * 0.08, 0.005, 0.04),
            new Vector3(side * 0.068, 0.011, 0.072),
            tip.clone().add(new Vector3(0.005 * side, 0.016, -0.006)),
            tip,
        ]);
        const p = curve.getPoints(links.length);
        links.forEach((link, i) => {
            const delta = p[i + 1].clone().sub(p[i]);
            link.position.copy(p[i]).lerp(p[i + 1], 0.5);
            link.scale.y = delta.length() + 0.00065;
            link.quaternion.setFromUnitVectors(up, delta.normalize());
        });
    };
    return g;
}
