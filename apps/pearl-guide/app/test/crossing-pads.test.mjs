import { test } from 'node:test';
import assert from 'node:assert/strict';
import { Box3, Raycaster, Texture, TextureLoader, Vector3 } from 'three';
import { crossing } from '../src/soldering/crossing.js';

test('each post joint sits on a metal land around one continuous plated hole', (t) => {
  // Only the image download needs a browser. Exercise the same meshes used by the live and filmed lessons.
  t.mock.method(TextureLoader.prototype, 'load', () => new Texture());
  const post = crossing().work;
  const pcb = post.g.children[0];
  pcb.removeFromParent();
  pcb.updateMatrixWorld(true);
  const cast = new Raycaster();
  function surface(origin, direction, object = pcb) {
    cast.set(origin, direction);
    return cast.intersectObject(object).find(hit => {
      const material = hit.object.material;
      return (Array.isArray(material) ? material[hit.face.materialIndex] : material).visible;
    });
  }
  for (const [index, joints] of post.joints.entries()) {
    const part = post.parts[index];
    part.removeFromParent();
    part.updateMatrixWorld(true);
    for (const joint of joints) {
      joint.removeFromParent();
      const bounds = new Box3().setFromObject(joint, true);
      const { x, y } = bounds.getCenter(new Vector3());
      const radius = (bounds.max.x - bounds.min.x) / 2;
      const wall = surface(new Vector3(x, y, 0), new Vector3(1, 0, 0));
      assert.ok(wall && !wall.object.material.map && wall.distance < radius, 'plated wall inside the solder footprint');
      for (const sign of [-1, 1]) {
        const normal = new Vector3(0, 0, -sign);
        assert.equal(surface(new Vector3(x, y, sign * 3), normal), undefined, 'open bore through both faces');
        const faceZ = sign * Math.abs(bounds.max.z);
        const leadEdges = [-1, 1].map(side => {
          const hit = surface(new Vector3(x + side, y, faceZ), new Vector3(-side, 0, 0), part);
          assert.ok(hit && hit.distance < 1, 'component lead crosses the drill at this face');
          return hit.point.x;
        });
        assert.ok(Math.abs((leadEdges[0] + leadEdges[1]) / 2 - x) < 0.02, 'lead centred in drill');
        for (let i = 0; i < 8; i++) {
          const a = Math.PI * i / 4;
          const point = new Vector3(x + (radius + 0.04) * Math.cos(a), y + (radius + 0.04) * Math.sin(a), sign * 3);
          const land = surface(point, normal);
          assert.ok(land && !land.object.material.map, `metal around joint at (${x}, ${y}), face ${sign}, sample ${i}`);
          assert.ok(Math.abs(land.point.z - faceZ) < 1e-5, 'joint base meets the board face');
        }
      }
    }
  }
});
