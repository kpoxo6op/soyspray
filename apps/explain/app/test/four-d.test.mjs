import test from 'node:test';
import assert from 'node:assert/strict';
import { makeShape, section, rotate4 } from '../four-d/geometry.js';

test('each regular polytope has its complete boundary and selected solid', () => {
    for (const [id, counts] of [
        ['tesseract', [16, 32, 24, 8, 8, 12, 6]],
        ['5-cell', [5, 10, 10, 5, 4, 6, 4]],
        ['16-cell', [8, 24, 32, 16, 4, 6, 4]],
        ['120-cell', [600, 1200, 720, 120, 20, 30, 12]],
    ]) {
        const m = makeShape(id);
        assert.deepEqual(
            [
                m.vertices.length,
                m.edges.length,
                m.faces.length,
                m.cells,
                m.cell.size,
                m.cellEdges.length,
                m.cellFaces.length,
            ],
            counts,
            id,
        );
        const rotated = m.vertices.map((p) => rotate4(p, 1.24));
        for (const [a, b] of m.edges) {
            const length = (vertices) => Math.hypot(...vertices[a].map((x, j) => x - vertices[b][j]));
            assert.ok(Math.abs(length(m.vertices) - length(rotated)) < 1e-9);
        }
    }
});

test('a slice includes complete coplanar faces and handles a point at the tip', () => {
    const cut = (shape, level) => {
        const m = makeShape(shape),
            s = section(m.vertices, m.faces, level);
        return [s.points.length, s.edges.length];
    };
    for (const w of [-0.5, 0, 0.5]) assert.deepEqual(cut('tesseract', w), [8, 12]);
    assert.deepEqual(cut('16-cell', 0), [6, 12]);
    assert.deepEqual(cut('16-cell', 1), [1, 0]);
    assert.deepEqual(cut('tesseract', 0.51), [0, 0]);
});
