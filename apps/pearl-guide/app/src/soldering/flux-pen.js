// Millimetres along +Y, starting at the wet end of the felt nib.
import {
    BoxGeometry, CanvasTexture, CylinderGeometry, Group, LatheGeometry, Mesh,
    MeshStandardMaterial, SRGBColorSpace, Vector2,
} from 'three';
import { smooth, span } from '../anim.js';

const plastic = color => new MeshStandardMaterial({ color, roughness: 0.33 });
const blue = plastic(0x193baf);
const white = plastic(0xfafaff);
const band = plastic(0x709cd8);
const sky = plastic(0x8dc2fa);
const felt = new MeshStandardMaterial({ color: 0xf4d99d, roughness: 0.92 });

function turn(parent, finish, profile) {
    const shape = new LatheGeometry(profile.map(([y, r]) => new Vector2(r, y)), 64);
    parent.add(new Mesh(shape, finish));
}

// Wrap the print around the front of the barrel, reading from cap to plug.
function printLabel(body) {
    if (typeof document === 'undefined') return;
    const canvas = document.createElement('canvas');
    canvas.width = 1024;
    canvas.height = 384;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#151930';
    ctx.textAlign = 'center';
    ctx.font = 'bold 154px sans-serif';
    ctx.fillText('#951', 512, 182);
    ctx.font = 'bold 72px sans-serif';
    ctx.fillText('LOW-SOLIDS NO-CLEAN', 512, 301, 966);
    const map = new CanvasTexture(canvas);
    map.colorSpace = SRGBColorSpace;
    const wrap = new CylinderGeometry(7.04, 7.04, 47, 48, 1, true, -1.23, 2.46);
    const uv = wrap.attributes.uv;
    for (let i = 0; i < uv.count; i++) uv.setXY(i, uv.getY(i), 1 - uv.getX(i));
    const label = new Mesh(wrap, new MeshStandardMaterial({ map, transparent: true }));
    label.position.y = 42;
    body.add(label);
}

export function fluxPen() {
    const body = new Group();
    turn(body, felt, [[0, 0], [0, 0.17], [0.18, 0.34], [1.8, 0.73], [3.4, 0.73]]);
    turn(body, white, [[3, 0], [3, 1.1], [3.3, 1.36], [6, 1.36], [9, 4.4],
        [11.8, 4.4], [12, 6.5], [13, 6.85], [115, 6.85], [116, 6.4], [116, 0]]);
    turn(body, white, [[18, 7], [66, 7]]);
    turn(body, sky, [[66, 7], [113, 7]]);
    for (const y of [18, 65.5, 112.5]) turn(body, band, [[y, 7.06], [y + 1.1, 7.06]]);
    printLabel(body);
    return body;
}

export function penDisplay() {
    const body = fluxPen();
    body.rotation.set(0, -1.31, -Math.PI / 2, 'ZYX');
    body.position.set(0, 7.2, 0);
    const cap = new Group();
    body.add(cap);
    turn(cap, blue, [[-13, 0], [-13, 4.5], [-12.5, 5], [3, 5], [5, 6.4],
        [12, 6.5], [12, 5.25], [5.6, 5.15], [3, 4], [-12, 4], [-12, 0]]);
    const rib = new BoxGeometry(0.85, 15.5, 0.7);
    for (let i = 0; i < 14; i++) {
        const a = i * Math.PI / 7;
        const mesh = new Mesh(rib, blue);
        mesh.position.set(5.12 * Math.sin(a), -4.5, 5.12 * Math.cos(a));
        mesh.rotation.y = a;
        cap.add(mesh);
    }
    body.traverse(obj => { if (obj.isMesh) obj.castShadow = true; });
    function pose(u) {
        body.visible = u != null;
        if (!body.visible) return;
        // Pull straight until clear of the nib, then set the cap aside.
        const aside = smooth(span(u, 0.67, 0.9));
        cap.position.y = -23 * smooth(span(u, 0.39, 0.67));
        cap.position.x = -19 * Math.sin(1.31) * aside;
        cap.position.z = -19 * Math.cos(1.31) * aside;
    }
    return { body, pose };
}
