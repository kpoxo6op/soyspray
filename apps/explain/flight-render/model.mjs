import { exhibits, cardSeconds } from '../app/four-d/story.js';
import { makeShape } from '../app/four-d/geometry.js';
console.log(
  JSON.stringify({
    cardSeconds,
    shapes: exhibits.map((e) => {
      const m = makeShape(e.id);
      return { ...e, vertices: m.vertices, edges: m.edges, faces: m.faces, cell: [...m.cell], cellFaces: m.cellFaces };
    }),
  }),
);
