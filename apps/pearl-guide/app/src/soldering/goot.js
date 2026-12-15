// TS1430 silhouette and collar, with the PX-2 style tip stack. The axis runs
// from the end of the tip towards the cord. Axial stations are illustrative.
import {
    BoxGeometry, DoubleSide, Group, LatheGeometry, Mesh, MeshStandardMaterial, Vector2,
} from 'three';
import { smooth, span } from '../anim.js';

const material = (color, metalness = 0, roughness = 0.46) =>
    new MeshStandardMaterial({ color, metalness, roughness, side: DoubleSide });
const steel = material(0xb5bdc3, 0.83, 0.28);
const nickelled = material(0xcdd6df, 0.8, 0.21);
const grip = material(0x19191e);
const ivory = material(0xf4f3e9);
const ceramic = material(0xf6ebcd);
const dark = material(0x363b40, 0.35);
function turn(parent, finish, points, segments = 40) {
    const mesh = new Mesh(new LatheGeometry(points.map(([y, r]) => new Vector2(r, y)), segments), finish);
    parent.add(mesh);
    return mesh;
}
function ring(parent, finish, a, b, r, inside = 0) {
    return turn(parent, finish, [[a, inside], [a, r], [b, r], [b, inside], [a, inside]]);
}
function bit(parent, r) {
    const tip = new Group();
    parent.add(tip);
    const nose = Array.from({ length: 13 }, (_, i) => {
        const angle = i / 12 * Math.PI / 2;
        return [-r * Math.cos(angle), r * Math.sin(angle)];
    });
    turn(tip, nickelled, [...nose, [3.9, r + 0.66]]);
    // The ceramic rod slides inside the hollow end, not through solid metal.
    turn(tip, steel, [[3.9, r + 0.66], [11.8, 2.12], [14.8, 2.12], [15, 2.75],
        [50, 2.75], [50, 2.03], [17, 2.03], [17, 0]]);
    return tip;
}

export function goot(exchange = false) {
    const body = new Group();
    body.name = 'Goot TS1430';
    const fine = bit(body, 0.3);
    const standard = exchange ? bit(body, 0.5) : null;
    const shell = new Group();
    const nut = new Group();
    body.add(shell);
    shell.add(nut);
    turn(shell, steel, [[14, 2.35], [14, 3], [15, 3.4], [61, 3.4], [61, 4.4],
        [62, 4.4], [62, 3.09], [15, 3.09], [15, 2.35], [14, 2.35]]);
    ring(nut, steel, 59.6, 67, 5.45, 4.6);
    ring(nut, nickelled, 59.6, 60.7, 5.55, 3.6);
    const groove = new BoxGeometry(0.24, 5.56, 0.18);
    for (let i = 0; i < 40; i++) {
        const a = i * Math.PI / 20;
        const rib = new Mesh(groove, i === 0 ? dark : steel);
        rib.position.set(5.47 * Math.sin(a), 63.3, 5.47 * Math.cos(a));
        rib.rotation.y = a;
        nut.add(rib);
    }
    ring(body, ceramic, 18, 68, 1.86);
    ring(body, dark, 50, 65, 2.86, 1.92);
    ring(body, steel, 62.4, 69, 4.45, 3.1);
    for (let y = 63; y < 67; y += 0.8) ring(body, dark, y, y + 0.32, 4.54, 4.43);
    turn(body, grip, [[68, 0], [68, 10.5], [69, 11.75], [78, 12.25], [78, 0]]);
    ring(body, ivory, 78, 81.7, 12.4);
    turn(body, grip, [[81.7, 0], [81.7, 12.5], [84, 12.4], [93, 9.37], [99, 8.75],
        [108, 8.55], [122, 8.48], [123, 8.2], [123, 0]]);
    ring(body, ivory, 123, 179, 7.45);
    const window = new Mesh(new BoxGeometry(9.8, 5.8, 1.8), material(0x858a8b));
    window.position.set(0, 156, 7);
    body.add(window);
    ring(body, dark, 179, 206, 3.6);
    for (let y = 179; y < 205; y += 3.4) ring(body, grip, y, y + 2, 5.68 - (y - 179) * 0.04);
    ring(body, grip, 205, 300, 2.63);
    body.traverse(obj => { if (obj.isMesh) obj.castShadow = true; });
    return { body, standard, fine, nut, shell };
}

export function tipChange() {
    const { body, standard, fine, nut, shell } = goot(true);
    body.rotation.z = -Math.PI / 2;
    body.position.set(0, 13, 0);
    function pose(time) {
        body.visible = time != null;
        if (!body.visible) return;
        const move = (a, b) => smooth(span(time, a, b));
        const loose = move(1.1, 1.86) - move(5.15, 5.87);
        nut.rotation.y = -loose * Math.PI * 6;
        nut.position.y = -loose * 1.4;
        shell.position.y = -72 * (move(2.06, 2.6) - move(4.35, 4.95));
        shell.position.z = 36 * (move(2.62, 2.95) - move(4.04, 4.33));
        standard.position.y = -45 * move(3.04, 3.33);
        standard.position.z = -19 * move(3.33, 3.48);
        fine.position.z = 19 * (1 - move(3.5, 3.66));
        fine.position.y = -45 * (1 - move(3.67, 3.97));
    }
    return { body, pose, standard, fine };
}

// The same tool at the sponge, outside the board edge.
export function cleaner() {
    const { body } = goot();
    body.rotation.z = -0.87;
    const dirt = turn(body, material(0x34261b, 0.1, 0.8), [
        [-0.33, 0], [-0.22, 0.27], [0, 0.33], [0.62, 0.48], [1.1, 0.5],
    ], 18);
    const solder = turn(body, nickelled, [[-0.57, 0], [-0.5, 0.23], [-0.31, 0.31], [0, 0.28]]);
    const wire = new Group();
    ring(wire, steel, 0, 18, 0.4);
    wire.rotation.z = 1.16;
    const group = new Group();
    group.add(body, wire);
    const coat = turn(body, nickelled, [[-0.32, 0], [-0.25, 0.22], [0, 0.32], [1.7, 0.61]]);
    return { body: group, pose(step, u) {
        group.visible = !!step;
        if (!step) return;
        const wipe = step === 'wipe' ? smooth(span(u, 0.36, 0.47)) : 1;
        const lift = step === 'wipe' ? 1 - smooth(span(u, 0.12, 0.36)) + smooth(span(u, 0.47, 0.63)) : 1;
        body.position.set(77 + 3 * wipe, 10.8 + 4.1 * lift, -4 + 8 * wipe);
        dirt.visible = wipe < 0.8;
        solder.visible = wipe < 0.3;
        wire.visible = step === 'tin';
        const gap = 5 * (1 - smooth(span(u, 0.1, 0.37)) + smooth(span(u, 0.48, 0.74)));
        wire.position.set(79.84 - gap, 15.16 + gap * 0.44, 4);
        coat.visible = step === 'tin' && u > 0.38;
        coat.scale.y = smooth(span(u, 0.38, 0.52));
    } };
}
