// Shots in the original Explain player. Dimensions and camera marks below are in millimetres.
import { Vector3 } from 'three';
import { smooth, span } from '../anim.js';
import layout from './post-layout.json' with { type: 'json' };
import { lightPost, resistorCutZ } from './crossing.js';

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
const underside = camera([0, 8, 3], [0, 148, 30], 42);
const chip = camera([0, 9, 21], [3, 40, 24]);
const usb = camera([43.6, 9, -46.5], [9, 20, -22]);
const caps = camera([44, 11, 45], [8, 27, 17]);
const powerSwitch = camera([-38, 10, 47], [8, 26, 18]);
const foot = camera([-32, 39, -36], [27, 17, 28]);
const pos = (a) => new Vector3(...mm(a));
function label(id, text, point, side = 'r') {
    return { id, text, at: pos(point), side, strong: true };
}
const workLabel = (id, text, x, y, z = 2, side = 'r') => label(id, text, [x, y + 13, z], side);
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
    C.base.visible = assembled;
    C.work.g.visible = front || wide;
    C.holder.visible = wide || !!shot.clamp;
    C.roadHolder.visible = !!shot.jig;
    C.stand.visible = wide;
    C.base.rotation.z = shot.reverse ? Math.PI : 0;
    C.base.position.y = shot.jig ? 34 : shot.raised ? 63 : shot.reverse ? 8 : 7;
    C.work.g.position.set(0, 13, 0);
    C.flatHolder.visible = !!shot.flat;
    C.work.g.rotation.set(shot.flat ? Math.PI / 2 : 0, 0, 0);
    if (shot.flat) C.work.g.position.set(0, 36, -25);
    C.work.g.visible = (front && !shot.meter) || wide;
    seat(C.work, n, drop, u, done);
    if (shot.upperSoldered) C.work.joints[0][0].visible = true;
    lightPost(C.work, 0, 0, false);
    C.extras.forEach((p, i) => {
        p.visible = i < extra;
        p.position.z = 0.76 + (i === insert ? (1 - fraction(u)) * 11 : 0);
    });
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
        inset.position.set(...(onPost ? [-12.7, 62, 2] : [0, 21, 27]));
        inset.rotation.x = onPost ? 0 : -0.95;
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
        let value = powered ? 'Auto' : '', unit = '';
        if (measuring) {
            sample.visible = true;
            sample.position.set(0, 3.06, 37);
            // The points meet bare metal on opposite sides of the striped body.
            probePair(S, [-11, 3.27, 37], [11, 3.27, 37], held, -0.85, 0.98);
            if (held === 1) {
                value = sample === C.loose ? '200' : '10.00';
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
    const ends = C.work.tails[0];
    for (const tail of ends.children) {
        tail.visible = true;
        tail.rotation.y = 0;
        tail.position.z = resistorCutZ;
    }

    if (shot.trimReady) ends.visible = true;
    if (shot.trimPin !== undefined) {
        const pin = shot.trimPin, jaw = C.cutters, joint = C.work.joints[0][pin].position;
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
        C.meter.set({ value: touching ? '0.0' : 'Auto', unit: touching ? 'Ω' : '' });
        const black = second ? [r[0] + (g[0]-r[0])*move, r[1] + (g[1]-r[1])*move, r[2] + Math.sin(Math.PI*move)*8] : r;
        for (const [key, point, direction] of [['probeR', y, -1], ['probeB', black, 1]]) {
            const lift = second ? 0 : (1-move)*9;
            S.a(key).show().at(...mm([point[0],point[1],point[2]+lift]))
                .turn(0, 0.8, direction * 1.32);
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
    if (shot.baseJoint) solder(S, shot.baseJoint, u);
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
    const flat = ([x, y, z]) => [x, 0.036 - z, y - 0.038];
    const view = (c) => ({ ...c, p: flat(c.p), t: flat(c.t) });
    const marks = options.labels || (() => labels);
    return beat(text, view(cam), { ...shot, flat: true }, [], {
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
export const preparation = chapter('bench', 'Твой перекрёсток', 'Узнай детали и закрепи первую стойку.', '5 мин', [
    beat('Вот что ты соберёшь. На каждом углу дороги три огня и цифра обратного отсчёта.', hero, ready, [], {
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
    beat(
        'Зажми холодную стойку за свободные края. Слегка качни её. Площадки и отверстия остаются открытыми.',
        post,
        { clamp: true },
        [workLabel('grip', 'Свободный край', -34, 38, -1, 'l')],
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
    beat('Удерживай среднюю красную кнопку SEL до включения экрана. Оставь прибор в автоматическом режиме AUTO.',
        meterFace, { meter: 'power' }, [label('sel', 'Удерживай SEL', [0, 30, -43])], { d: 10 }),
    beat('Сведи металлические острия. Прибор пищит, на экране около нуля Ом. Разведи щупы, и писк прекратится.',
        camera([0, 15, 38], [0, 81, 55], 30), { meter: 'tips' }, [],
        { d: 11, labels: (_S,u) => u >= 0.46 && u <= 0.73 ? [label('beep','Слышен писк',[0,15,38])] : [] }),
    beat('Если звука нет, проверь посадку штекеров и надпись AUTO. К проверке платы переходи, когда острия дают писк.',
        meterFace, { meter: 'ready' }, [], { d: 10 }),
    beat('Возьми пустую стойку надписями к себе. Слева три пары отверстий. Найди квадратные площадки возле букв R, Y и G.',
        camera([-20, 52, 0], [0, 2, 65], 33), {}, [],
        { d: 11, cam2: camera([-24.5, 52, 0], [0, 2, 46], 32) }),
    beat('Чёрным щупом коснись металла квадрата R сверху. Красным коснись квадрата Y посередине. Держи оба до писка.',
        padCamera, { common: 'ry' }, [],
        { d: 12, labels: (_S,u) => [workLabel('r','R · чёрный',-27.87,45.875,0.8,'l'), workLabel('y',u < 0.57 ? 'Y · красный' : 'Y · писк',-27.97,38.713,0.8)] }),
    beat('Оставь красный на Y. Перенеси чёрный с R на нижний квадрат G. Второй писк подтверждает общую дорожку трёх огней.',
        padCamera, { common: 'yg' }, [],
        { d: 12, labels: (_S,u) => [workLabel('y','Y · держи',-27.97,38.713,0.8), workLabel('g',u < 0.57 ? 'G · чёрный' : 'G · писк',-27.94,31.724,0.8,'l')] }),
    beat('Если писка нет, снова сведи острия. Если они пищат, повтори на чистом металле квадратов. До проверки отложи пайку.',
        camera([-24.5,52,0],[0,2,46],32), {}, [], { d: 11 }),
    beat('Положи свободный резистор на коврик. Красным щупом коснись голой ножки слева, чёрным другой ножки справа.',
        resistorView, { meter: '200' }, [], { d: 11, move: 0 }),
    beat('Держи щупы на ножках. На экране около 200 и знак Ω. Отложи этот резистор для R1. Цвет щупов можно менять местами.',
        displayView, { meter: '200-read' }, [], { d: 11 }),
    beat('Возьми следующий резистор и повтори замер. На каждую металлическую ножку приходится одно остриё.',
        resistorView, { meter: '10k' }, [], { d: 9 }),
    beat('Около 10 и знак kΩ означают 10 000 Ом. Это R2. Отложи четыре штуки для R1 и четыре для R2.',
        displayView, { meter: '10k-read' }, [], { d: 12 }),
    beat(
        'Проверь подставку на холодном паяльнике. Включи CXG на 330 °C. Нанеси на чистое жало тонкий слой припоя.',
        bench,
        { mode: 'bench', tip: true },
        [label('iron', 'CXG · 330 °C', [88, 15, 8])],
    ),
    beat(
        'Вставь 200 Ом в R1 со стороны надписей. Оба вывода пройдут насквозь. При других номиналах остановись до пайки.',
        res,
        { n: 1, drop: 0, done: 0 },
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
    beat(
        'Вставь 10 кОм в R2 со стороны надписей. Снова закрепи плату ножками вверх, припаяй их и подрежь.',
        res,
        { n: 2, drop: 1, done: 1 },
        [workLabel('r2', 'R2 · 10 кОм', 2.5, 25)], { d: 9 },
    ),
]);
export const signals = chapter(
    'light',
    'Собери четыре стойки',
    'Проверь Q1, точку индикатора и полярность двенадцати огней.',
    '25 мин',
    [
        beat(
            'Установи транзистор 8550 в Q1. Плоская сторона корпуса совпадает с прямой линией контура. Пропаяй три ножки.',
            camera([0.5, 53, 1], [11, 12, 43]),
            { n: 3, drop: 2, done: 2 },
            [workLabel('q', 'Q1 · 8550', 0.5, 40)],
        ),
        beat(
            'Вставь индикатор в SEG. Совмести точку справа внизу с точкой на плате. Прихвати одну ножку, проверь и пропаяй десять.',
            post,
            { n: 4, drop: 3, done: 3 },
            [workLabel('dot', 'Точка справа внизу', -8.7, 32.7, 7)],
        ),
        beat(
            'Красный вставь в R. Длинная ножка идёт в левое квадратное отверстие, короткая в круглое. Прихвати и проверь посадку.',
            leds,
            { n: 5, drop: 4, done: 4 },
            [workLabel('r', 'R · красный', -27, 46, 1, 'l')],
        ),
        beat(
            'Так же поставь жёлтый в Y и зелёный в G. Припаяй по две ножки каждого светодиода и подрежь их после остывания.',
            leds,
            { n: 7, drop: 6, done: 6 },
            [workLabel('y', 'Y', -26, 38.7, 5, 'l'), workLabel('g', 'G', -26, 31.7, 5)],
        ),
        beat(
            'Повтори сборку ещё на трёх стойках. На каждой красный сверху, зелёный снизу. Контакты язычка оставь чистыми.',
            post,
            { n: 7 },
            [workLabel('tab', 'Язычок', 0, 3, 0)],
        ),
    ],
);
export const controller = chapter(
    'base',
    'Обратная сторона платы',
    'Установи контроллер и гнездо Micro USB.',
    '20 мин',
    [
        beat(
            'Переверни большую плату дорогой вниз. Поверни её надписью U1 к себе. Гнездо micro окажется в дальнем правом углу.',
            underside,
            road(0, { reverse: true }),
            [label('u', 'U1', [0.2, 9, 21]), label('usb', 'micro', [44, 9, -45])],
        ),
        beat(
            'Найди вывод 1 по точке или выемке корпуса. На таком виде это верхняя левая ножка U1. Если метка неясна, остановись.',
            chip,
            road(1, { reverse: true, insert: 0 }),
            [label('pin', 'Вывод 1', [-4.7, 10, 12.9], 'l')],
        ),
        beat(
            'Нанеси флюс. Прихвати одну угловую ножку и проверь, что все 28 лежат на площадках. Затем прихвати противоположный угол.',
            chip,
            road(1, { reverse: true, baseJoint: [-4.7, 9.25, 12.9] }),
            [label('pin', 'Сначала один угол', [-4.7, 9.25, 12.9], 'l')],
        ),
        beat(
            'Пропаяй остальные ножки по одной. Между ними должны остаться просветы. Лишний припой сними оплёткой с флюсом.',
            chip,
            road(1, { reverse: true, baseJoint: [5, 9.25, 29.4] }),
        ),
        beat(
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
        'Вставь оранжевый диск 104 в C2 любой стороной. Пропаяй по два вывода C1 и C2 с обратной стороны и подрежь их.',
        caps,
        road(5, { insert: 4 }),
        [label('c2', 'C2 · 104', [41.2, 12, 45.5], 'l')],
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
            'Двумя зажимами держи основание за края. Третьим удерживай стойку под 90°. Прихвати одну пару площадок.',
            camera([-7, 36, -36], [35, 76, 115]),
            road(5, { poles: 1, jig: true, tack: true, baseJoint: [-31.0, 35, -32.4] }),
            [label('clip','Зажим держит стойку',[-32.43,67.2,-1.9],'l')],
            {cam2: foot, d: 10},
        ),
        beat(
            'Проверь угол сбоку. Запаяй каждую совпавшую пару с обеих сторон стойки. Оставь просветы между соседними швами.',
            camera([-32, 37, -36], [-21, 12, 28]),
            road(5, { poles: 1, jig: true }),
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
