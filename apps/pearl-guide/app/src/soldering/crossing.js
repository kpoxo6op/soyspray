// The two faces of each board are registered to the holes in the opened kit.
// Model coordinates are millimetres; the existing stage uses metres.
import {
    BoxGeometry,
    BufferAttribute,
    CanvasTexture,
    CatmullRomCurve3,
    Color,
    CylinderGeometry,
    DoubleSide,
    ExtrudeGeometry,
    Group,
    LatheGeometry,
    Mesh,
    MeshStandardMaterial,
    Path,
    Shape,
    ShapeGeometry,
    SphereGeometry,
    SRGBColorSpace,
    TextureLoader,
    TubeGeometry,
    Vector2,
    Vector3,
} from 'three';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import { tipChange, cleaner } from './goot.js';
import { controllerTools } from './u1.js';
import { penDisplay } from './flux-pen.js';
import layout from './post-layout.json' with { type: 'json' };

const pi = Math.PI;
const mat = (color, roughness = 0.45, metalness = 0) => new MeshStandardMaterial({ color, roughness, metalness });
const black = mat(0x17191c),
    edge = mat(0x635544),
    tin = mat(0xc6ccd0, 0.23, 0.84),
    lead = mat(0xb7bec5, 0.36, 0.8);
const red = mat(0xbd301c),
    white = mat(0xdbd8cb),
    rubber = mat(0x25282b, 0.78),
    tan = mat(0xc99969);
const mesh = (g, m) => {
    const o = new Mesh(g, m);
    o.castShadow = true;
    o.receiveShadow = true;
    return o;
};
function place(parent, obj, x = 0, y = 0, z = 0) {
    parent.add(obj);
    obj.position.set(x, y, z);
    return obj;
}
function box(p, m, x, y, z, w, h, d) {
    return place(p, mesh(new BoxGeometry(w, h, d), m), x, y, z);
}
function rod(p, m, a, b, r, r2 = r) {
    const va = new Vector3(...a),
        vb = new Vector3(...b),
        delta = vb.clone().sub(va);
    const o = mesh(new CylinderGeometry(r2, r, delta.length(), 16), m);
    o.position.copy(va).lerp(vb, 0.5);
    o.quaternion.setFromUnitVectors(new Vector3(0, 1, 0), delta.normalize());
    p.add(o);
    return o;
}
function path(p, m, pts, r) {
    const curve = new CatmullRomCurve3(pts.map((a) => new Vector3(...a)));
    return place(p, mesh(new TubeGeometry(curve, 24, r, 8, false), m));
}
// Combine rigid pieces by material; each animated part remains independently movable.
function pack(g) {
    const sets = new Map();
    for (const o of [...g.children]) {
        if (!o.isMesh || Array.isArray(o.material)) continue;
        o.updateMatrix();
        const geo = o.geometry.index ? o.geometry.toNonIndexed() : o.geometry.clone();
        geo.applyMatrix4(o.matrix);
        if (!sets.has(o.material)) sets.set(o.material, []);
        sets.get(o.material).push(geo);
        g.remove(o);
    }
    for (const [m, geos] of sets) g.add(mesh(mergeGeometries(geos), m));
    return g;
}
function skin(name) {
    const path =
        typeof __PEARL_PHOTOS__ === 'undefined'
            ? 'data/crossing/' + name + '.webp'
            : __PEARL_PHOTOS__['crossing/' + name];
    const t = new TextureLoader().load(path);
    t.colorSpace = SRGBColorSpace;
    t.anisotropy = 8;
    const m = mat(0xffffff, 0.55, 0.1);
    m.map = t;
    m.side = DoubleSide;
    return m;
}
const boardThickness = 1.5;
function board(shape, front, back, uv, reverseU = false, faceShape = shape) {
    const g = new Group();
    const side = new ExtrudeGeometry(shape, { depth: boardThickness, bevelEnabled: false, curveSegments: 8 });
    const rim = mat(edge.color);
    const hidden = mat(0);
    hidden.visible = false;
    place(g, mesh(side, [hidden, rim]), 0, 0, -boardThickness / 2);
    for (const [sign, m] of [
        [1, front],
        [-1, back],
    ]) {
        const geo = new ShapeGeometry(faceShape, 12),
            pos = geo.attributes.position,
            coords = [];
        for (let i = 0; i < pos.count; i++) {
            const [u, v] = uv(pos.getX(i), pos.getY(i), sign);
            coords.push(sign < 0 && reverseU ? 1 - u : u, v);
        }
        geo.setAttribute('uv', new BufferAttribute(new Float32Array(coords), 2));
        if (sign < 0) {
            const ids = geo.index.array;
            for (let i = 0; i < ids.length; i += 3) [ids[i + 1], ids[i + 2]] = [ids[i + 2], ids[i + 1]];
            geo.computeVertexNormals();
        }
        place(g, mesh(geo, m), 0, 0, (sign * boardThickness) / 2);
    }
    return g;
}
function hole(s, x, y, r) {
    const h = new Path();
    h.absarc(x, y, r, 0, 2 * pi, true);
    s.holes.push(h);
}
const [R, Y, G, Q, R1, R2] = layout.pads;
const displayPads = [46.5, 31.26].flatMap((y) => Array.from({ length: 5 }, (_, i) => [-18.5 + 2.54 * i, y]));
const postFaceZ = boardThickness / 2;
const drillRadius = 0.45;
const landRadius = 0.92;
const postPads = [...layout.pads.flat(), ...displayPads].map((point, i) => ({
    x: point[0], y: point[1],
    square: point === R[0] || point === Y[0] || point === G[0],
    rx: Q.includes(point) ? 0.64 : landRadius,
    pixels: layout.padPhotoPixels[i], // component x/y, solder x/y in the two 850 × 1100 photographs
}));
function landContour(pad) {
    const { x, y, square } = pad, r = landRadius;
    const outline = new Shape();
    if (square) {
        outline.moveTo(x - r, y - r);
        outline.lineTo(x + r, y - r);
        outline.lineTo(x + r, y + r);
        outline.lineTo(x - r, y + r);
        outline.closePath();
    } else outline.absellipse(x, y, pad.rx, r, 0, 2 * pi, true, 0);
    return outline;
}
function postUV(x, y, sign) {
    // The two photos were taken at different angles. Pin each land perimeter to its own
    // photographed centre. The intervening face triangles carry the original traces and legends.
    const pad = postPads.find(p => Math.abs(x - p.x) <= p.rx + 1e-4 && Math.abs(y - p.y) <= landRadius + 1e-4);
    const i = sign > 0 ? 0 : 2;
    if (!pad) {
        const at = layout.outline.findIndex(([px, py]) => Math.abs(px - x) < 1e-4 && Math.abs(py - y) < 1e-4);
        const rim = layout.outlinePhotoPixels[at];
        return rim ? [rim[i] / 850, 1 - rim[i + 1] / 1100] : [(x * 20 + 700) / 850, (40 + y * 20) / 1100];
    }
    // Sample just outside the photographed metal. All metal and the open bore are geometry.
    const scale = 23 / landRadius;
    return [(pad.pixels[i] + (x - pad.x) * scale) / 850, 1 - (pad.pixels[i + 1] - (y - pad.y) * scale) / 1100];
}
function postBoard() {
    const outline = layout.outline.map(a => new Vector2(...a));
    const core = new Shape(outline), mask = new Shape(outline);
    const plating = new Group(), finish = mat(0xb8b6ac, 0.42, 0.62);
    const barrel = new CylinderGeometry(drillRadius, drillRadius, 2 * postFaceZ, 24, 1, true);
    const lining = mat(0x797369, 0.55, 0.5);
    lining.side = DoubleSide;
    barrel.rotateX(pi / 2);
    finish.side = DoubleSide;
    for (const pad of postPads) {
        const { x, y } = pad;
        const land = landContour(pad);
        mask.holes.push(land);
        hole(land, x, y, drillRadius);
        const annulus = new ShapeGeometry(land, 12);
        for (const z of [-postFaceZ, postFaceZ]) place(plating, mesh(annulus, finish), 0, 0, z);
        place(plating, mesh(barrel, lining), x, y);
    }
    const g = board(core, skin('post-face'), skin('post-rear'), postUV, false, mask);
    g.add(pack(plating));
    return g;
}
// Local X/Z of the four slots when the USB corner is at the far left.
const slots = [
    [-32.43, -35.93, pi / 2],
    [36.43, -32.09, 0],
    [33.2, 35.44, -pi / 2],
    [-36.62, 32.44, pi],
];
function roadBoard() {
    const s = new Shape(
        [
            [-50, -50],
            [50, -50],
            [50, 50],
            [-50, 50],
        ].map((a) => new Vector2(...a)),
    );
    for (const [x, z, angle] of slots) {
        const w = Math.abs(Math.cos(angle)) > 0.5 ? 8 : 1.7,
            h = w === 8 ? 1.7 : 8;
        const p = new Path();
        p.moveTo(x - w / 2, -z - h / 2);
        p.lineTo(x + w / 2, -z - h / 2);
        p.lineTo(x + w / 2, -z + h / 2);
        p.lineTo(x - w / 2, -z + h / 2);
        p.closePath();
        s.holes.push(p);
    }
    return board(s, skin('road'), skin('logic'), (x, y) => [x / 100 + 0.5, y / 100 + 0.5], true);
}
// Rear board face is at -0.75 mm. The solder cone ends at -1.99 mm.
export const resistorCutZ = -2.55;
function resistor(pads, bands) {
    const g = new Group(),
        [[x1, y1], [x2, y2]] = pads,
        y = (y1 + y2) / 2,
        x = (x1 + x2) / 2;
    rod(g, lead, [x1, y1, resistorCutZ], [x1, y1, 1.8], 0.22);
    rod(g, lead, [x2, y2, resistorCutZ], [x2, y2, 1.8], 0.22);
    path(
        g,
        lead,
        [
            [x1, y1, 1.8],
            [x, y1 - 0.75, 2.25],
            [x, y, 2.25],
            [x, y2 + 0.75, 2.25],
            [x2, y2, 1.8],
        ],
        0.22,
    );
    const body = mesh(
        new LatheGeometry(
            [
                [-3.1, 0.25],
                [-2.8, 0.95],
                [-2.2, 1.04],
                [-1.7, 0.9],
                [1.7, 0.9],
                [2.2, 1.04],
                [2.8, 0.95],
                [3.1, 0.25],
            ].map(([a, r]) => new Vector2(r, a)),
            32,
        ),
        tan,
    );
    place(g, body, x, y, 2.25);
    bands.forEach((c, i) =>
        place(
            g,
            mesh(
                new CylinderGeometry(i === 0 || i === 3 ? 1.04 : 0.925, i === 0 || i === 3 ? 1.04 : 0.925, 0.42, 32),
                mat(c),
            ),
            x,
            y + [2.18, 0.85, -0.3, -2.18][i],
            2.25,
        ),
    );
    return pack(g);
}
function led(pads, color) {
    const g = new Group(),
        [[a, y], [b, y2]] = pads,
        x = (a + b) / 2;
    rod(g, lead, [a, y, -2], [a, y, 2], 0.23);
    rod(g, lead, [b, y2, -2], [b, y2, 2], 0.23);
    const resin = mat(color, 0.18, 0.2);
    const lens = mesh(
        new LatheGeometry(
            [
                [0, 0],
                [2.8, 0],
                [2.8, 0.65],
                [2.5, 0.75],
                [2.5, 4.5],
                [2.4, 5.25],
                [2.0, 6.0],
                [1.3, 6.6],
                [0.55, 6.88],
                [0, 6.95],
            ].map((a) => new Vector2(...a)),
            32,
        ),
        resin,
    );
    place(g, lens, x, y, 1.1);
    lens.rotation.x = pi / 2;
    return { g: pack(g), resin };
}
function transistor() {
    const g = new Group(),
        x = Q[1][0],
        y = Q[1][1];
    for (const [px, py] of Q) rod(g, lead, [px, py, -2], [px, py, 3], 0.2);
    const s = new Shape();
    s.moveTo(-2.5, 1);
    s.lineTo(2.5, 1);
    s.bezierCurveTo(2.7, -3.5, -2.7, -3.5, -2.5, 1);
    place(g, mesh(new ExtrudeGeometry(s, { depth: 4.4, bevelEnabled: false }), black), x, y, 2.1);
    return pack(g);
}
const digitPatterns = [
    '1111110',
    '0110000',
    '1101101',
    '1111001',
    '0110011',
    '1011011',
    '1011111',
    '1110000',
    '1111111',
    '1111011',
];
function display() {
    const g = new Group(),
        x = -13.42,
        y = 38.88;
    for (const [px, py] of displayPads) rod(g, lead, [px, py, -2], [px, py, 1.8], 0.24);
    box(g, white, x, y, 4.0, 12.5, 19, 6.4);
    box(g, black, x, y, 7.27, 12.35, 18.8, 0.22);
    const segs = [],
        glass = mat(0x533b38, 0.3);
    for (const [dx, dy, angle] of [
        [0, 5.9, 0],
        [3.15, 3, pi / 2],
        [3.15, -3, pi / 2],
        [0, -5.9, 0],
        [-3.15, -3, pi / 2],
        [-3.15, 3, pi / 2],
        [0, 0, 0],
    ]) {
        const s = new Shape(
            [
                [-2.85, 0],
                [-2.28, -0.54],
                [2.28, -0.54],
                [2.85, 0],
                [2.28, 0.54],
                [-2.28, 0.54],
            ].map((a) => new Vector2(...a)),
        );
        const m = glass.clone(),
            o = mesh(new ShapeGeometry(s), m);
        place(g, o, x + dx, y + dy, 7.41);
        o.rotation.z = angle;
        segs.push(m);
    }
    rod(g, glass, [x + 4.7, y - 6.2, 7.37], [x + 4.7, y - 6.2, 7.43], 0.52);
    return { g: pack(g), segs };
}
function fillet(x, y, radius) {
    const profile = [
        [0, 0],
        [radius, 0],
        [radius * 0.9, 0.13],
        [radius * 0.7, 0.31],
        [0.43, 0.63],
        [0.25, 1.15],
        [0.19, 1.23],
        [0, 1.23],
    ];
    const o = mesh(
        new LatheGeometry(
            profile.map((a) => new Vector2(...a)),
            24,
        ),
        tin,
    );
    o.rotation.x = -pi / 2;
    const g = new Group();
    place(g, o);
    g.position.set(x, y, -postFaceZ);
    return g;
}
function makePost(pcb) {
    const g = new Group();
    g.add(pcb.clone());
    const lamps = [led(R, 0xc41e28), led(Y, 0xefb417), led(G, 0x259342)],
        digit = display();
    const parts = [
        resistor(R1, [0xb8201d, 0x111111, 0x6a351e, 0xac893f]),
        resistor(R2, [0x6a351e, 0x111111, 0xdb6826, 0xac893f]),
        transistor(),
        digit.g,
        ...lamps.map((l) => l.g),
    ];
    const joints = [R1, R2, Q, displayPads, R, Y, G].map(row =>
        row.map(([x, y]) => fillet(x, y, row === Q ? 0.55 : 0.77)),
    );
    const tails = [R1, R2, Q, displayPads, R, Y, G].map((row, i) => {
        const bundle = new Group();
        row.forEach(([x, y], j) => {
            const tail = new Group();
            place(bundle, tail, x, y, i < 2 ? resistorCutZ : -2);
            const end = i >= 4 ? (j === 0 ? -15 : -11) : -7;
            rod(tail, lead, [0, 0, 0], [0, 0, end - tail.position.z], 0.21);
        });
        parts[i].add(bundle);
        return bundle;
    });
    const seams = [];
    for (const side of [-1, 1])
        for (const x of [-3.25, -1.1, 1.1, 3.25]) {
            const seam = new Group(),
                profile = new Shape();
            profile.moveTo(0, 0);
            profile.lineTo(1.45, 0);
            profile.quadraticCurveTo(0.35, 0.35, 0, 1.25);
            profile.closePath();
            // Perpendicular pads meet along the post's x axis.
            const solder = mesh(new ExtrudeGeometry(profile, { depth: 0.98, bevelEnabled: false }), tin);
            solder.rotation.y = side > 0 ? -Math.PI / 2 : Math.PI / 2;
            place(seam, solder);
            seam.position.set(x, 5.56, side * 0.76);
            g.add(seam);
            seams.push(seam);
        }
    g.add(...parts, ...joints.flat());
    return { g, parts, joints, lamps, digit, tails, seams };
}
function chip() {
    const g = new Group();
    box(g, black, 0, 0, 1.65, 7.35, 18.1, 1.75);
    const mark = mat(0x8f9293);
    rod(g, mark, [-2.65, 7.9, 2.53], [-2.65, 7.9, 2.57], 0.46);
    return pack(g);
}
function socket() {
    const g = new Group();
    // The mouth is the board-edge end (+y). A solid dark rear wall separates
    // it from the two solder tails, which emerge towards the "micro" legend.
    box(g, tin, 0, 0, 2.85, 7.8, 8.3, .38);
    box(g, tin, 0, 0, .28, 6.3, 8.3, .38);
    for (const sign of [-1, 1]) {
        box(g,tin,sign*3.77,0,2.08,.35,8.3,1.6);
        const bevel=box(g,tin,sign*3.42,0,.94,.36,8.3,1.55);
        bevel.rotation.y=sign*.48;
        box(g,tin,sign*3.7,.25,-.65,.62,1.3,2.5);
    }
    box(g,black,0,-3.77,1.53,7.25,.65,2.52);
    box(g,black,0,.06,1.34,5.9,5.9,.53);
    for(let i=-2;i<=2;i++)box(g,tin,i*.72,1.6,1.64,.22,2.8,.11);
    for (const x of [-1.28, 1.28]) box(g, tin, x, -4.62, .21, .64, 1.7, .32);
    return pack(g);
}
function switches() {
    const g = new Group();
    box(g, tin, 0, 0, 2, 8.1, 3.45, 3);
    for (const x of [-4, -2, 0, 2, 4]) box(g, lead, x, 0, -0.8, 0.48, 0.65, 3.5);
    pack(g);
    const slider = box(g, black, -1.6, -2.4, 2.5, 2.25, 2.7, 1.55);
    g.userData.slider = slider;
    return g;
}
function capacitor(ceramic) {
    const g = new Group(),
        h = ceramic ? 5 : 10;
    for (const y of [-1.25, 1.25]) rod(g, lead, [0, y, -3], [0, y, 2.1], 0.2);
    if (ceramic) {
        const o = place(g, mesh(new SphereGeometry(2.6, 20, 16), mat(0xbd6335)), 0, 0, 3.6);
        o.scale.set(0.42, 1, 1);
    } else {
        rod(g, black, [0, 0, 1], [0, 0, h], 2.45);
        rod(g, tin, [0, 0, h], [0, 0, h + 0.15], 2.18);
        box(g, white, 0, -2.38, 5.7, 1.3, 0.2, 8.6);
        for (const z of [3.1, 5.6, 8.1]) box(g, black, 0, -2.5, z, 0.78, 0.15, 0.2);
    }
    return pack(g);
}
function usbLead() {
    const g = new Group();
    box(g, tin, 0, 0, 1.5, 6.6, 4.7, 1.7);
    box(g, rubber, 0, 6.9, 1.55, 9.3, 10, 4.8);
    for (let i = 0; i < 4; i++) box(g, rubber, 0, 12 + i * 1.3, 1.5, 5.4 - i * 0.5, 1.25, 3.5);
    path(
        g,
        rubber,
        [
            [0, 16, 1.5],
            [1, 28, 1.5],
            [7, 42, 2],
            [21, 55, 2],
        ],
        1.5,
    );
    return pack(g);
}
function snips() {
    const g = new Group();
    for (const side of [-1, 1]) {
        const arm = place(g, new Group());
        const shape = new Shape(
            [
                [0, 0],
                [1.7 * side, 1.1],
                [2.65 * side, 7.6],
                [0, 10],
                [0, 3.5],
            ].map((a) => new Vector2(...a)),
        );
        place(arm, mesh(new ExtrudeGeometry(shape, { depth: 1, bevelEnabled: false }), tin), 0, -8, 0);
        rod(arm, tin, [0, 0, 0.5], [-side * 3.4, 14, 4.5], 1.7);
        rod(arm, mat(0x146499), [-side * 3.4, 12, 4.2], [-side * 7, 39, 10], 3.1, 2.2);
        pack(arm);
    }
    return g;
}
// Workpiece and clip tips use the same bench coordinates in both seam views.
export function seamPoint([x, y, z], side) {
    const a = side * Math.PI / 5;
    return [x * Math.cos(a) - (y - 34) * Math.sin(a), 60 + x * Math.sin(a) + (y - 34) * Math.cos(a), z];
}
// The four insulated clips grasp the outer edge. Keep the openings for
// the posts, USB socket, and the whole length of both rows free.
function controllerStand() {
    const g = new Group();
    box(g, rubber, 39, 4, 0, 111, 8, 119);
    for (const z of [-32, 32]) rod(g, black, [39, 8, z], [39, 8.6, z], 15);
    box(g, black, 79, 8, 0, 30, 3, 43);
    box(g, mat(0xe1b657, 0.95), 79, 9.5, 0, 25, 2, 38);
    const arms = [
        [[-7, 8, -47], [-55, 33, -88], [-42, 70, -81], [-41, 63, -44]],
        [[78, 8, -48], [96, 41, -86], [44, 72, -76], [19, 63, -44]],
        [[82, 8, 48], [119, 35, 43], [82, 68, 26], [44, 63, 21]],
        [[-6, 8, 48], [-33, 36, 92], [-24, 67, 81], [-23, 63, 44]],
    ];
    for (const [base, elbow, hinge, end] of arms) {
        const curve = new CatmullRomCurve3([base, elbow, hinge].map(p => new Vector3(...p)));
        const count = Math.ceil(curve.getLength() / 6);
        for (let i = 0; i < count; i++) {
            rod(g, rubber, curve.getPointAt(i / count).toArray(), curve.getPointAt((i + 1) / count).toArray(), 4, 2.4);
        }
        const back = (f, h = 0) => end.map((v, i) => v + f * (hinge[i] - v) + (i === 1 ? h : 0));
        rod(g, tin, hinge, back(0.52), 2.3, 2);
        rod(g, lead, back(0.55, -2.6), back(0.55, 2.6), 1.2);
        for (const sign of [-1, 1]) {
            const jaw = f => [back(f)[0], 63 + sign * 1.92, back(f)[2]];
            rod(g, lead, back(0.56), jaw(0.31), 1.3, 1.04);
            rod(g, rubber, jaw(0.32), jaw(0), 1.17);
        }
    }
    return pack(g);
}
function fixture(workpiece = 'upright') {
    const g = new Group();
    box(g, rubber, 0, 3, -70, 83, 6, 59);
    for (const x of [-26, 26]) rod(g, black, [x, 6, -71], [x, 6.6, -71], 9);
    box(g, black, 0, 6.5, -49, 31, 2.7, 14);
    box(g, mat(0xdfb550, 0.95), 0, 8.1, -49, 27, 1.5, 11);
    const tips = workpiece === 'caps' ? [
        [-22, 63, -49.6], [22, 63, -49.6], [-41, 77, -52], [39, 83, -56],
    ] : workpiece === 'face' ? [
        [-34, 36, -14], [3.7, 36, 20], [-41, 77, -52], [39, 83, -56],
    ] : workpiece === 'flat' ? [
        [-34, 36, 14], [3.7, 36, -20], [-41, 77, -52], [39, 83, -56],
    ] : typeof workpiece === 'number' ? [
        [-22, 34, -49.6], [22, 34, -49.6], [-32.43, 67.2, -1.9], [39, 83, -56],
    ].map((p, i) => i < 3 ? seamPoint(p, workpiece) : p) : [
        [-34, 52, -1],
        [4, 27, -1],
        [-41, 77, -52],
        [39, 83, -56],
    ];
    for (let i = 0; i < 4; i++) {
        const [x, y, z] = tips[i],
            sx = i % 2 ? 33 : -33,
            sz = i < 2 ? -49 : -90;
        // Reach the narrow tab from its open side, clear of both resistor footprints.
        const sideClip = i === 1 && (workpiece === 'face' || workpiece === 'flat');
        const back = d => [x + (sideClip ? d : 0), y + d * 0.3, z - (sideClip ? 0 : d)];
        const curve = new CatmullRomCurve3(
            [
                [sx, 5, sz],
                [sx * 1.22, 27, sz + 2],
                [sx * 1.22, y + 9, z - 28],
                back(13),
            ].map((a) => new Vector3(...a)),
        );
        for (let k = 0; k < 22; k++) {
            const p = curve.getPointAt(k / 21),
                o = mesh(new SphereGeometry(2.75, 12, 8), rubber);
            place(g, o, p.x, p.y, p.z);
        }
        rod(g, tin, back(13), back(1), 1.65, 0.95);
        for (const d of [-0.8, 0.8]) {
            const [a, b] = [back(6), back(0)];
            a[sideClip ? 2 : 0] += d;
            b[sideClip ? 2 : 0] += d;
            rod(g, tin, a, b, 0.65, 0.32);
        }
    }
    return pack(g);
}
// The moulded silicone mat has trays along the back and a flat work area.
export function matSurface() {
    const canvas = document.createElement('canvas');
    canvas.width = 1536;
    canvas.height = 1024;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#189ebc';
    ctx.fillRect(0, 0, 1536, 1024);
    function tray(x, y, w, h, r) {
        ctx.beginPath();
        ctx.moveTo(x + r, y);
        ctx.arcTo(x + w, y, x + w, y + h, r);
        ctx.arcTo(x + w, y + h, x, y + h, r);
        ctx.arcTo(x, y + h, x, y, r);
        ctx.arcTo(x, y, x + w, y, r);
        ctx.closePath();
        ctx.fillStyle = '#148fae';
        ctx.fill();
        ctx.lineWidth = 3;
        ctx.strokeStyle = '#37b6ce';
        ctx.stroke();
        ctx.save();
        ctx.clip();
        ctx.translate(1.5, 3);
        ctx.lineWidth = 6;
        ctx.strokeStyle = '#147d99';
        ctx.stroke();
        ctx.restore();
    }
    for (const [x, w] of [
        [14, 125],
        [146, 118],
        [271, 180],
        [458, 498],
        [963, 557],
    ])
        tray(x, 12, w, 95, 7);
    for (let i = 0; i < 48; i++) for (let j = 0; j < 2; j++) tray(15 + i * 31, 119 + j * 31, 26, 25, 3);
    for (let i = 0; i < 13; i++) tray(15, 191 + i * 58, 63, 44, 9);
    tray(100, 192, 540, 101, 8);
    const tex = new CanvasTexture(canvas);
    tex.colorSpace = SRGBColorSpace;
    tex.anisotropy = 8;
    return tex;
}
function metalStand() {
    const g = new Group();
    box(g, tin, 0, 1.4, 0, 50, 2, 37);
    for (const x of [-8, 8])
        path(
            g,
            tin,
            [
                [x, 2, -8],
                [x, 10, -7],
                [x, 15, -2],
                [x, 12, 4],
                [x, 7, 8],
            ],
            1.35,
        );
    return pack(g);
}
export function crossing() {
    const root = new Group();
    root.scale.setScalar(0.001);
    const pcb = postBoard(),
        work = makePost(pcb),
        road = roadBoard();
    // A separate bench row shows which loose uprights have been completed.
    // Share the populated board geometry with the working model.
    const batch = new Group();
    const batchBoards = [-81, -27, 27, 81].map(x => {
        const board = makePost(pcb);
        place(batch, board.g, x + 15, 9, 24);
        board.g.rotation.x = -pi / 2;
        return board;
    });
    root.add(batch);
    const boardUnit = new Group(),
        top = new Group(),
        under = new Group();
    under.rotation.y = pi;
    boardUnit.add(road, top, under);
    boardUnit.rotation.x = -pi / 2;
    const cpu = place(under, chip(), 0.15, -21.14, 0.76),
        usb = place(under, socket(), 43.6, 46.38, 0.76);
    const marker = penDisplay();
    const exchange = tipChange(), clean = cleaner(), support = controllerStand();
    root.add(marker.body, exchange.body, clean.body, support);
    const showU1 = controllerTools(cpu, place(under, new Group(), 0.15, -21.14, 0.76));
    const sw = place(top, switches(), -38.16, -47.23, 0.76),
        c1 = place(top, capacitor(false), 45.9, -45.3, 0.76),
        c2 = place(top, capacitor(true), 41.2, -45.5, 0.76);
    const posts = slots.map(([x, z, angle]) => {
        const p = makePost(pcb);
        place(top, p.g, x, -z, -4.8);
        p.g.rotation.order = 'XYZ';
        p.g.rotation.x = pi / 2;
        p.g.rotation.y = angle;
        return p;
    });
    const base = place(root, new Group(), 0, 7, 0);
    base.add(boardUnit);
    const cable = place(under, usbLead(), 43.79, 50.4, 0.76);
    const cutters = place(root, snips());
    const holder = place(root, fixture()),
        roadHolders = [place(root, fixture(1)), place(root, fixture(-1))],
        faceHolder = place(root, fixture('face')),
        capHolder = place(root, fixture('caps')),
        flatHolder = place(root, fixture('flat')),
        stand = place(root, metalStand(), 112, 0, 8);
    function looseResistor(bands) {
        const g = place(root, new Group());
        rod(g, lead, [-17, 0, 0], [17, 0, 0], 0.21);
        rod(g, tan, [-3.1, 0, 0], [3.1, 0, 0], 1.04);
        for (const [i, color] of bands.entries()) {
            const x = -2.2 + i * 1.35;
            rod(g, mat(color), [x, 0, 0], [x + 0.42, 0, 0], 1.06);
        }
        return pack(g);
    }
    const loose = looseResistor([0xb8201d, 0x111111, 0x6a351e, 0xac893f]);
    const loose10k = looseResistor([0x6a351e, 0x111111, 0xf38120, 0xac893f]);
    place(root, work.g, 0, 13, 0);
    return {
        root,
        batch,
        batchBoards,
        base,
        work,
        posts,
        slots,
        holder,
        roadHolders,
        faceHolder,
        capHolder,
        flatHolder,
        stand,
        loose,
        loose10k,
        cable,
        cutters,
        boardUnit,
        showU1, marker, exchange, clean, support,
        extras: [cpu, usb, sw, c1, c2],
    };
}
export function lightPost(p, seconds, index, on) {
    const count = 9 - (Math.floor(seconds) % 10),
        phase = Math.floor(seconds / 5) % 4;
    const signal = index % 2 === 0 ? [2, 1, 0, 0][phase] : [0, 0, 2, 1][phase];
    p.lamps.forEach((l, i) => {
        l.resin.emissive.copy(on && i === signal ? l.resin.color : new Color(0));
        l.resin.emissiveIntensity = 1.7;
    });
    p.digit.segs.forEach((s, i) => {
        const lit = on && digitPatterns[count][i] === '1';
        s.color.setHex(lit ? 0xff392e : 0x593b37);
        s.emissive.setHex(lit ? 0xc8170c : 0);
    });
}
