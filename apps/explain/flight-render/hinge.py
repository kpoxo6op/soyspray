"""Rotate one boundary cell about its shared face in the two perpendicular 4D directions."""

from pathlib import Path

import moderngl as gl
import numpy as np
from navigation import Navigator

HERE = Path(__file__).resolve().parent


def unit(v):
    return v / np.linalg.norm(v)


def smooth(a, b, t):
    x = np.clip((t - a) / (b - a), 0, 1)
    return x * x * (3 - 2 * x)


def hinged_pair(shape):
    pts = np.array(shape["vertices"])
    a = np.array(shape["cell"])
    face = np.array(shape["cellFaces"][0])
    mid = pts[face].mean(axis=0)
    outward = unit(pts[a].mean(axis=0))
    radial = unit(mid)
    other = 2 * (outward @ radial) * radial - outward
    heights = pts @ other
    b = np.flatnonzero(heights > heights.max() - 1e-7)
    assert len(a) == len(b) and set(a) & set(b) == set(face)
    p = pts - mid
    u = unit(p[face[0]])
    v = unit(p[face[1]] - u * (p[face[1]] @ u))
    z = unit(p[a].mean(axis=0))
    w = outward * np.sign(p[b].mean(axis=0) @ outward)
    coords = p @ np.stack([u, v, z, w]).T
    angle = np.arctan2(coords[b, 3].mean(), coords[b, 2].mean())
    assert 0 < angle < np.pi
    ids = set(a) | set(b)
    edges = [(i, j) for i, j in shape["edges"] if (i in a and j in a) or (i in b and j in b)]
    groups = np.array([2 if i in face and j in face else int(i in b and j in b) for i, j in edges])
    scale = np.max(np.linalg.norm(coords[list(ids)], axis=1))

    def rotated(amount):
        q = coords.copy()
        c, s = np.cos(amount * (np.pi - angle)), np.sin(amount * (np.pi - angle))
        q[b, 2], q[b, 3] = c * coords[b, 2] - s * coords[b, 3], s * coords[b, 2] + c * coords[b, 3]
        return q

    def project(amount):
        q = rotated(amount)
        # A fixed oblique projection makes displacement along w visible in depth.
        return (
            np.stack([-q[:, 2], q[:, 1] + 0.65 * q[:, 3], q[:, 0] + 1.05 * q[:, 3]], axis=1) / scale
        )

    basis = np.stack([u, v, z, w])
    # Far corner of the moving room; pick the frontmost among equally far vertices.
    far = b[np.isclose(coords[b, 3], coords[b, 3].max())]
    tracked = far[np.argmax(project(0)[far, 2])]

    def tracked_point(amount):
        return mid + rotated(amount)[tracked] @ basis

    def lift_camera(pos):
        # Choose the stationary cell's hyperplane (local w=0).
        return mid + np.array([pos[2], pos[1], -pos[0], 0]) * scale @ basis

    return project, np.array(edges), groups, face, tracked, tracked_point, lift_camera


def setup_hinge(ctx, shape, size, tube, backdrop):
    project, edges, groups, face, tracked, tracked_point, lift_camera = hinged_pair(shape)
    vertex = (HERE / "struts.vert").read_text()
    rails = ctx.program(vertex_shader=vertex, fragment_shader=(HERE / "hinge.frag").read_text())
    instance = ctx.buffer(reserve=len(edges) * 8 * 4)
    vao = ctx.vertex_array(
        rails,
        [
            (ctx.buffer(tube()), "3f", "local"),
            (instance, "3f 3f 1f 1f /i", "endA", "endB", "radius", "family"),
        ],
    )
    back = ctx.program(
        vertex_shader="""#version 330
in vec2 xy;out vec2 uv;
void main(){uv=xy;gl_Position=vec4(xy,0.,1.);}""",
        fragment_shader="""#version 330
in vec2 uv;out vec4 pixel;uniform float fade,clock;uniform sampler2D chamber;
void main(){
  float halo=exp(-2.2*dot(uv*vec2(1.,.85),uv*vec2(1.,.85)));
  vec3 light=mix(vec3(.014,.018,.032),vec3(.073,.109,.131),halo);
  light+=.028*vec3(.65,.40,.28)*exp(-4.*length(uv-vec2(.38+.18*sin(clock*.2),.25)));
  vec3 reflection=texture(chamber,uv*(.38-.035*sin(clock*.1))+.5+vec2(.05*sin(clock*.12),.035*cos(clock*.11))).rgb;
  pixel=vec4((light*.45+reflection*.22)*fade,1.);
}""",
    )
    texture = ctx.texture(backdrop.size, 3, backdrop.tobytes())
    texture.filter = (gl.LINEAR, gl.LINEAR)
    quad = ctx.vertex_array(
        back, [(ctx.buffer(np.float32([[-1, -1], [3, -1], [-1, 3]])), "2f", "xy")]
    )
    glass = ctx.program(
        vertex_shader="""#version 330
in vec3 pt;uniform vec3 eye;uniform mat3 camera;uniform vec2 resolution;uniform float focal;
void main(){vec3 p=transpose(camera)*(pt-eye);
gl_Position=vec4(p.x*focal*resolution.y/resolution.x,p.y*focal,-1.001*p.z-.02,-p.z);}""",
        fragment_shader="""#version 330
out vec4 pixel;uniform float fade;
void main(){pixel=vec4(vec3(1.,.59,.07)*fade,.31);}""",
    )
    panel = ctx.vertex_array(glass, [(ctx.buffer(np.float32(project(0)[face])), "3f", "pt")])

    # The reveal starts close to the golden face, tracks sideways to reveal both
    # solids, then returns through the opening. The film clock never slows down.
    # Camera and object are independently timed. The fixed camera at x=0 is
    # exactly in the shared polygon's plane; while held there its projection is a line.
    def move(a, b, lo, hi, t):
        f = smooth(lo, hi, t)
        return (1 - f) * np.array(a) + f * np.array(b)

    def camera_pose(seconds):
        front = [1.58, 0.66, 2.72]
        side = [0, 0.47, 2.84]
        if seconds < 4:
            return move([1.00, 0.35, 1.57], front, 0, 4, seconds)
        if seconds < 16:
            return np.array(front)
        if seconds < 20:
            return move(front, side, 16, 20, seconds)
        if seconds < 23.3:
            return np.array(side)
        return move(side, front, 23.3, 26.6, seconds)

    points = np.array(shape["vertices"])
    bounds = [
        *points[np.unique(edges)],
        *[lift_camera(camera_pose(t)) for t in np.linspace(0, 34, 50)],
        *[tracked_point(t) for t in np.linspace(0, 1, 30)],
    ]
    # Only the stationary room belongs to the fixed outline on the map.
    nav = Navigator(points, edges[groups != 1], bounds, "Teal corner")
    for shader in (rails, glass):
        shader["resolution"].value = size
        shader["focal"].value = 3.02

    def draw(t, fade):
        seconds = t * 34
        amount = smooth(7, 13, seconds) * (1 - smooth(26.8, 31.5, seconds))
        world = project(amount)
        ab = world[edges]
        radii = np.where(groups == 2, 0.021, 0.014)
        instance.write(np.float32(np.column_stack([ab[:, 0], ab[:, 1], radii, groups])).tobytes())
        pos = camera_pose(seconds)
        aim = np.array([0, 0.055, 0])
        axis = unit(pos - aim)
        right = unit(np.cross([0, 1, 0], axis))
        cam = np.float32([right, np.cross(axis, right), axis])
        for shader in (rails, glass):
            shader["eye"].value = tuple(pos)
            shader["camera"].write(cam.tobytes())
            shader["fade"].value = float(fade)
        back["fade"].value = float(fade)
        back["clock"].value = float(t * 20)
        ctx.disable(gl.DEPTH_TEST)
        texture.use(0)
        quad.render()
        ctx.enable(gl.DEPTH_TEST)
        rails["clock"].value = float(t * 34)
        vao.render(instances=len(edges))
        ctx.enable(gl.BLEND)
        ctx.blend_func = gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA
        panel.render(mode=gl.TRIANGLE_FAN)
        ctx.disable(gl.BLEND)
        view = cam @ (world[tracked] - pos)
        screen = np.array(size) / 2 + view[:2] * [1, -1] * 3.02 * size[1] / (-2 * view[2])
        eye4 = lift_camera(pos)
        return nav, eye4, unit(lift_camera(pos - axis) - eye4), tracked_point(amount), screen

    return draw
