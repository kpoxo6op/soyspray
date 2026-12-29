// Shots in the original Explain player. Dimensions and camera marks below are in millimetres.
import { Vector3 } from 'three';
import { smooth, span } from '../anim.js';
import layout from './post-layout.json' with { type: 'json' };
import { lightPost, resistorCutZ, seamPoint } from './crossing.js';

const mm = (a) => a.map((n) => n / 1000);
const camera = (target, offset, fov = 32) => ({
    t: mm(target),
    p: mm(target.map((v, i) => v + offset[i] * 1.32)),
    fov,
});
const hero = camera([0, 23, 0], [103, 86, 134]);
const bench = camera([0, 30, -17], [94, 181, 216], 42);
const post = camera([-13, 48, 0], [13, 11, 102]);
const res = camera([0, 38, 2], [15, 6, 45]);
const rear = camera([0, 38, -1], [-13, 7, -46]);
const leds = camera([-20, 52, 4], [4, 4, 75]);
const chip = camera([0, 9, 21], [3, 40, 24]);
const usb = camera([43.6, 9, -46.5], [9, 20, -22]);
const caps = camera([44, 11, 45], [8, 27, 17]);
const powerSwitch = camera([-38, 10, 47], [8, 26, 18]);
const pos = (a) => new Vector3(...mm(a));
function label(id, text, point, side = 'r') {
    return { id, text, at: pos(point), side, strong: true };
}
const workLabel = (id, text, x, y, z = 2, side = 'r') => label(id, text, [x, y + 13, z], side);
// Sample at a readable LCD cadence. Beat time makes each reading reproducible
// when scrubbing or replaying the measurements.
const readings200 = ['198', '199', '198', '197', '198', '199', '200', '199'];
const readings10k = ['9.96', '9.97', '9.98', '9.97', '9.96', '9.97'];
const fraction = (u, a = 0.14, b = 0.69) => smooth(span(u, a, b));
function seat(post, count, install, u, complete) {
    post.parts.forEach((p, i) => {
        p.visible = i < count;
        p.position.z = i === install ? (1 - fraction(u)) * 14 : 0;
        post.tails[i].visible = i >= complete;
        post.joints[i].forEach((j) => {
            j.visible = i < complete;
            j.scale.setScalar(1);
        });
    });
}
function park(S) {
    S.iron(mm([28, 21, 8]), 0, -0.095, 1, false);
}
function probePair(S, a, b, u, yaw = 0.45, tilt = 0.65) {
    const lift = (1 - fraction(u)) * 7;
    for (const [i, key] of ['probeR', 'probeB'].entries()) {
        const p = i ? b : a;
        S.a(key)
            .show()
            .at(...mm([p[0], p[1] + lift, p[2]]))
            .turn(i ? yaw : -yaw, 0, i ? -tilt : tilt);
    }
}
function solder(S, a, u) {
    const approach = 1 - fraction(u, 0.05, 0.24) + fraction(u, 0.64, 0.82);
    const feed = 1 - fraction(u, 0.26, 0.4) + fraction(u, 0.52, 0.66);
    S.iron(
        mm([a[0] + approach * 13 + 0.35, a[1] + approach * 7 + 0.15, a[2] + approach * 8]),
        -0.4,
        0.35,
    );
    S.tip({ tin: 1, heat: 0.3 });
    S.screen('330');
    S.a('solder')
        .show()
        .at(...mm([a[0] - feed * 11 - 0.38, a[1] + feed * 4 + 0.1, a[2]]))
        .turn(Math.PI, 0, 0.25);
}
function pose(S, u, k, shot) {
    const C = S.crossing;
    C.root.visible = true;
    C.loose.visible = false;
    C.cutters.visible = false;
    const { mode = 'post', n = 0, drop = -1, done = n, extra = 0, insert = -1 } = shot;
    const assembled = mode === 'road',
        wide = mode === 'bench',
        front = mode === 'post';
    C.batch.visible = mode === 'batch';
    if (C.batch.visible) {
        C.batchBoards.forEach((board, i) => {
            const count = i < shot.finished ? 7 : 0;
            seat(board, count, -1, 1, count);
            lightPost(board, 0, 0, false);
        });
    }
    C.exchange.pose(shot.change == null ? null : shot.change + u);
    C.clean.pose(shot.clean, u);
    C.marker.pose(mode === 'marker' ? u : null);
    C.support.visible = !!shot.holder || mode === 'clean';
    C.base.visible = assembled;
    C.work.g.visible = front || wide;
    C.holder.visible = wide;
    C.capHolder.visible = !!shot.capClamp;
    C.roadHolders[0].visible = shot.seam === 1;
    C.roadHolders[1].visible = shot.seam === -1;
    C.stand.visible = wide;
    C.base.rotation.z = shot.reverse ? Math.PI : (shot.seam || 0) * Math.PI / 5;
    C.base.position.y = shot.holder ? 63 : shot.seam ? 60 : shot.raised ? 63 : shot.reverse ? 8 : 7;
    C.work.g.position.set(0, 13, 0);
    C.flatHolder.visible = shot.flat === 1;
    C.faceHolder.visible = shot.flat === -1;
    C.work.g.rotation.set((shot.flat || 0) * Math.PI / 2, 0, 0);
    if (shot.flat) C.work.g.position.set(0, 36, -25 * shot.flat);
    C.work.g.visible = (front && !shot.meter) || wide;
    seat(C.work, n, drop, u, done);
    if (shot.upperSoldered) C.work.joints[shot.part || 0][0].visible = true;
    lightPost(C.work, 0, 0, false);
    C.extras.forEach((p, i) => {
        p.visible = i < extra;
        const raised = i === insert ? 1 - fraction(u) : 0;
        p.position.z = 0.76 + raised * 11;
        if (i === 0) p.position.x = 0.15 + 14 * raised;
    });
    C.showU1(shot.u1, u);
    C.cable.visible = !!shot.on;
    C.cable.position.y = 50.4 + (shot.connect ? 13 * (1 - fraction(u, 0.12, 0.49)) : 0);
    const running = !!shot.on && (!shot.connect || u > 0.62);
    C.extras[2].userData.slider.position.x = running ? 1.6 : -1.6;
    C.posts.forEach((p, i) => {
        const mounted = shot.poles ?? 0;
        p.g.visible = i < mounted;
        p.seams.forEach((seam, j) => {
            seam.visible = !shot.mount && (!shot.tack || (j === 0 && u > 0.38));
            seam.scale.setScalar(shot.tack ? Math.max(0.01, fraction(u, 0.38, 0.6)) : 1);
        });
        const joining = shot.mount && i < mounted;
        const lower = joining ? fraction(u, 0.04 + i * 0.13, 0.35 + i * 0.14) : 1;
        p.g.position.z = -4.8 + (1 - lower) * 28;
        seat(p, 7, -1, 1, 7);
        lightPost(p, k, i, running);
    });
    if (wide) {
        park(S);
        S.a('solder_tube').show().at(-0.079, 0.005, -0.034);
        S.a('cutters').show().at(-0.083, 0.006, 0.046).turn(-0.35);
    }
    C.meter.g.visible = !!shot.meter;
    const inset = C.meter.inset;
    inset.visible = !!shot.common || shot.meter === 'tips';
    if (inset.visible) {
        const onPost = !!shot.common;
        inset.position.set(...(onPost ? [-12.7, 38, -24] : [0, 21, 27]));
        inset.rotation.x = onPost ? -Math.PI / 2 : -0.95;
        inset.scale.setScalar(onPost ? 0.25 : 0.40);
    }
    C.loose10k.visible = false;
    if (shot.meter) {
        const m = shot.meter;
        const contact = fraction(u, 0.18, 0.46);
        const sample = m === '10k' || m === '10k-read' ? C.loose10k : C.loose;
        const measuring = ['200', '200-read', '10k', '10k-read'].includes(m);
        const held = m.endsWith('-read') ? 1 : contact;
        const powered = !['overview','black', 'red'].includes(m) && (m !== 'power' || u >= 0.44);
        let value = powered ? '-AI-' : '', unit = '';
        if (measuring) {
            sample.visible = true;
            sample.position.set(0, 3.06, 37);
            // The points meet bare metal on opposite sides of the striped body.
            probePair(S, [-11, 3.27, 37], [11, 3.27, 37], held, -0.85, 0.98);
            if (held === 1) {
                const readings = sample === C.loose ? readings200 : readings10k;
                value = readings[Math.floor(k * 1.5) % readings.length];
                unit = sample === C.loose ? 'Ω' : 'kΩ';
            }
        }
        if (m === 'tips') {
            const gap = (1 - contact) * 9 + fraction(u, 0.73, 0.86) * 9;
            probePair(S, [-gap, 15, 38], [gap, 15, 38], 1, -0.85, 1.05);
            if (gap === 0) { value = '0.0'; unit = 'Ω'; }
        }
        C.meter.set({
            blackLift: m === 'overview' ? 25 : m === 'black' ? 25 * (1 - contact) : 0,
            redLift: m === 'overview' || m === 'black' ? 35 : m === 'red' ? 25 * (1 - contact) : 0,
            power: m === 'power' && u > 0.18 && u < 0.5, value, unit,
        });
    }
    const part = shot.part || 0;
    const ends = C.work.tails[part];
    for (const tail of ends.children) {
        tail.visible = true;
        tail.rotation.y = 0;
        tail.position.z = resistorCutZ;
    }

    if (shot.trimReady) ends.visible = true;
    if (shot.trimPin !== undefined) {
        const pin = shot.trimPin, jaw = C.cutters, joint = C.work.joints[part][pin].position;
        const enter = fraction(u, 0.1, 0.35), squeeze = fraction(u, 0.40, 0.54);
        const leave = fraction(u, 0.6, 0.82);
        // Closed edges meet 6 mm ahead of the hinge. Their flat face looks towards the board.
        jaw.rotation.set(0, Math.PI, Math.PI / 2);
        jaw.position.set(joint.x + 6 + 18 * (1 - enter + leave), joint.y + 13, resistorCutZ);
        if (shot.flat) {
            jaw.position.set(jaw.position.x, 36 - jaw.position.z, jaw.position.y - 38);
            jaw.rotateOnWorldAxis(new Vector3(1, 0, 0), Math.PI / 2);
        }
        jaw.visible = u < 0.82;
        jaw.children.forEach((arm, i) => { arm.rotation.z = (i ? 1 : -1) * 0.30 * (1 - squeeze + leave); });
        ends.visible = true;
        ends.children.forEach((tail, i) => {
            tail.visible = i > pin || (i === pin && u < 0.75);
            if (i === pin) {
                const lift = fraction(u, 0.54, 0.75);
                tail.position.z -= 10 * lift;
                tail.rotation.y = 0.32 * lift;
            }
        });
    }
    if (shot.common) {
        // Touch the exposed edge of each square land, outside the drilled hole.
        const points = layout.pads.slice(0, 3).map(([[x, y]]) => [x - 0.65, y + 13, 0.78]);
        const [r, y, g] = points;
        const second = shot.common === 'yg';
        const move = fraction(u, 0.18, 0.55);
        const touching = move === 1 || (second && move === 0);
        C.meter.set({ value: touching ? '0.0' : '-AI-', unit: touching ? 'Ω' : '' });
        const black = second ? [r[0] + (g[0]-r[0])*move, r[1] + (g[1]-r[1])*move, r[2] + Math.sin(Math.PI*move)*8] : r;
        for (const [key, point, direction] of [['probeR', y, -1], ['probeB', black, 1]]) {
            const lift = second ? 0 : (1-move)*9;
            const probe = S.a(key).show().at(...mm([point[0], 36 + point[2] + lift, 38 - point[1]]))
                .turn(0, 0.8, direction * 1.32);
            probe.obj.rotateOnWorldAxis(new Vector3(1, 0, 0), -Math.PI / 2);
        }
    }
    if (shot.joint) {
        const [part, pin] = shot.joint,
            j = C.work.joints[part][pin];
        const point = [j.position.x, 36.85, j.position.y - 25];
        solder(S, point, u);
        j.visible = u > 0.37;
        j.scale.setScalar(Math.max(0.001, fraction(u, 0.37, 0.53)));
    }
    if (shot.tip) {
        park(S);
        S.screen('330');
        S.tip({ tin: 1, heat: 0.2 });
    }
    if (shot.baseJoint) solder(S, shot.seam ? seamPoint(shot.baseJoint, shot.seam) : shot.baseJoint, u);
    if (shot.test) probePair(S, ...shot.test, u);
}
function beat(text, cam, shot, labels = [], options = {}) {
    return {
        text,
        cam,
        d: Math.max(7, Math.ceil(text.length / 14 + 1)),
        move: 0.8,
        pose: (S, u, k) => pose(S, u, k, shot),
        labels: () => labels,
        ...options,
    };
}
// Rear-view marks are authored in metres on the upright board. Lay the board
// over the bench with its copper side up, carrying the camera and labels with it.
function flatBeat(text, cam, shot, labels, options = {}) {
    const side = shot.faceUp ? -1 : 1;
    const flat = ([x, y, z]) => [x, 0.036 - side * z, side * (y - 0.038)];
    const view = (c) => ({ ...c, p: flat(c.p), t: flat(c.t) });
    const marks = options.labels || (() => labels);
    return beat(text, view(cam), { ...shot, flat: side }, [], {
        ...options,
        ...(options.cam2 && { cam2: view(options.cam2) }),
        labels: (S, u) => marks(S, u).map((l) => ({ ...l, at: new Vector3(...flat(l.at.toArray())) })),
    });
}
function chapter(id, title, goal, work, beats) {
    beats[beats.length - 1].check = true;
    return { id, title, goal, work, bench: true, beats };
}
const road = (extra, props = {}) => ({ mode: 'road', extra, ...props });
const ready = road(5, { poles: 4, on: true });
export const preparation = chapter('bench', 'Твой перекрёсток', 'Закрепи первую из четырёх стоек. Остальные пока отложи.', '5 мин', [
    beat('Собери первую стойку целиком, затем вторую, третью и четвёртую. В основание вставишь все четыре позже.', hero, ready, [], {
        d: 9,
        cam2: camera([0, 23, 0], [71, 76, 141]),
    }),
    beat(
        'Поставь держатель Jaycar за синим ковриком, а паяльник на металлическую подставку справа. Кабель USB отложи.',
        bench,
        { mode: 'bench' },
        [label('stand', 'Подставка', [112, 12, 8]), label('holder', 'Четыре зажима', [0, 7, -63], 'l')],
    ),
    beat(
        'Открой окно, убери еду и надень защитные очки. Слегка смочи и отожми губку в основании держателя.',
        bench,
        { mode: 'bench' },
        [label('sponge', 'Влажная губка', [0, 9, -49])],
    ),
    flatBeat(
        'Закрепи холодную плату горизонтально над ковриком, надписями вверх. Держи за края, оставь отверстия открытыми.',
        post,
        { faceUp: true },
        [workLabel('grip', 'Свободный край', -34, 38, -1, 'l')], { d: 9 },
    ),
]);
const meterFace = camera([0,24,-60],[0,163,49],36);
const sockets = camera([0,33,-14],[3,100,53],34);
const padCamera = camera([-21.1,54.8,1],[0,1,61],31);
const resistorView = camera([0,4,37],[0,53,45],31);
const displayView = camera([0,31,-84],[0,79,28],31);
export const firstJoint = chapter('first', 'Первый шов', 'Впаяй R1 и R2 в одну стойку.', '10 мин', [
    beat('Положи ANENG M126 экраном вверх. Оставь USB платы отключённым. На каждом проводе есть штекер и острый щуп.',
        meterFace, { meter: 'overview' }, [], { d: 11, move: 0 }),
    beat('Возьми чёрный провод за штекер. Вставь его до упора в левое гнездо с надписью COM.',
        sockets, { meter: 'black' }, [label('com', 'Чёрный → COM', [-13, 30, -12], 'l')], { d: 9 }),
    beat('Вставь красный штекер в правое гнездо INPUT. Для обеих проверок провода остаются в этих гнёздах.',
        sockets, { meter: 'red' }, [label('input', 'Красный → INPUT', [13, 30, -12])], { d: 9 }),
    beat('Удерживай среднюю кнопку SEL до включения. Без контакта в центре экрана видно -AI-, а слева вверху мелко AUTO.',
        meterFace, { meter: 'power' }, [label('sel', 'Удерживай SEL', [0, 30, -43])], { d: 10 }),
    beat('Сведи металлические острия. Прибор пищит, на экране около нуля Ом. Разведи щупы, и писк прекратится.',
        camera([0, 15, 38], [0, 81, 55], 30), { meter: 'tips' }, [],
        { d: 11, labels: (_S,u) => u >= 0.46 && u <= 0.73 ? [label('beep','Слышен писк',[0,15,38])] : [] }),
    beat('Если звука нет, разведи щупы. Проверь штекеры и надпись -AI-. К проверке платы переходи, когда острия дают писк.',
        meterFace, { meter: 'ready' }, [], { d: 10 }),
    flatBeat('Закрепи пустую стойку надписями вверх. Слева три пары отверстий. Найди квадратные площадки возле букв R, Y и G.',
        camera([-20, 52, 0], [0, 2, 65], 33), { faceUp: true }, [],
        { d: 11, cam2: camera([-24.5, 52, 0], [0, 2, 46], 32) }),
    flatBeat('Чёрным щупом коснись металла квадрата R сверху. Красным коснись квадрата Y посередине. Держи оба до писка.',
        padCamera, { faceUp: true, common: 'ry' }, [],
        { d: 12, labels: (_S,u) => [workLabel('r','R · чёрный',-27.87,45.875,0.8,'l'), workLabel('y',u < 0.57 ? 'Y · красный' : 'Y · писк',-27.97,38.713,0.8)] }),
    flatBeat('Оставь красный на Y. Перенеси чёрный с R на нижний квадрат G. Второй писк подтверждает общую дорожку трёх огней.',
        padCamera, { faceUp: true, common: 'yg' }, [],
        { d: 12, labels: (_S,u) => [workLabel('y','Y · держи',-27.97,38.713,0.8), workLabel('g',u < 0.57 ? 'G · чёрный' : 'G · писк',-27.94,31.724,0.8,'l')] }),
    flatBeat('Если писка нет, снова сведи острия. Если они пищат, повтори на чистом металле квадратов. До проверки отложи пайку.',
        camera([-24.5,52,0],[0,2,46],32), { faceUp: true }, [], { d: 11 }),
    beat('Положи свободный резистор на коврик. Красным щупом коснись голой ножки слева, чёрным другой ножки справа.',
        resistorView, { meter: '200' }, [], { d: 11, move: 0 }),
    beat('Держи щупы на ножках. Например, 198, 199, 197 Ω и на миг 200 Ω. Это около 200 Ом. Отложи резистор для R1.',
        displayView, { meter: '200-read' }, [], { d: 11 }),
    beat('Возьми следующий резистор и повтори замер. На каждую металлическую ножку приходится одно остриё.',
        resistorView, { meter: '10k' }, [], { d: 9 }),
    beat('Смотри на знак kΩ. Например, 9,96 и 9,98 кОм близки к 10 кОм. Это R2. Собери по четыре резистора каждого номинала.',
        displayView, { meter: '10k-read' }, [], { d: 12 }),
    beat(
        'Проверь подставку на холодном паяльнике. Включи CXG на 330 °C. Нанеси на чистое жало тонкий слой припоя.',
        bench,
        { mode: 'bench', tip: true },
        [label('iron', 'CXG · 330 °C', [88, 15, 8])],
    ),
    flatBeat(
        'Вставь 200 Ом в R1 со стороны надписей. Оба вывода пройдут насквозь. При других номиналах остановись до пайки.',
        res,
        { faceUp: true, n: 1, drop: 0, done: 0 },
        [workLabel('r1', 'R1 · 200 Ом', -2.6, 25)],
    ),
    flatBeat(
        'Переверни плату. Зажми края горизонтально над ковриком. Корпус R1 снизу, обе ножки и кольца площадок сверху.',
        camera([-12, 40, 0], [-30, 60, -108], 36),
        { n: 1, done: 0 }, [], { d: 9, move: 0 },
    ),
    flatBeat(
        'Со стороны выводов приложи бок жала к кольцу и ножке. Подай припой с другой стороны. Убери припой, затем жало.',
        rear,
        { n: 1, done: 0, joint: [0, 0] },
        [workLabel('pad', 'Кольцо и вывод', -2.69, 29.38, -1, 'l')],
    ),
    flatBeat(
        'Припаяй второй вывод R1 тем же движением. Убери припой, затем жало. Держи стойку неподвижно, пока шов остывает.',
        rear,
        { n: 1, done: 0, upperSoldered: true, joint: [0, 1] },
        [workLabel('lead', 'Второй вывод', -2.46, 20.2, -1)],
        { d: 9 },
    ),
    flatBeat(
        'Дай швам R1 остыть. Оставь плату в зажимах ножками вверх. Надень защитные очки перед обрезкой.',
        camera([0, 38, 0], [-23, 5, -46], 29),
        { n: 1, done: 1, trimReady: true }, [],
        { d: 9, move: 0, cam2: camera([-2.6, 38, -2], [-31, 4, -27], 23) },
    ),
    flatBeat(
        'Придержи кончик первой ножки. Подведи синие бокорезы сбоку, плоской стороной к плате. Сожми лезвия над швом.',
        camera([-2.69, 42.38, -3], [-30, 4, -24], 19),
        { n: 1, done: 1, trimPin: 0 }, [],
        { d: 10, labels: (_S, u) => u < 0.30 ? [workLabel('cut', 'Место среза', -2.69, 29.38, resistorCutZ, 'r')] : [] },
    ),
    flatBeat(
        'Повтори со второй ножкой. Оставь немного проволоки над припоем. Сожми ручки один раз и убери обрезок.',
        camera([-2.46, 33.2, -3], [-30, 4, -24], 19),
        { n: 1, done: 1, trimPin: 1 }, [],
        { d: 10 },
    ),
    flatBeat(
        'Проверь сбоку и сзади. Оба коротких вывода R1 в центре целых швов. Соседняя пара отверстий R2 пока пустая.',
        camera([-2.6, 36.8, -1.5], [-36, 4, -13], 25),
        { n: 1, done: 1 }, [],
        {
            d: 9,
            cam2: camera([0, 36.8, -1.5], [0, 0, -41], 25),
            labels: (_S, u) => {
                if (u >= 0.68) return [workLabel('r2-empty', 'R2 · пусто', 3.8, 20.44, -0.75, 'l')];
                return u > 0.20 ? [workLabel('stub', 'Короткий кончик', -2.69, 29.38, resistorCutZ)] : [];
            },
        },
    ),
    flatBeat(
        'R2 идёт рядом с готовым R1, ближе к внешнему краю. Вставь резистор около 10 кОм со стороны надписей.',
        res, { faceUp: true, n: 2, drop: 1, done: 1 },
        [workLabel('r2', 'R2 · 10 кОм', 2.5, 25)], { d: 9, move: 0 },
    ),
    flatBeat(
        'Придержи резистор, переверни плату и закрепи за края. Корпуса R1 и R2 снизу. Два длинных вывода R2 сверху.',
        camera([-6, 39, 0], [-22, 42, -82], 35), { n: 2, done: 1 }, [], { d: 10, move: 0 },
    ),
    flatBeat(
        'Приложи жало к первой ножке R2 и её кольцу. Подай припой к месту контакта. Убери припой, затем жало.',
        camera([2.36, 42.38, -1], [-12, 18, -40]), { n: 2, done: 1, joint: [1, 0] },
        [workLabel('pin', 'Первый вывод R2', 2.36, 29.38, -1)], { d: 10 },
    ),
    flatBeat(
        'Так же припаяй второй вывод R2. Оставь плату в зажимах, пока оба шва не застынут.',
        camera([2.51, 33.44, -1], [-12, 18, -40]), { n: 2, done: 1, part: 1, upperSoldered: true, joint: [1, 1] },
        [workLabel('pin', 'Второй вывод R2', 2.51, 20.44, -1)], { d: 9 },
    ),
    ...[0, 1].map(pin => flatBeat(
        pin ? 'Подрежь второй вывод. Осмотри оба шва R2: припой соединяет ножку с кольцом. Между соседними кольцами есть просвет.'
            : 'Надень очки. Придержи свободный конец первой ножки R2 и срежь его над швом плоской стороной бокорезов к плате.',
        camera([2.5, pin ? 33.44 : 42.38, -2], [-27, 7, -30], 25),
        { n: 2, done: 2, part: 1, trimPin: pin }, [], { d: 11 },
    )),
    flatBeat(
        'R1 и R2 готовы. Оставь эту стойку в зажимах. Открой главу 3 «Собери четыре стойки»: дальше на этой же плате идёт Q1.',
        camera([0, 49, 1], [8, 22, 70]), { faceUp: true, n: 2 },
        [workLabel('q1', 'Дальше Q1', 0.6, 40)], { d: 11, move: 0, link: { text: 'Продолжить с Q1', href: '#light' } },
    ),
]);
const batchView = camera([0, 8, -1], [0, 168, 64], 44);
export const signals = chapter(
    'light',
    'Собери четыре стойки',
    'Закончи первую стойку, затем собери по очереди ещё три такие же.',
    '25 мин',
    [
        flatBeat(
            'На той же стойке с R1 и R2 вставь транзистор 8550 в Q1. Плоскую сторону совмести с прямой линией контура.',
            camera([0.5, 53, 1], [11, 12, 43]),
            { faceUp: true, n: 3, drop: 2, done: 2 },
            [workLabel('q', 'Q1 · 8550', 0.5, 40)], { d: 10 },
        ),
        flatBeat(
            'Переверни плату выводами вверх и закрепи горизонтально. Припаяй три вывода Q1. Дай остыть и подрежь.',
            camera([-15, 52, -1], [-12, 26, -73], 35), { n: 3, done: 2, joint: [2, 0] },
            [], { d: 10, move: 0 },
        ),
        flatBeat(
            'Вставь индикатор в SEG. Совмести точку справа внизу с точкой на плате.',
            post,
            { faceUp: true, n: 4, drop: 3, done: 3 },
            [workLabel('dot', 'Точка справа внизу', -8.7, 32.7, 7)],
        ),
        flatBeat(
            'Придержи индикатор и закрепи плату ножками вверх. Прихвати один вывод SEG, проверь посадку и пропаяй остальные.',
            camera([-15, 52, -1], [-12, 26, -73], 35), { n: 4, done: 3, joint: [3, 0] },
            [], { d: 10, move: 0 },
        ),
        flatBeat(
            'Красный вставь в R. Длинная ножка идёт в левое квадратное отверстие, короткая в круглое.',
            leds,
            { faceUp: true, n: 5, drop: 4, done: 4 },
            [workLabel('r', 'R · красный', -27, 46, 1, 'l')],
        ),
        flatBeat(
            'Так же поставь жёлтый в Y и зелёный в G.',
            leds,
            { faceUp: true, n: 7, drop: 6, done: 6 },
            [workLabel('y', 'Y', -26, 38.7, 5, 'l'), workLabel('g', 'G', -26, 31.7, 5)],
        ),
        flatBeat(
            'Закрепи плату ножками вверх. Припаяй оба вывода каждого светодиода. Подрежь ножки, когда припой застынет.',
            camera([-15, 52, -1], [-12, 26, -73], 35), { n: 7, done: 4, joint: [4, 0] },
            [], { d: 10, move: 0 },
        ),
        flatBeat(
            'Проверь первую стойку: R1, R2, Q1, индикатор и три светодиода на месте. Дай швам остыть, сними плату с зажимов.',
            post,
            { faceUp: true, n: 7 },
            [workLabel('tab', 'Язычок', 0, 3, 0)],
        ),
        beat(
            'Отложи готовую первую стойку. Возьми вторую пустую. Начни с R1 и R2 в главе 2, затем вернись сюда для Q1, SEG и огней.',
            batchView, { mode: 'batch', finished: 1 },
            [label('next', 'Возьми вторую', [-27, 10, 0])], { d: 12, move: 0, link: { text: 'Начать следующую стойку', href: '#first' } },
        ),
        beat(
            'Так же собери третью и четвёртую по одной. Когда готовы все четыре, отложи их и открой главу 4 про большую плату.',
            batchView, { mode: 'batch', finished: 4 },
            [label('done', 'Все четыре готовы', [0, 10, 0])], { d: 11, move: 0, link: { text: 'Перейти к большой плате', href: '#base' } },
        ),
    ],
);
// Follow each tip even when both are clear of the heater or the viewer seeks backwards.
function sizes(S, showOld = true) {
    const { standard, fine } = S.crossing.exchange;
    return [
        showOld && { id: 'old', text: 'TS1432 · 0,5 мм', at: standard.localToWorld(new Vector3(-1.5, 8, 0)), side: 't', strong: true },
        { id: 'new', text: 'TS1434 · 0,3 мм', at: fine.localToWorld(new Vector3(1.5, 8, 0)), side: 'b', strong: true },
    ].filter(Boolean);
}
const change = (index, text, marks, cam = camera([6, 13, 5], [-8, 88, 38], 42)) =>
    beat(text, { ...cam, minAspect: index === 0 ? 1.48 : 1.24 }, { mode: 'change', change: index }, [], {
        move: 0, d: [7, 8, 7, 12, 7, 7][index],
        labels: typeof marks === 'function' ? marks : () => marks,
    });

// Keep close-ups in the PCB coordinate system when the four clips raise it.
function held(text, cam, shot, marks, options = {}) {
    const lift = ([x, y, z]) => [x, y + 0.055, z];
    const view = c => ({ ...c, p: lift(c.p), t: lift(c.t) });
    const liftLabel = l => ({ ...l, at: new Vector3(...lift(l.at.toArray())) });
    const labels = typeof marks === 'function' ? (S, u) => marks(S, u).map(liftLabel) : () => marks.map(liftLabel);
    return beat(text, view(cam), { ...shot, holder: true }, [], {
        labels,
        ...options, move: 0, cam2: options.cam2 && view(options.cam2),
    });
}
const macro = camera([-4.95, 9.15, 14.55], [-27, 24, 3], 4.6);
const contact = camera([-5.03, 9.14, 14.16], [-19, 28, -17], 4.9);
const detail = (u1, text, marks, cam = macro, cam2) =>
    held(text, cam, road(1, { reverse: true, u1 }), marks, { cam2 });

export const controller = chapter(
    'base',
    'Обратная сторона платы',
    'Установи контроллер и гнездо Micro USB.',
    '20 мин',
    [
        change(0, 'Сверь Goot TS1430 с инструкцией. Если крепление другое, остановись.', S => [
            ...sizes(S),
            label('grip', 'Goot TS1430', [102, 18, 0]),
            label('collar', 'Гайка', [64, 18, 0], 't'),
        ], camera([75, 12, 4], [0, 192, 81], 36)),
        change(1, 'Вынь вилку. Дождись полного остывания. Глядя со стороны жала, отверни гайку пальцами.', [
            label('nut', 'Против часовой стрелки', [63, 18, 0], 'l'),
        ], camera([64, 13, 0], [-48, 20, 23], 25)),
        change(2, 'Стяни кожух с гайкой к острию. Под ним видно основание жала 0,5 мм.',
            (S, u) => sizes(S, u >= 0.52)),
        change(3, 'Сними жало 0,5 мм. Надень жало 0,3 мм полым концом на керамику без усилия. Не гни стержень. Втулку оставь на месте.',
            (S, u) => {
                const marks = sizes(S);
                if (u > 0.24 && u < 0.77) marks.push(label('heater', 'Керамика', [29, 15, 0], 't'));
                marks.push(label('bush', 'Втулка', [54, 15, 0], 'b'));
                return marks;
            }),
        change(4, 'Надвинь кожух поверх жала узким концом к острию. Гайка встанет у резьбы.',
            (S, u) => {
                const marks = [label('thread', 'Резьба', [65, 17.45, 0], 't')];
                if (u < 0.33 || u > 0.86) marks.push(...sizes(S, false));
                return marks;
            }),
        change(5, 'Затяни только гайку от руки. Проверь жало на люфт и убери паяльник на подставку.', [
            label('nut', 'По часовой стрелке', [63, 18, 0], 't'),
            label('nose', '0,3 мм', [6, 14.2, 0], 't'),
        ], camera([40, 13, 0], [-5, 78, 30], 31)),
        beat(
            'Отожми влажную губку. Проветри комнату, надень защитные очки. Включи Goot. При нагреве до 320 °C залуди жало.',
            camera([78, 11, 0], [5, 32, 20], 44),
            { mode: 'clean' },
            [label('sponge', 'Влажная губка', [76, 10.5, 6], 'l')],
        ),
        beat(
            'Если кончик в налёте, быстро проведи им по влажной губке. Не скобли покрытие. Сразу добавь свежий припой.',
            camera([79, 12.8, 0], [-12, 29, 20], 17),
            { mode: 'clean', clean: 'wipe' },
            [label('wipe', 'Один короткий взмах', [76, 10.5, 0], 'l')],
        ),
        beat(
            'Коснись припоем жала 0,3 мм. Нужна серебристая плёнка. Если шарик скатился, повтори чистку и лужение.',
            camera([80, 14.99, 4], [-5, 12, 34], 5.2),
            { mode: 'clean', clean: 'tin' },
            [label('coat', 'Тонкий слой', [80.72, 15.51, 4])],
        ),
        held(
            'Закрепи плату за края четырьмя зажимами. Надпись U1 к тебе, micro справа вверху. Настрой лупу на 3×.',
            camera([19, 34, 0], [0, 221, 67], 39),
            road(0, { reverse: true }),
            [label('u', 'U1', [0.2, 9, 21]), label('usb', 'micro', [44, 9, -45])],
        ),
        held(
            'Совмести точку на корпусе с точкой на плате слева вверху. Выемка на рисунке сверху. Если метка неясна, остановись.',
            camera([5, 10, 21], [1, 49, 12]),
            road(1, { reverse: true, insert: 0, u1: 'align' }),
            [label('pin', 'Вывод 1', [-2.5, 11.3, 13.24], 'l')],
        ),
        beat(
            'Найди маркер с надписью #951 и синим колпачком. Сними колпачок. Внутри жидкий флюс для пайки.',
            { ...camera([46, 7, 0], [0, 137, 36], 32), minAspect: 1.46 },
            { mode: 'marker' }, [], {
                move: 0, d: 8,
                cam2: { ...camera([26, 7, -3], [0, 95, 25], 33), minAspect: 1.46 },
                labels: (S, u) => u < 0.67 ? [] : [label('felt', 'Фетровый наконечник', [1, 7.6, 0], 'b')],
            },
        ),
        detail('aim', 'При нагреве флюс снимает плёнку окислов. Припой легче растекается по ножке и площадке.', [
            label('row', 'Стык ножки и площадки', [-4.95, 8.97, 12.89], 'l'),
        ], camera([-5, 16, 17], [-22, 22, 48], 24), camera([-5, 12, 16], [-22, 22, 48], 13)),
        detail('flux', 'На обесточенной плате легко проведи по стыкам. Жёлтым показан флюс. Вживую виден лишь влажный блеск.',
            (S, u) => u < 0.37 ? [] : [label('film', 'Флюс #951', [-5.24, 8.88, 13.1], 'b')]),
        detail('hold', 'Поставь пинцет на торцы корпуса, вдали от ножек. Удерживай чип на месте, пока прихватываешь первый угол.', [
            label('grip', 'За корпус', [0.15, 10.6, 30.41], 'l'),
        ], camera([0, 9.5, 21], [19, 38, 5], 31)),
        detail('tack', 'Коснись стыка жалом с крошечной каплей. Прихвати крайнюю ножку и отведи жало. Отпусти пинцет, когда шов застынет.', [
            label('first', 'Вывод 1', [-4.64, 9, 12.89], 'l'),
        ]),
        detail('opposite', 'Сверь все 28 ножек под лупой. Если каждая по центру своей площадки, так же прихвати дальний угол по диагонали.', [
            label('diagonal', 'Второй угол', [5.25, 9, 29.4]),
        ], chip),
        detail('contact', 'Дальше замедлено. Коснись боком залуженного кончика и ножки, и площадки. Вживую грей лишь пару секунд.', [
            label('foot', 'Ножка', [-4.54, 9.02, 14.16], 'l'),
            label('land', 'Площадка', [-5.89, 8.82, 14.16]),
        ], contact),
        detail('feed', 'Коснись стыка припоем с другой стороны. Проволоки 0,8 мм хватит на долю миллиметра. Как потечёт, убери проволоку.', [
            label('flow', 'Замедлено', [-4.08, 9.94, 12.89], 'l'),
        ], contact),
        detail('lift', 'Сразу отведи жало. Не двигай плату, пока припой застывает. От ножки к площадке идёт плавный скат.', [
            label('joint', 'Плавный край', [-5.15, 8.97, 14.16]),
        ], contact, camera([-4.98, 9.12, 14.16], [-20, 13, -25], 3.65)),
        held('Посмотри повтор в обычном темпе. Сначала жало, затем припой. Убери проволоку, потом жало. Дай шву остыть.',
            macro, road(1, { reverse: true, u1: 'pace' }),
            [label('speed', 'Обычная скорость', [-4.09, 9.98, 12.89], 'l')], { d: 9 }),
        detail('bead', 'Если припой застыл шариком, остановись. Край площадки остался сухим. Не добавляй ещё припоя.', [
            label('ball', 'Комок', [-5.08, 9.39, 14.16], 'l'),
            label('dry', 'Сухой край', [-5.86, 8.82, 14.16]),
        ]),
        detail('repair', 'Дай остыть. Добавь флюс и кратко прогрей стык чистым залуженным жалом. Через пару секунд убери жало.', [
            label('retry', 'Без проволоки', [-5.08, 8.96, 14.16], 'l'),
        ]),
        detail('sweep', 'Замедлено. Добавь флюс. Веди каплю на жале вдоль концов ножек без нажима. Пройди весь ряд по 3–4 ножки.', [
            label('start', 'Начни здесь', [-5.41, 8.84, 15.43], 'l'),
        ], camera([-4.95, 9.12, 17.3], [-26, 26, 2], 6.1)),
        detail('bridge', 'Если припой соединил соседние ножки, питание не подключай. Нанеси флюс на перемычку.', [
            label('bridge', 'Перемычка', [-5.03, 9.23, 14.79], 'l'),
        ]),
        detail('wick', 'Положи свежую оплётку на перемычку. Прижми жалом сверху. Как медь посеребрится, подними оба вместе. Не тяни.', [
            label('wick', 'Оплётка 1,5 мм', [-5.86, 9.23, 14.79], 'l'),
        ]),
        detail('inspect', 'Повтори на втором ряду. Под лупой проверь 14 ножек с каждой стороны. У каждой свой шов, между ними чистые зазоры.', [
            label('gap', 'Зазор', [-5.15, 8.82, 14.8], 'l'),
        ], camera([-4.95, 9.12, 17.3], [-26, 26, 2], 6.1), chip),
        held(
            'Поставь гнездо micro входом наружу. Запаяй обе крепёжные лапки и два отдельных контакта питания. Кабель пока вынут.',
            usb,
            road(2, { reverse: true, insert: 1 }),
            [label('mouth', 'Вход за край платы', [43.6, 10.3, -50.5], 'l')],
        ),
    ],
);
export const roadTop = chapter('controls', 'Ползунок и конденсаторы', 'Сверь полярность C1 до пайки.', '5 мин', [
    beat(
        'Поверни плату дорогой вверх. Вставь ползунок в POWER1 рычажком к краю. Запаяй выводы и крепления. Оставь его у 关.',
        powerSwitch,
        road(3, { insert: 2 }),
        [label('off', '关 · выкл.', [-40, 10, 47])],
    ),
    beat(
        'У C1 на 10 мкФ полоса с минусами идёт к заштрихованной половине круга. Сверь её до пайки. Длинная ножка идёт к плюсу.',
        caps,
        road(4, { insert: 3 }),
        [label('c1', 'C1 · минус на полосе', [46, 13, 47.8])],
    ),
    beat(
        'Вставь оранжевый диск 104 в C2 любой стороной. Придержи оба конденсатора, пока переворачиваешь плату.',
        caps,
        road(5, { insert: 4 }),
        [label('c2', 'C2 · 104', [41.2, 12, 45.5], 'l')],
    ),
    beat(
        'Закрепи плату горизонтально дорогой вниз, оставив место под деталями. Припаяй по два вывода C1 и C2. Остуди и подрежь.',
        camera([-44, 65, 45], [-4, 36, 24], 35),
        road(5, { reverse: true, raised: true, capClamp: true, baseJoint: [-45.9, 65.2, 44.05] }),
        [], { d: 11, move: 0 },
    ),
]);
export const mount = chapter(
    'mount',
    'Поставь стойки',
    'Совмести контактные пары по обе стороны каждой прорези.',
    '15 мин',
    [
        beat(
            'Поверни дорогу гнездом USB в дальний левый угол. Цифры смотрят как в модели. Проверь направление всех четырёх до пайки.',
            camera([0, 12, 0], [0, 170, 45], 42),
            road(5, { poles: 4, mount: true }),
        ),
        beat(
            'Зажми стойку под 90° к основанию. Наклони весь узел швом вверх, закрепи и прихвати пару площадок сверху.',
            camera(seamPoint([-20, 38, -35], 1), [50, 84, 72]),
            road(5, { poles: 1, seam: 1, tack: true, baseJoint: [-31.0, 35, -32.4] }),
            [label('clip','Зажим держит стойку',seamPoint([-32.43,67.2,-1.9], 1),'l')],
            {cam2: camera(seamPoint([-31,35,-32.4], 1), [26, 40, 40]), d: 10},
        ),
        beat(
            'Дай шву остыть. Наклони узел другой стороной вверх и закрепи. Пропаяй пары с этой стороны, оставляя просветы.',
            camera(seamPoint([-33.6,35,-32.4], -1), [-21, 37, 28]),
            road(5, { poles: 1, seam: -1, baseJoint: [-33.6, 35, -32.4] }),
        ),
        beat(
            'Закрепи оставшиеся три стойки так же. Осмотри низ платы под увеличением, убери обрезки. Кабель всё ещё вынут.',
            hero,
            road(5, { poles: 4 }),
        ),
    ],
);
export const testing = chapter(
    'power',
    'Первое включение',
    'Увидь смену сигналов и отсчёт на всех четырёх цифрах.',
    '3 мин',
    [
        beat(
            'Без кабеля поставь ползунок в 关. Проверь сопротивление между двумя контактами питания micro. Устойчивый ноль опасен.',
            camera([43.6, 64, -41.2], [2, 23, 5]),
            road(5, {
                reverse: true,
                raised: true,
                poles: 4,
                test: [
                    [42.33, 63.77, -39.85],
                    [44.9, 63.77, -39.85],
                ],
            }),
        ),
        beat(
            'Переведи в 开. Прозвони ножки C1 снизу, верни в 关. При устойчивом писке или почти нуле оставь USB отключённым.',
            camera([-46, 64, 45], [-6, 24, 15]),
            road(5, {
                reverse: true,
                raised: true,
                poles: 4,
                test: [
                    [-45.9, 65.2, 44.05],
                    [-45.9, 65.2, 46.55],
                ],
            }),
        ),
        beat(
            'Отключи паяльник и оставь на подставке. Убери зажимы. Подключи Micro USB к источнику 5 В, 1 А и переведи ползунок в 开.',
            hero,
            { ...ready, connect: true },
        ),
        beat(
            'Посмотри полный цикл. Четыре цифры считают, огни сменяются. При запахе или быстром нагреве сразу отключи USB.',
            hero,
            ready,
            [],
            { d: 20, cam2: camera([0, 23, 0], [118, 70, 115]) },
        ),
        beat(
            'Одна стойка погасла? Отключи USB и осмотри её нижние швы. Для одного огня проверь полярность. После работы вымой руки.',
            post,
            { n: 7 },
            [workLabel('feet', 'Проверь обе стороны', 0, 3)],
        ),
    ],
);
