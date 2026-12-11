// Front panel and socket positions from ANENG's M126 product diagram. Units are millimetres.
import {
    CanvasTexture,
    CatmullRomCurve3,
    CylinderGeometry,
    Group,
    Mesh,
    MeshBasicMaterial,
    MeshStandardMaterial,
    PlaneGeometry,
    SRGBColorSpace,
    TubeGeometry,
    Vector3,
} from 'three';
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js';

const finish = (color) => new MeshStandardMaterial({ color, roughness: 0.52 });
const casing = finish(0x25272a),
    red = finish(0xc52b2b),
    black = finish(0x313237),
    metal = finish(0xb7bfc6);
function part(group, geometry, material, x, y, z) {
    const mesh = new Mesh(geometry, material);
    mesh.position.set(x, y, z);
    group.add(mesh);
    return mesh;
}
function disc(group, material, x, y, z, radius, height) {
    const m = part(group, new CylinderGeometry(radius, radius, height, 36), material, x, y, z);
    m.rotation.x = Math.PI / 2;
    return m;
}
function panel(group, w, h, x, y, z, paint) {
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(w * 10);
    canvas.height = Math.round(h * 10);
    const ctx = canvas.getContext('2d');
    ctx.scale(10, 10);
    const texture = new CanvasTexture(canvas);
    texture.colorSpace = SRGBColorSpace;
    const draw = (...args) => {
        paint(ctx, ...args);
        texture.needsUpdate = true;
    };
    draw();
    const surface = part(
        group,
        new PlaneGeometry(w, h),
        new MeshBasicMaterial({ map: texture, transparent: true, toneMapped: false }),
        x,
        y,
        z,
    );
    return { draw, surface };
}
function text(ctx, value, x, y, size, color) {
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.font = 'bold ' + size + 'px sans-serif';
    ctx.fillStyle = color;
    ctx.fillText(value, x, y);
}
// Seven-segment strokes, including the M126's idle reading and decimal point.
const strokes = [
    [1, 0, 5, 0], [6, 1, 6, 5], [6, 7, 6, 11], [1, 12, 5, 12],
    [0, 7, 0, 11], [0, 1, 0, 5], [1, 6, 5, 6],
];
const segments = {
    '0': '012345', '1': '12', '2': '01643', '3': '01623', '4': '5612',
    '5': '05623', '6': '056432', '7': '012', '8': '0123456', '9': '012356',
    '-': '6', A: '015624', I: '12',
};
function drawReading(c, value) {
    const width = [...value].reduce((w, ch) => w + (ch === '.' ? 2 : 8), 0);
    let x = (43 - width) / 2;
    c.strokeStyle = c.fillStyle = '#19231d';
    c.lineWidth = 1.1;
    for (const ch of value) {
        if (ch === '.') {
            c.fillRect(x - 0.5, 20.4, 1.2, 1.2);
            x += 2;
            continue;
        }
        c.beginPath();
        for (const n of segments[ch]) {
            const [x1, y1, x2, y2] = strokes[n];
            c.moveTo(x + x1, 9 + y1);
            c.lineTo(x + x2, 9 + y2);
        }
        c.stroke();
        x += 8;
    }
}
function leadPlug(group, x, color, side) {
    disc(group, finish(0xe7d8a4), x, -44, 29, 5.7, 0.8);
    disc(group, finish(0x0b0b0b), x, -44, 29.6, 4.25, 0.8);
    const plug = new Group();
    group.add(plug);
    disc(plug, metal, 0, 0, 3, 1.8, 6);
    disc(plug, color, 0, 0, 12, 4, 12);
    const curve = new CatmullRomCurve3(
        [
            [0, 0, 17],
            [0, -4, 21],
            [side * 8, -14, 20],
            [side * 28, -19, 6],
            [side * 50, -21, -17],
            [side * 62, -47, -19],
        ].map((p) => new Vector3(...p)),
    );
    part(plug, new TubeGeometry(curve, 32, 1.25, 10, false), color, 0, 0, 0);
    plug.position.set(x, -44, 25);
    return plug;
}
export function m126() {
    const g = new Group();
    // Face up on the mat, with the lower sockets towards the viewer.
    g.rotation.x = -Math.PI / 2;
    g.position.set(0, 1, -56);
    part(g, new RoundedBoxGeometry(63, 126, 28, 4, 6), casing, 0, 0, 14);
    panel(g, 56, 116, 0, 0, 28.1, (c) => {
        c.clearRect(0, 0, 56, 116);
        text(c, 'ANENG', 14, 6, 4.4, '#f4f4ed');
        text(c, 'M126', 44, 6, 4.4, '#f4f4ed');
        c.fillStyle = '#dfaf30';
        c.fillRect(5, 12, 46, 34);
        text(c, '6000 COUNTS', 15, 49, 2.6, 'white');
        text(c, 'TRUE RMS', 44, 49, 2.6, 'white');
        for (const [x, y, caption] of [
            [10, 65, 'HOLD'],
            [28, 71, 'SEL'],
            [46, 65, 'N/L'],
        ]) {
            c.fillStyle = '#bd2629';
            c.beginPath();
            c.roundRect(x - 8, y - 6, 16, 12, 3);
            c.fill();
            text(c, caption, x, y, 4.2, 'white');
        }
        text(c, 'COM', 15, 88, 5.4, 'white');
        text(c, 'INPUT', 41, 88, 5.1, '#ffd153');
    });
    const { draw, surface } = panel(g, 43, 29, 0, 28.5, 28.4, (c, value = '', unit = '') => {
        c.fillStyle = value ? '#b9c9b1' : '#99a498';
        c.fillRect(0, 0, 43, 29);
        if (!value) return;
        text(c, 'AUTO', 8, 5, 3.2, '#213127');
        drawReading(c, value);
        text(c, unit, 35, 24, 4.8, '#223125');
    });
    // The inset uses the live LCD texture, so the response changes with the actual probe contact.
    const inset = new Group();
    part(inset, new RoundedBoxGeometry(45, 36, 1.5, 2, 0.7), casing, 0, 0, 0);
    part(inset, new PlaneGeometry(43, 29), surface.material, 0, -2.4, 0.82);
    panel(inset, 40, 4, 0, 15.1, 0.83, c => text(c, 'ЭКРАН M126', 20, 2, 3.5, '#fcfcfa'));
    const plugs = [leadPlug(g, -13, black, -1), leadPlug(g, 13, red, 1)];
    const press = disc(g, finish(0xf4c65c), 0, -13, 28.8, 2, 0.7);
    let last = '';
    function set({ blackLift = 0, redLift = 0, power = false, value = '', unit = '' }) {
        // First bring the free plug over the socket, then push it straight into the jack.
        plugs[0].position.x = -13 - Math.max(0, blackLift - 10) * 0.95;
        plugs[1].position.x = 13 + Math.max(0, redLift - 10) * 0.95;
        plugs[0].position.z = 25 + Math.min(blackLift, 10);
        plugs[1].position.z = 25 + Math.min(redLift, 10);
        press.visible = power;
        if (value + '|' + unit !== last) {
            draw(value, unit);
            last = value + '|' + unit;
        }
    }
    return { g, inset, set };
}
