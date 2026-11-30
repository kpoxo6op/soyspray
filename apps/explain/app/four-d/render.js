import { rotate4, section } from './geometry.js';

const lerp = (a, b, t) => a + (b - a) * t;

function fitCanvas(canvas, ratio) {
    const w = canvas.clientWidth,
        h = canvas.clientHeight;
    const width = Math.round(w * ratio),
        height = Math.round(h * ratio);
    if (canvas.width !== width || canvas.height !== height) {
        canvas.width = width;
        canvas.height = height;
    }
    const ctx = canvas.getContext('2d');
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, w, h);
    return { ctx, w, h };
}

// A pinhole in the w direction projects 4D to 3D. An ordinary camera orbits
// that result. In section mode only the final camera is needed.
export function draw(canvas, shape, settings, thumbnail = false) {
    const { angle, yaw, pitch, mode, level } = settings;
    const { ctx, w, h } = fitCanvas(canvas, thumbnail ? 1.5 : Math.min(devicePixelRatio || 1, 1.5));
    if (!w || !h) return;
    const near = [124, 255, 218],
        far = [129, 115, 228];
    const isLens = mode === 'lens';
    const isCell = mode === 'chamber',
        isSlice = mode === 'slice';
    let points, edges, depths, faces;
    if (isSlice) {
        const cut = section(shape.vertices, shape.faces, level);
        points = cut.points;
        edges = cut.edges;
        depths = points.map((p) => p[2]);
        faces = [];
    } else {
        const rotated = isLens ? shape.vertices : shape.vertices.map((p) => rotate4(p, angle));
        const eye = isLens ? 1.002 : 1.52;
        depths = rotated.map((p) => p[3]);
        points = rotated.map(([x, y, z, w]) => {
            const f = eye / (eye - w);
            return [x * f, y * f, z * f];
        });
        edges = isCell ? shape.cellEdges : shape.edges;
        faces = isCell ? shape.cellFaces : shape.faces;
    }
    const ids = isCell ? [...shape.cell] : points.map((_, i) => i);
    const center = [0, 0, 0];
    if (isCell) for (const i of ids) for (let j = 0; j < 3; j++) center[j] += points[i][j] / ids.length;
    const radius = isCell
        ? Math.max(...ids.map((i) => Math.hypot(...points[i].map((v, j) => v - center[j]))))
        : isSlice
          ? 1
          : isLens
            ? 4.92 / settings.magnification
            : 1.23;
    const size = Math.min(w * 0.445, h * 0.445) / Math.max(0.01, radius);
    const cy = Math.cos(yaw),
        sy = Math.sin(yaw),
        cp = Math.cos(pitch),
        sp = Math.sin(pitch);
    const screen = points.map((p) => {
        const x = p[0] - center[0],
            y = p[1] - center[1],
            z = p[2] - center[2];
        const u = x * cy + z * sy,
            v = z * cy - x * sy;
        return [
            w / 2 + u * size,
            h / 2 - (y * cp - v * sp) * size,
            (v * cp + y * sp) / Math.max(0.01, radius),
        ];
    });
    const dense = edges.length > 100;
    if (!thumbnail && faces.length) {
        for (const face of faces) {
            const light = face.reduce((s, i) => s + depths[i], 0) / face.length;
            if (dense && light < 0.5) continue;
            ctx.beginPath();
            face.forEach((idx, j) =>
                j ? ctx.lineTo(...screen[idx].slice(0, 2)) : ctx.moveTo(...screen[idx].slice(0, 2)),
            );
            ctx.closePath();
            ctx.fillStyle = isCell
                ? 'rgba(252,195,112,.055)'
                : light > 0
                  ? 'rgba(125,252,218,.036)'
                  : 'rgba(142,121,239,.032)';
            ctx.fill();
        }
    }
    // Batch luminous strokes by depth. This also keeps the 1,200-edge model
    // inexpensive on a television's software canvas.
    const bands = Array.from({ length: 12 }, () => []);
    for (const edge of edges) {
        const [a, b] = edge;
        const depth = (depths[a] + depths[b]) * 0.32 + (screen[a][2] + screen[b][2]) * 0.12;
        const band = Math.max(0, Math.min(11, Math.round(5.5 + depth * 6)));
        bands[band].push(edge);
    }
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    for (let i = 0; i < bands.length; i++) {
        if (!bands[i].length) continue;
        const t = i / 11;
        const color = isCell
            ? [255, lerp(164, 232, t), lerp(95, 178, t)]
            : far.map((n, j) => lerp(n, near[j], t));
        const rgb = color.map(Math.round).join(',');
        ctx.beginPath();
        for (const [a, b] of bands[i]) {
            ctx.moveTo(screen[a][0], screen[a][1]);
            ctx.lineTo(screen[b][0], screen[b][1]);
        }
        const width = thumbnail ? 0.8 : dense ? 0.75 + t * 1.05 : 1.65 + t * 1.6;
        if (!thumbnail) {
            ctx.lineWidth = width * (dense ? 2.9 : 4.2);
            ctx.strokeStyle = 'rgba(' + rgb + ',' + (dense ? 0.04 + t * 0.055 : 0.06 + t * 0.09) + ')';
            ctx.stroke();
        }
        ctx.lineWidth = width;
        ctx.strokeStyle = 'rgba(' + rgb + ',' + (dense ? 0.17 + t * 0.75 : 0.69 + t * 0.31) + ')';
        ctx.stroke();
    }
    if (!dense && !thumbnail) {
        for (const i of ids) {
            ctx.beginPath();
            ctx.arc(screen[i][0], screen[i][1], 2.5, 0, Math.PI * 2);
            ctx.fillStyle = isCell ? '#ffe9c4' : '#d5fff5';
            ctx.fill();
        }
    }
}
