// Unit circumradius coordinates. The 120-cell uses Coxeter's seven coordinate families.
const signs = (n) =>
    Array.from({ length: 2 ** n }, (_, bits) =>
        Array.from({ length: n }, (_, axis) => (bits & (1 << axis) ? 1 : -1)),
    );
const axes = [0, 1, 2, 3];
const unit = (p) => p.map((x) => x / Math.hypot(...p));

function permutations(seq) {
    if (!seq.length) return [[]];
    return seq.flatMap((x, i) => permutations(seq.filter((_, j) => i !== j)).map((rest) => [x, ...rest]));
}

function chambers() {
    const phi = (1 + Math.sqrt(5)) / 2,
        points = new Map();
    const families = [
        [[2, 2, 0, 0]],
        [[Math.sqrt(5), 1, 1, 1]],
        [[phi ** -2, phi, phi, phi]],
        [[phi ** 2, 1 / phi, 1 / phi, 1 / phi]],
        [[phi ** 2, phi ** -2, 1, 0], true],
        [[Math.sqrt(5), 1 / phi, phi, 0], true],
        [[2, 1, phi, 1 / phi], true],
    ];
    for (const order of permutations(axes)) {
        const inversions = order.reduce((n, a, i) => n + order.slice(i + 1).filter((b) => b < a).length, 0);
        for (const [family, evenOnly] of families) {
            if (evenOnly && inversions % 2) continue;
            for (const sign of signs(4)) {
                const p = order.map((axis, i) => family[axis] * sign[i]);
                points.set(p.join(','), p);
            }
        }
    }
    return [...points.values()];
}

const definitions = {
    tesseract: { points: () => signs(4), sides: 4, cells: 8 },
    '5-cell': {
        points: () => [
            [1, 1, 1, 1 / Math.sqrt(5)],
            [1, -1, -1, 1 / Math.sqrt(5)],
            [-1, 1, -1, 1 / Math.sqrt(5)],
            [-1, -1, 1, 1 / Math.sqrt(5)],
            [0, 0, 0, -4 / Math.sqrt(5)],
        ],
        sides: 3,
        cells: 5,
    },
    '16-cell': {
        points: () => axes.flatMap((a) => [-1, 1].map((s) => axes.map((i) => (i === a ? s : 0)))),
        sides: 3,
        cells: 16,
    },
    '120-cell': { points: chambers, sides: 5, cells: 120 },
};

const distance2 = (a, b) => a.reduce((sum, x, i) => sum + (x - b[i]) ** 2, 0);

// In these four regular polytopes, nearest neighbours are joined by edges.
// Their shortest cycles are exactly the polygonal faces.
export function makeShape(id) {
    const { points, sides, cells } = definitions[id];
    const vertices = points().map(unit);
    const edge2 = Math.min(...vertices.slice(1).map((p) => distance2(p, vertices[0])));
    const edges = [],
        neighbours = vertices.map(() => []),
        faces = [];
    for (let a = 0; a < vertices.length; a++) {
        for (let b = a + 1; b < vertices.length; b++) {
            if (Math.abs(distance2(vertices[a], vertices[b]) - edge2) > 1e-6) continue;
            edges.push([a, b]);
            neighbours[a].push(b);
            neighbours[b].push(a);
        }
    }
    function walk(path) {
        const first = path[0],
            last = path[path.length - 1];
        if (path.length === sides) {
            if (path[1] < last && neighbours[last].includes(first)) faces.push(path);
            return;
        }
        for (const n of neighbours[last]) if (n > first && !path.includes(n)) walk([...path, n]);
    }
    vertices.forEach((_, i) => walk([i]));
    const support = vertices.map((p) => (id === '16-cell' ? p.reduce((a, b) => a + b, 0) : p[3]));
    const max = Math.max(...support);
    const cell = new Set();
    support.forEach((v, i) => {
        if (max - v < 1e-6) cell.add(i);
    });
    const cellEdges = edges.filter((edge) => edge.every((i) => cell.has(i)));
    const cellFaces = faces.filter((face) => face.every((i) => cell.has(i)));
    return { vertices, edges, faces, cells, cell, cellEdges, cellFaces };
}

export function rotate4([x, y, z, w], angle) {
    const c = Math.cos(angle),
        s = Math.sin(angle);
    return [x * c - w * s, y, z, x * s + w * c];
}

// Intersect each polygon with the constant-w hyperplane. Preserve polygon edges
// when the plane contains a face and weld shared endpoints at exact vertex hits.
export function section(vertices, faces, level) {
    const points = [],
        index = new Map(),
        segments = new Map();
    function point(p) {
        const key = p
            .slice(0, 3)
            .map((x) => Math.round(x * 1e8))
            .join(',');
        if (!index.has(key)) {
            index.set(key, points.length);
            points.push(p.slice(0, 3));
        }
        return index.get(key);
    }
    function line(a, b) {
        if (a !== b) segments.set(a < b ? a + ',' + b : b + ',' + a, [a, b]);
    }
    for (const face of faces) {
        const hits = new Set();
        for (let i = 0; i < face.length; i++) {
            const a = vertices[face[i]],
                b = vertices[face[(i + 1) % face.length]];
            const da = a[3] - level,
                db = b[3] - level;
            if (Math.abs(da) < 1e-9) {
                hits.add(point(a));
                if (Math.abs(db) < 1e-9) line(point(a), point(b));
            } else if (Math.abs(db) >= 1e-9 && da < 0 !== db < 0) {
                hits.add(point(a.map((x, j) => x + ((b[j] - x) * da) / (da - db))));
            }
        }
        if (hits.size === 2) line(...hits);
    }
    return { points, edges: [...segments.values()] };
}
