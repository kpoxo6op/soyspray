"""Visit three incident geometric features using their original vertex identities."""

from dataclasses import dataclass
from pathlib import Path

import moderngl as gl
import numpy as np
from hinge import smooth, unit
from navigation import Navigator

HERE = Path(__file__).resolve().parent
# A fixed oblique projection. Its inverse on a plane of constant W is exact.
W_SKEW = np.array([0.62, 0.71, -0.53])
SECONDS = 30
CUES = {
    "120-cell": [
        "Three pentagons meet along this gold edge.",
        "Follow the seam to its end. Four edges meet here.",
        "Turn the corner to see a pentagon in the next room.",
    ],
    "tesseract": [
        "This gold square belongs to the first cube.",
        "Ride the gold bridge. Only W changes along this edge.",
        "The matching square is on the other cube.",
    ],
    "5-cell": [
        "Look across the gold triangle at three of the five corners.",
        "The fifth corner connects to all four others.",
        "Swing behind it. Two spokes form sides of this triangle.",
    ],
    "16-cell": [
        "Six edges leave this pole. Follow one toward the middle.",
        "Three middle corners form this gold equatorial triangle.",
        "Dive from the triangle to the opposite pole. Watch W drop.",
    ],
}


@dataclass
class Stop:
    edges: list
    center: np.ndarray
    normal: np.ndarray


def itinerary(shape):
    pts = np.array(shape["vertices"])
    projected = pts[:, :3] + pts[:, 3, None] * W_SKEW
    edges = shape["edges"]
    cell = set(shape["cell"])
    face = shape["cellFaces"][0]

    def loop(f):
        return [(f[k - 1], v) for k, v in enumerate(f)]

    def star(v):
        return [e for e in edges if v in e]

    def stop(es, ids, face_hint):
        f = projected[face_hint]
        normal = unit(np.cross(f[1] - f[0], f[2] - f[0]))
        return Stop(es, pts[ids].mean(axis=0), normal)

    a = face[0]
    exit_edge = next(e for e in star(a) if not set(e) <= cell)
    b = next(v for v in exit_edge if v != a)
    if shape["id"] == "120-cell":
        others = [f for f in shape["faces"] if a in f and b in f]

        def openness(f):
            singular = np.linalg.svd(projected[f] - projected[f].mean(axis=0), compute_uv=False)
            return singular[1] / singular[0]

        other = max(others, key=openness)
        return [
            stop([[a, face[1]]], [a, face[1]], face),
            stop(star(a), [a], face),
            stop(loop(other), other, other),
        ]
    if shape["id"] == "tesseract":
        inner = [
            next(i for i, p in enumerate(pts) if np.allclose(p[:3], pts[v, :3]) and i != v)
            for v in face
        ]
        return [
            stop(loop(face), face, face),
            stop([exit_edge], [a], face),
            stop(loop(inner), inner, inner),
        ]
    if shape["id"] == "5-cell":
        others = [f for f in shape["faces"] if a in f and b in f]

        def openness(f):
            singular = np.linalg.svd(projected[f] - projected[f].mean(axis=0), compute_uv=False)
            return singular[1] / singular[0]

        other = max(others, key=openness)
        return [
            stop(loop(face), face, face),
            stop(star(b), [b], other),
            stop(loop(other), other, other),
        ]
    north = int(np.argmax(pts[:, 3]))
    south = int(np.argmin(pts[:, 3]))
    middle = next(f for f in shape["faces"] if np.all(pts[f, 3] == 0))
    return [
        stop(star(north), [north], middle),
        stop(loop(middle), middle, middle),
        stop(star(south), [south], middle),
    ]


def setup_excursion(ctx, shape, size, tube, backdrop):
    points = np.array(shape["vertices"])
    stops = itinerary(shape)
    # The tesseract visits the two endpoints of one W-bridge before framing the far square.
    centers = np.stack([s.center for s in stops])
    length = np.linalg.norm(points[shape["edges"][0][0]] - points[shape["edges"][0][1]])

    def project(p):
        return (p[..., :3] + p[..., 3, None] * W_SKEW) / length

    world = project(points)
    edges = np.array(
        [
            e
            for e in shape["edges"]
            if np.linalg.norm(points[e][:, None, :] - centers, axis=2).min() < 1.85 * length
        ]
    )
    edge_keys = [tuple(sorted(e)) for e in edges]
    memberships = []
    for stop in stops:
        selected = {tuple(sorted(e)) for e in stop.edges}
        memberships.append([key in selected for key in edge_keys])
    memberships = np.array(memberships)
    shader = ctx.program(
        vertex_shader=(HERE / "struts.vert").read_text(),
        fragment_shader=(HERE / "landmarks.frag").read_text(),
    )
    buf = ctx.buffer(reserve=len(edges) * 8 * 4)
    vao = ctx.vertex_array(
        shader,
        [
            (ctx.buffer(tube()), "3f", "local"),
            (buf, "3f 3f 1f 1f /i", "endA", "endB", "radius", "family"),
        ],
    )
    background = ctx.program(
        vertex_shader="""#version 330
in vec2 xy;out vec2 uv;void main(){uv=xy;gl_Position=vec4(xy,0.,1.);}""",
        fragment_shader=(HERE / "landmark-back.frag").read_text(),
    )
    chamber = ctx.texture(backdrop.size, 3, backdrop.tobytes())
    chamber.filter = gl.LINEAR, gl.LINEAR
    quad = ctx.vertex_array(
        background, [(ctx.buffer(np.float32([[-1, -1], [3, -1], [-1, 3]])), "2f", "xy")]
    )
    glass = ctx.program(
        vertex_shader="""#version 330
in vec3 pt;uniform vec3 eye;uniform mat3 cam;uniform float aspect;
void main(){vec3 p=transpose(cam)*(pt-eye);gl_Position=vec4(1.70*p.x/aspect,1.70*p.y,-1.001*p.z-.018,-p.z);}""",
        fragment_shader="""#version 330
out vec4 pixel;uniform float alpha,fade;uniform vec3 hue;
void main(){pixel=vec4(hue*fade,alpha);}""",
    )
    panels = []
    for i, stop in enumerate(stops):
        faces = []
        if shape["id"] == "120-cell" and i == 0:
            seam = stop.edges[0]
            shared = [f for f in shape["faces"] if all(v in f for v in seam)]
            faces = zip(
                shared, [(0.15, 0.80, 0.74), (0.50, 0.64, 1.0), (0.95, 0.57, 0.17)], strict=True
            )
        elif len(stop.edges) >= 3 and len(np.unique(stop.edges)) == len(stop.edges):
            faces = [([a for a, _ in stop.edges], (0.95, 0.51, 0.10))]
        for face, hue in faces:
            panel = ctx.vertex_array(glass, [(ctx.buffer(np.float32(world[face])), "3f", "pt")])
            panels.append((i, hue, panel))
    shader["resolution"].value = size
    shader["focal"].value = 1.70
    # View each face near its normal. Keep consecutive stops on the same side;
    # displace the eye sideways between them for clear near/far parallax.
    views = []
    for i, s in enumerate(stops):
        n = s.normal.copy()
        if i == 0 and n[2] < 0 or i and n @ views[-1] < 0:
            n = -n
        r = unit(np.cross([0, 1, 0] if abs(n[1]) < 0.9 else [1, 0, 0], n))
        tilt = [-0.42, 0.55, -0.29][i]
        views.append(unit(n + r * tilt))
    positions, aim_offsets = [], []
    for i, (s, d) in enumerate(zip(stops, views, strict=True)):
        vertices = world[np.unique(s.edges)]
        center = project(s.center)
        rays = vertices - center
        rays = rays[np.linalg.norm(rays, axis=1) > 0.0001]
        vertex_junction = len(rays) < len(vertices) and len(s.edges) > 1
        seam_junction = shape["id"] == "120-cell" and i == 0
        if seam_junction:
            seam = s.edges[0]
            fan = [f for f in shape["faces"] if all(v in f for v in seam)]
            vertices = world[np.unique(fan)]
            rays = np.array([world[f].mean(axis=0) - center for f in fan])
        if vertex_junction or seam_junction:
            # Choose a sightline that separates incident edges at a vertex.
            candidates = []
            for azimuth in np.linspace(0, 2 * np.pi, 22, endpoint=False):
                for y in (-0.68, -0.25, 0.22, 0.66):
                    direction = unit(np.array([np.cos(azimuth), y, np.sin(azimuth)]))
                    if direction @ d < 0.12:
                        continue
                    offsets = rays - (rays @ direction)[:, None] * direction
                    lengths = np.linalg.norm(offsets, axis=1)
                    if lengths.min() < 0.08:
                        continue
                    dots = (offsets / lengths[:, None]) @ (offsets / lengths[:, None]).T
                    np.fill_diagonal(dots, -1)
                    score = (1 - dots.max()) + 0.25 * lengths.min() + 0.06 * (direction @ d)
                    if seam_junction:
                        edge_dir = unit(world[seam[1]] - world[seam[0]])
                        score -= 0.7 * abs(abs(direction @ edge_dir) - 0.58)
                    candidates.append((score, direction))
            if candidates:
                d = max(candidates, key=lambda item: item[0])[1]
            views[i] = d
        aim_offset = (vertices.mean(axis=0) - center) * 0.68
        aim_offsets.append(aim_offset)
        aim = center + aim_offset
        r = unit(np.cross([0, 1, 0], d))
        up = unit(np.cross(d, r))
        delta = vertices - aim
        depth = delta @ d
        distance = max(
            0.86,
            np.max(depth + 0.80),
            np.max(depth + abs(delta @ r) * 1.70 / (1.777 * 0.70)),
            np.max(depth + abs(delta @ up) * 1.70 / 0.65),
        )
        positions.append(aim + d * distance)

    def pose(t):
        # 3.5-second rests; the two flights take 6.5 seconds each.
        f = smooth(5, 11.5, t)
        g = smooth(16, 22.5, t)
        weights = np.array([1 - f, f - g, g])
        focus = weights @ centers
        target = project(focus)
        if shape["id"] == "tesseract" and t >= 16:
            # First ride strictly along the 4D bridge; only then pan to the face centre.
            a = centers[1]
            b = a.copy()
            b[3] *= -1
            focus = (1 - smooth(16, 21, t)) * a + smooth(16, 21, t) * b
            focus = focus + (centers[2] - b) * smooth(21, 24, t)
            target = project(focus)
        if shape["id"] == "16-cell":
            # Take actual pole-to-equator edges, then look across the face.
            rim = [points[v] for v, _ in stops[1].edges]
            itinerary = [centers[0], rim[0], centers[1], rim[1], centers[2]]
            focus = centers[0].copy()
            for j, (lo, hi) in enumerate([(5, 9.5), (9.5, 11.5), (16, 18), (18, 22.5)]):
                focus += smooth(lo, hi, t) * (itinerary[j + 1] - itinerary[j])
            target = project(focus)
        eye = weights @ np.array(positions)
        right = unit(np.cross([0, 1, 0], views[0]))
        eye += right * 0.85 * (1 - smooth(0, 2.75, t))
        eye += right * (0.60 * np.sin(np.pi * f) - 0.55 * np.sin(np.pi * g))
        eye -= right * 0.56 * smooth(26, 30, t)
        back = unit(eye - (target + weights @ np.array(aim_offsets)))
        r = unit(np.cross([0, 1, 0], back))
        cam = np.float32([r, np.cross(back, r), back])
        eye4 = np.r_[eye * length - W_SKEW * focus[3], focus[3]]
        return weights, target, eye, cam, eye4, focus

    map_edges = np.unique(np.sort(np.vstack([s.edges for s in stops]), axis=1), axis=0)
    bounds = list(points[np.unique(map_edges)])
    for t in np.linspace(0, 30, 61):
        bounds.extend(pose(t)[-2:])
    nav = Navigator(points, map_edges, bounds, "Landmark")

    def draw(t, fade):
        weights, target, eye, cam, eye4, focus = pose(t)
        lit = weights @ memberships
        ab = world[edges]
        buf.write(
            np.float32(np.column_stack([ab[:, 0], ab[:, 1], 0.010 + 0.014 * lit, lit])).tobytes()
        )
        shader["eye"].value = tuple(eye)
        shader["camera"].write(cam.tobytes())
        shader["fade"].value = fade
        shader["time"].value = t
        ctx.clear(0.014 * fade, 0.028 * fade, 0.040 * fade, 1, depth=1)
        ctx.disable(gl.DEPTH_TEST)
        background["viewDir"].value = tuple(-cam[2])
        background["fade"].value = fade
        chamber.use(0)
        quad.render()
        ctx.enable(gl.DEPTH_TEST)
        vao.render(instances=len(edges))
        glass["eye"].value = tuple(eye)
        glass["cam"].write(cam.tobytes())
        glass["aspect"].value = size[0] / size[1]
        glass["fade"].value = fade
        ctx.enable(gl.BLEND)
        ctx.blend_func = gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA
        for i, hue, panel in panels:
            if weights[i] > 0.01:
                glass["hue"].value = hue
                glass["alpha"].value = float(0.23 * weights[i])
                panel.render(mode=gl.TRIANGLE_FAN)
        ctx.disable(gl.BLEND)
        # Project the tracked point with the very same camera as the struts.
        view = cam @ (target - eye)
        screen = np.array(size) / 2 + view[:2] * [1, -1] * 1.70 * size[1] / (-2 * view[2])
        return nav, eye4, np.r_[-cam[2], 0], focus, screen

    return draw
