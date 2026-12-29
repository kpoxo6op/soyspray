// Coordinates at the toe of the first lead, in mm. X follows the row, Y is
// height off the board and Z points outwards. The opposite row starts at pin 15.
import {
    BoxGeometry, CylinderGeometry, ExtrudeGeometry, Group, Matrix4, Mesh,
    MeshStandardMaterial, Shape, SphereGeometry, Vector3,
} from 'three';
import { mergeVertices } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import { fluxPen } from './flux-pen.js';
import { goot } from './goot.js';
import { smooth, span } from '../anim.js';

const pitch = 1.27;
const up = new Vector3(0, 1, 0);
const metal = (color, roughness = 0.34, metalness = 0.68) =>
    new MeshStandardMaterial({ color, roughness, metalness });
const pad = metal(0xb37b44);
const leg = metal(0xbac2cd);
const tin = metal(0xe3eef5, 0.24, 0.83);
const copper = metal(0xe38b49);
const flux = metal(0xffad1d, 0.2, 0.1);
flux.transparent = true;
flux.opacity = 0.57;
flux.depthWrite = false;

function add(parent, obj, x = 0, y = 0, z = 0) {
    parent.add(obj);
    obj.position.set(x, y, z);
    return obj;
}
function rod(parent, material, radius, endRadius, length, start = 0) {
    return add(parent, new Mesh(new CylinderGeometry(endRadius, radius, length, 32), material), 0, start + length / 2);
}
function oval(parent, material, x, y, z, w, h, d) {
    const obj = add(parent, new Mesh(new SphereGeometry(1, 32, 16), material), x, y, z);
    obj.scale.set(w, h, d);
    return obj;
}
function section(shape, width, bevel) {
    const geo = new ExtrudeGeometry(shape, {
        depth: width - 2 * bevel, bevelSize: bevel, bevelThickness: bevel, bevelSegments: 3,
    });
    geo.translate(0, 0, bevel - width / 2);
    geo.deleteAttribute('normal');
    geo.deleteAttribute('uv');
    const rounded = mergeVertices(geo);
    rounded.computeVertexNormals();
    return rounded.rotateY(-Math.PI / 2);
}

// Cross sections run from the package wall down to a flat foot on the pad.
// The solder curves down from the shoulder and feathers out on the land.
const foot = new Shape();
foot.moveTo(-1.55, 1.52);
foot.lineTo(-1.21, 1.52);
foot.bezierCurveTo(-0.88, 1.52, -1.06, 0.08, -0.62, 0.08);
foot.lineTo(-0.02, 0.08);
foot.lineTo(-0.02, 0.24);
foot.lineTo(-0.62, 0.24);
foot.bezierCurveTo(-0.87, 0.24, -0.66, 1.68, -1.21, 1.68);
foot.lineTo(-1.55, 1.68);
const leadGeometry = section(foot, 0.44, 0.02);
const landGeometry = new BoxGeometry(0.71, 0.06, 2.48);
const meniscus = new Shape();
meniscus.moveTo(-0.78, 0.09);
meniscus.lineTo(-0.78, 0.54);
meniscus.bezierCurveTo(-0.63, 0.12, -0.1, 0.46, 0.15, 0.22);
meniscus.quadraticCurveTo(0.31, 0.1, 0.68, 0.09);
const jointGeometry = section(meniscus, 0.60, 0.045);

function row(chip, side, pads) {
    const frame = add(chip, new Group(), -side * 5.1, side * 8.25);
    frame.setRotationFromMatrix(new Matrix4().makeBasis(
        new Vector3(0, -side, 0), new Vector3(0, 0, 1), new Vector3(-side, 0, 0),
    ));
    // Cover the low-resolution photographic pads under the macro geometry.
    const mask = add(pads, new Mesh(new BoxGeometry(18.05, 0.012, 3.05), metal(0x191b1e, 0.65, 0)),
        -side * 5.09, -0.005, -0.004);
    mask.quaternion.copy(frame.quaternion);
    const joints = [];
    for (let i = 0; i < 14; i++) {
        add(frame, new Mesh(leadGeometry, leg), i * pitch);
        // Lands stay on the PCB when the chip is lowered.
        const land = add(pads, new Mesh(landGeometry, pad), -side * 5.04, side * (8.25 - i * pitch));
        land.quaternion.copy(frame.quaternion);
        joints.push(add(frame, new Mesh(jointGeometry, tin), i * pitch));
    }
    return { frame, joints };
}

function braid(parent) {
    const strip = add(parent, new Group());
    add(strip, new Mesh(new BoxGeometry(1.5, 0.09, 5), copper), 0, 0, 2.5);
    // Copper strands with a silver patch at the wetted end.
    const weave = new Shape();
    weave.moveTo(-0.75, 0);
    weave.lineTo(0, 0.29);
    weave.lineTo(0.75, 0);
    weave.lineTo(0.75, 0.1);
    weave.lineTo(0, 0.39);
    weave.lineTo(-0.75, 0.1);
    const strand = new ExtrudeGeometry(weave, { depth: 0.018, bevelEnabled: false });
    const ridges = metal(0xffb875);
    for (let i = 0; i < 24; i++)
        add(strip, new Mesh(strand, ridges), 0, 0.063, i * 0.2).rotation.x = Math.PI / 2;
    const absorbed = add(strip, new Mesh(new BoxGeometry(1.43, 0.03, 1), tin), 0, 0.07, 0.51);
    return { strip, absorbed };
}

export function controllerTools(chip, pads) {
    const left = row(chip, 1, pads);
    const right = row(chip, -1, pads);
    const tools = add(left.frame, new Group());
    const iron = add(tools, goot().body);
    iron.quaternion.setFromUnitVectors(up, new Vector3(0.84, 1, 0.52).normalize());
    const load = oval(iron, tin, 0, -0.18, 0, 0.29, 0.19, 0.29);
    const tweezers = add(chip, new Group());
    const black = metal(0x24272b, 0.7, 0.1);
    for (const side of [-1, 1]) {
        const jaw = add(tweezers, new Group(), 0, side * 9.27, 1.8);
        jaw.rotation.x = Math.PI / 2;
        rod(jaw, black, 0.21, 0.58, 7);
        rod(jaw, black, 0.58, 1.1, 24, 7);
    }
    const wire = add(tools, new Group());
    wire.quaternion.setFromUnitVectors(up, new Vector3(-1, 0.56, 0.25).normalize());
    rod(wire, leg, 0.13, 0.4, 0.42);
    rod(wire, leg, 0.4, 0.4, 6, 0.42);
    const pen = add(tools, fluxPen());
    pen.quaternion.setFromUnitVectors(up, new Vector3(0.18, 1, 0.025).normalize());
    const film = oval(tools, flux, 0, 0.13, 0.18, 1, 0.115, 0.54);
    const drop = oval(tools, tin, pitch, 0.36, 0.1, 0.41, 0.36, 0.4);
    const bridge = oval(tools, tin, pitch * 1.5, 0.28, 0.04, 1.02, 0.26, 0.39);
    const { strip, absorbed } = braid(tools);

    return function show(step, u) {
        const progress = (a, b) => smooth(span(u, a, b));
        pads.visible = chip.visible;
        tweezers.visible = step === 'align' || step === 'tack' || step === 'hold';
        tools.visible = !!step;
        load.visible = false;
        if (!step) {
            if (chip.visible) {
                for (const joint of [...left.joints, ...right.joints]) {
                    joint.visible = true;
                    joint.scale.setScalar(1);
                    joint.position.y = joint.position.z = 0;
                }
            }
            return;
        }
        const frame = step === 'opposite' ? right.frame : left.frame;
        if (tools.parent !== frame) frame.add(tools);
        for (const obj of tools.children) obj.visible = false;
        // A 0.30 mm round nose sits on the pad (0.06). The lead edge is
        // 0.10 below its centre. Tangency leaves the metal outside the foot.
        const tip = (x, lift = 0, z = Math.sqrt(0.3 ** 2 - 0.1 ** 2)) => {
            iron.visible = true;
            iron.position.set(x + 0.12 + lift, 0.36 + lift, z + lift * 0.52);
        };
        const wet = (x, half) => {
            film.visible = true;
            film.position.x = x;
            film.scale.x = Math.max(0.01, half);
            film.scale.y = step === 'flux' ? 0.115 : 0.05;
        };
        const feed = (x, gap) => {
            wire.visible = true;
            wire.position.set(x - 0.23 - gap, 0.305 + gap * 0.56, 0.124 + gap * 0.25);
        };
        let first = 1, opposite = 1, second = 0, third = 0;
        let swept = 0;
        switch (step) {
            case 'align':
            case 'hold':
            case 'aim':
            case 'flux':
            case 'tack':
                first = opposite = 0;
                if (step === 'aim') {
                    pen.visible = true;
                    pen.position.set(-0.4, 3.15 + 8 * (1 - progress(0.12, 0.8)), 0.26);
                } else if (step === 'flux') {
                    const x = -0.4 + progress(0.2, 0.7) * 4.9;
                    const lift = 3 * (1 - progress(0.04, 0.2) + progress(0.7, 0.9));
                    pen.visible = true;
                    pen.position.set(x, 0.09 + lift, 0.18);
                    wet((x - 0.4) / 2, (x + 0.4) / 2);
                } else if (step === 'tack') {
                    wet(1.6, 2.1);
                    tip(0, 4 * (1 - progress(0.12, 0.35) + progress(0.61, 0.8)));
                    first = progress(0.4, 0.59);
                }
                break;
            case 'opposite':
                opposite = progress(0.47, 0.62);
                wet(0, 0.65);
                tip(0, 6 * (1 - progress(0.18, 0.4) + progress(0.65, 0.87)));
                break;
            case 'contact':
                wet(1.6, 2.1);
                tip(pitch, 3 * (1 - progress(0.21, 0.57)));
                break;
            case 'feed':
                wet(1.6, 2.1);
                tip(pitch);
                feed(pitch, 4 * (1 - progress(0.12, 0.45) + progress(0.6, 0.79)));
                second = progress(0.46, 0.7);
                break;
            case 'lift':
                second = 1;
                tip(pitch, 3 * progress(0.08, 0.32));
                break;
            case 'pace': {
                // A complete example at normal speed. The pauses on either
                // side are for reading, with the tool clear of the work.
                const t = u * 9;
                const motion = (a, b) => smooth(span(t, a, b));
                wet(1.6, 2.1);
                tip(pitch, 4 * (1 - motion(3, 3.5) + motion(5.1, 5.5)));
                feed(pitch, 4 * (1 - motion(3.9, 4.2) + motion(4.45, 4.75)));
                second = motion(4.22, 4.72);
                break;
            }
            case 'bead':
                drop.visible = true;
                break;
            case 'repair':
                second = progress(0.48, 0.68);
                drop.visible = second < 1;
                drop.scale.set(0.41, 0.36, 0.4).multiplyScalar(1 - second);
                wet(pitch, 0.67);
                tip(pitch, 3 * (1 - progress(0.16, 0.41) + progress(0.69, 0.89)), 0.78 * (1 - second) + Math.sqrt(0.08) * second);
                break;
            case 'sweep': {
                const x = pitch * (2 + 3 * progress(0.24, 0.73));
                wet(4 * pitch, 3.1);
                tip(x, 4 * (1 - progress(0.04, 0.21) + progress(0.74, 0.93)));
                second = 1;
                swept = 1.5 + progress(0.22, 0.29) * (x / pitch - 1);
                break;
            }
            case 'bridge':
            case 'wick': {
                const wicking = step === 'wick';
                const uptake = wicking ? progress(0.44, 0.64) : 0;
                swept = 5.5;
                second = third = 1;
                bridge.visible = uptake < 1;
                bridge.scale.set(1.02, 0.26, 0.39).multiplyScalar(1 - uptake);
                if (wicking) {
                    wet(1.5 * pitch, 1.25);
                    const lift = 3 * progress(0.67, 0.88);
                    strip.visible = true;
                    strip.position.set(pitch * 1.5, 0.59 - uptake * 0.19 + lift + 3 * (1 - progress(0, 0.24)), -0.37);
                    absorbed.visible = uptake > 0;
                    absorbed.scale.x = uptake;
                    iron.visible = true;
                    iron.position.set(pitch * 1.5, strip.position.y + 0.38 + 3 * (1 - progress(0.24, 0.43)), 0.06);
                }
                break;
            }
        }
        if (step === 'tack' || step === 'opposite' || step === 'sweep') {
            const amount = step === 'sweep' ? 1 - progress(0.2, 0.79) * 0.7 :
                1 - (step === 'tack' ? first : opposite);
            load.visible = amount > 0;
            load.scale.set(0.29, 0.16, 0.29).multiplyScalar(amount);
        }
        if (step === 'bead') drop.scale.set(0.41, 0.36, 0.4);
        const fill = (joint, amount) => {
            joint.visible = amount > 0;
            joint.scale.set(0.6 + 0.4 * amount, amount, amount);
            joint.position.z = 0.06 * (1 - amount);
            joint.position.y = 0.06 * (1 - amount);
        };
        const done = step === 'inspect';
        left.joints.forEach((joint, i) => fill(joint, done ? 1 : i === 0 ? first : i === 1 ? second :
            Math.max(i === 2 ? third : 0, smooth(swept - i + 0.5))));
        right.joints.forEach((joint, i) => fill(joint, done ? 1 : i === 0 ? opposite : 0));
    };
}
