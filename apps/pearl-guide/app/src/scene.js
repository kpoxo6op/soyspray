// Builds the cast from the loaded models and the props drawn in code, and the small context the story poses it
// through (S.a, S.node).

import { Box3, DoubleSide, Mesh, MeshStandardMaterial, Object3D } from 'three';
import { STLLoader } from 'three/examples/jsm/loaders/STLLoader.js';
import gauge from '../files/bench_gauge.stl';
import hatch from '../files/bench_hatch.stl';
import { Cast } from './cast.js';
import * as P from './props.js';
import { workshop, meterLead } from './workshop.js';
import shell from '../files/mock_open_shell.stl';
import bridge from '../files/mock_bridge.stl';
import floor from '../files/mock_floor.stl';
import dummy from '../files/mock_board_dummy_print_twice.stl';
import cell from '../files/mock_cell_dummy.stl';
const MM = 0.001;

export function buildScene(stage, assets) {
    const cast = new Cast(stage.scene);
    const bench = (name) => {
        const o = assets.bench.getObjectByName(name);
        if (!o) throw new Error(`bench.glb has no ${name}`);
        return o;
    };
    const prints = (name) => assets.prints.getObjectByName(name);

    // the robot, with the parts the opening chapter moves
    const orb = assets.pearl.getObjectByName('balloon').clone(true);
    cast.add('pearl', assets.pearl.getObjectByName('pearl'));
    cast.part('hatch', 'pearl', 'pod_hatch');
    cast.part('coins', 'pearl', 'pod_coins');
    cast.part('propL', 'pearl', 'pod_prop_L_hub');
    cast.part('propR', 'pearl', 'pod_prop_R_hub');
    cast.part('propT', 'pearl', 'pod_prop_T_hub');
    cast.add('orb', orb);
    // what sits inside the shell: drawn only while the hatch is open
    const INSIDE = [
        'pod_xiao',
        'pod_antenna',
        'pod_drv_L',
        'pod_drv_R',
        'pod_sensor',
        'pod_battery',
        'pod_socket_lead',
        'pod_wires_power',
        'pod_wires_signal',
        'pod_wires_sensor',
    ];
    for (const n of INSIDE) cast.part(n, 'pearl');
    // Pearl floats with no bench under it, so it never needs the shadow map: it only casts onto the bench (the orb)
    for (const n of ['pearl', 'orb']) cast.get(n).obj.traverse((o) => o.isMesh && (o.receiveShadow = false));
    cast.wrap('mat', stage.benchMat, { own: false, shown: true });

    // tools and loose parts from the Blender bench
    for (const n of ['helium_tank', 'balloon_flat', 'battery']) {
        cast.add(n, bench(n));
    }
    workshop(cast);
    const twins = (src, names) => names.forEach((n) => cast.add(n, bench(src).clone(true)));
    twins('coin_2', ['coin1', 'coin2', 'coin3', 'coin4', 'coin5', 'coin6']);
    for (const n of ['coin1', 'coin2', 'coin3', 'coin4', 'coin5', 'coin6']) {
        cast.get(n).obj.traverse((o) => {
            if (o.isMesh) o.scale.set(26.5 / 20.5, 1, 26.5 / 20.5);
        });
    }
    twins('coin_10c', ['coin7', 'coin8']);
    twins('motor', ['motor1', 'motor2', 'motor_rig', 'spare']);

    twins('socket_lead', ['lead1', 'lead2', 'lead3']);
    twins('driver', ['driver1', 'driver2', 'driver3']);

    // printed parts, in print orientation

    const printNames = ['print_shell', 'print_hatch', 'print_duct', 'print_tail', 'print_collar'];
    const ductTwin = prints('print_duct').clone(true);
    const testDuct = prints('print_duct').clone(true);

    const fromPlate = (bytes) => {
        const geometry = new STLLoader().parse(bytes.buffer);
        geometry.scale(MM, MM, MM).rotateX(-Math.PI / 2);
        return new Mesh(geometry, new MeshStandardMaterial({ color: 0xf5f2e9, roughness: 0.7, side: DoubleSide }));
    };
    for (const n of printNames) cast.add(n, n === 'print_hatch' ? fromPlate(hatch) : prints(n));
    cast.add('gauge', fromPlate(gauge));
    cast.add('feed', P.solderWire());
    cast.add('print_duct2', ductTwin);
    cast.add('test_duct', testDuct);
    for (const [name, bytes] of Object.entries({ shell, bridge, floor, dummy, dummy2: dummy, cell })) {
        const part = fromPlate(bytes);
        if (name.startsWith('dummy')) part.material.color.setHex(0x23bda7);
        if (name === 'cell') part.material.color.setHex(0xeaa14d);
        cast.add(name, part);
    }

    // props drawn in code
    cast.add('scale', P.pocketScale());
    cast.add('cup', P.paperCup());
    cast.add('jointP', P.joint('good', 0.85));
    cast.add('wireP', P.wire('red', 30, 2));
    cast.add('blank', P.wire('red', 30, 0));
    cast.add('jacket', P.wire('red', 2, 0));
    cast.add('offwire', P.wire('red', 10, 0));
    for (let i = 0; i < 8; i++) {
        cast.add('path' + i, P.thread(0.49));
        cast.get('path' + i).mats.forEach((m) => m.color.setHex([0xf7ae52, 0x45e5ce, 0xeaf6fd, 0x77afff][i % 4]));
    }
    cast.add('thread', P.thread());
    cast.add('dim', P.dimension(0.56));
    cast.add('swRed', P.wire('red', 30, 3));
    cast.add('swBlack', P.wire('black', 30, 3));
    cast.add('resA', P.resistor());
    cast.add('resB', P.resistor());
    cast.add('probeR', P.probe('red'));
    cast.add('probeB', P.probe('black'));
    for (const [n, c] of [
        ['cordR', 0xc3261f],
        ['cordB', 0x18191b],
    ]) {
        cast.add(n, meterLead(c, n === 'cordR' ? 1 : -1));
        cast.get(n).mats.forEach((m) => m.color.setHex(c));
    }

    // label anchors: an empty at the top centre of each actor's rest shape, made on first use
    const anchors = new Map();
    const box = new Box3();
    const S = {
        t: 0,
        cast,
        a: (n) => cast.get(n),
        reset() {
            cast.reset();
        },
        commit() {
            cast.commit();
        },
        internals(on) {
            for (const n of INSIDE) cast.get(n).obj.visible = on;
        },
        node(name, nodeName = null, offset = null) {
            const actor = cast.get(name);
            if (nodeName) {
                const o = actor.obj.getObjectByName(nodeName.replace(/\s/g, '_')); // GLTFLoader's sanitised node names
                if (!o) throw new Error(`${name} has no ${nodeName}`);
                return o;
            }
            const key = `${name}|${offset ? offset.join(',') : ''}`;
            let a = anchors.get(key);
            if (!a) {
                a = new Object3D();
                if (offset) a.position.fromArray(offset);
                else {
                    const o = actor.obj;
                    const saved = [o.position.clone(), o.quaternion.clone(), o.scale.clone()];
                    o.position.set(0, 0, 0);
                    o.quaternion.identity();
                    o.scale.set(1, 1, 1);
                    o.updateMatrixWorld(true);
                    box.setFromObject(o, true);
                    a.position.set((box.min.x + box.max.x) / 2, box.max.y, (box.min.z + box.max.z) / 2);
                    [o.position, o.quaternion, o.scale].forEach((v, i) => v.copy(saved[i]));
                }
                actor.obj.add(a);
                anchors.set(key, a);
            }
            return a;
        },
    };
    return S;
}
