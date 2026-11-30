"""Render the gallery master with EGL, ModernGL, numpy, scipy, Pillow and FFmpeg."""

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

import moderngl as gl
import numpy as np
from captions import script
from hinge import setup_hinge
from landmarks import SECONDS, setup_excursion
from navigation import Navigator
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from scipy.interpolate import CubicSpline
from timing import flight_pose

HERE = Path(__file__).resolve().parent
FPS = 60
VERTEX = """#version 330
in vec2 xy;
void main(){gl_Position=vec4(xy,0.,1.);}
"""


def unit(v):
    return v / np.linalg.norm(v)


def smooth(a, b, t):
    x = np.clip((t - a) / (b - a), 0, 1)
    return x * x * (3 - 2 * x)


# Coordinates use the cell's circumradius as one unit. +Z faces the entry window.
# The camera and its target follow different curves: the lateral baseline produces
# parallax even when the camera is looking straight down a corridor.
TIMES = [0, 0.16, 0.35, 0.52, 0.70, 0.86, 1]
PATHS = {
    "120-cell": (
        [
            [0.94, 0.4, 3.1],
            [0.46, 0.17, 2.05],
            [0.035, 0.025, 1.13],
            [-0.04, 0.03, 0.63],
            [-0.18, 0.14, 0.33],
            [0.05, 0.12, 0.04],
            [0.31, -0.045, -0.32],
        ],
        [
            [0.01, 0, 0.17],
            [0.015, 0.015, 0.06],
            [-0.02, 0.04, -0.27],
            [-0.16, 0.12, -0.27],
            [0.04, 0.10, -0.3],
            [0.25, -0.02, -0.42],
            [0.54, -0.13, -0.68],
        ],
        [0, -3, -4, 1, 7, 2, -5],
        [0.61, 0.94, 0.83],
        [0.72, 0.48, 0.90],
    ),
    "tesseract": (
        [
            [1.13, 0.78, 2.75],
            [0.72, 0.32, 1.78],
            [0.24, 0.13, 0.93],
            [0.09, 0.055, 0.42],
            [0.01, -0.02, 0.02],
            [-0.13, -0.09, -0.22],
            [-0.28, 0.04, -0.63],
        ],
        [
            [0, 0, 0.08],
            [0, 0, 0.03],
            [-0.03, 0, -0.15],
            [-0.01, -0.02, -0.25],
            [-0.16, -0.07, -0.39],
            [-0.34, 0.03, -0.48],
            [-0.48, 0.22, -0.84],
        ],
        [0, -3, -1, 5, 9, 4, -4],
        [0.31, 0.83, 0.95],
        [0.92, 0.56, 0.26],
    ),
    "5-cell": (
        [
            [0.94, 0.47, 2.85],
            [0.51, 0.21, 1.70],
            [0.11, 0.04, 0.89],
            [-0.03, 0.06, 0.43],
            [-0.15, 0.12, 0.13],
            [-0.18, 0.14, -0.06],
            [-0.03, 0.02, -0.34],
        ],
        [
            [0, 0, 0.08],
            [0, 0, 0.01],
            [-0.02, 0.02, -0.1],
            [0, 0.01, -0.10],
            [0.03, -0.02, -0.10],
            [0.09, -0.10, -0.27],
            [0.18, -0.13, -0.59],
        ],
        [-3, -5, -3, 3, 8, 11, 5],
        [0.93, 0.56, 0.33],
        [0.70, 0.43, 0.86],
    ),
    "16-cell": (
        [
            [-0.96, 0.3, 2.8],
            [-0.56, 0.19, 1.8],
            [-0.19, 0.08, 0.99],
            [-0.03, 0.03, 0.54],
            [0.13, -0.03, 0.24],
            [0.16, 0.035, -0.04],
            [0.04, 0.18, -0.40],
        ],
        [
            [0, 0, 0.04],
            [0, 0, 0.04],
            [0.05, -0.03, -0.1],
            [0.11, -0.03, -0.21],
            [0.19, 0.05, -0.34],
            [0.11, 0.19, -0.45],
            [-0.15, 0.38, -0.69],
        ],
        [1, 4, 5, 0, -6, -9, -3],
        [0.58, 0.58, 0.98],
        [0.33, 0.92, 0.77],
    ),
}


def projection(shape):
    pts = np.array(shape["vertices"])
    cell = np.array(shape["cell"])
    axis4 = unit(pts[cell].mean(axis=0))
    # An orthonormal 3-space perpendicular to the cell normal.
    _, _, basis = np.linalg.svd(axis4[None, :], full_matrices=True)
    w = pts @ axis4
    eye4 = (
        w.max()
        + {"120-cell": 0.17, "tesseract": 0.37, "5-cell": 0.37, "16-cell": 0.54}[shape["id"]]
    )
    projected = (pts @ basis[1:].T) * (eye4 / (eye4 - w))[:, None]
    projected -= projected[cell].mean(axis=0)
    projected /= np.linalg.norm(projected[cell[0]])
    face = shape["cellFaces"][0]
    front = unit(projected[face].mean(axis=0))
    top = (
        projected[face[:2]].mean(axis=0)
        if shape["id"] in ("tesseract", "16-cell")
        else projected[face[0]]
    )
    up = unit(top - projected[face].mean(axis=0))
    right = unit(np.cross(up, front))
    projected = projected @ np.stack([right, up, front]).T
    planes = []
    for face in shape["cellFaces"]:
        center = projected[face].mean(axis=0)
        norm = unit(center)
        planes.append([*norm, np.dot(center, norm)])
    instances = []
    for a, b in shape["edges"]:
        outer = a in cell and b in cell
        # The smoked entrance chamber occludes the far side of the 120-cell.
        if shape["id"] == "120-cell" and min(w[a], w[b]) < 0.78:
            continue
        length = np.linalg.norm(projected[a] - projected[b])
        group = 0
        if shape["id"] == "tesseract":
            group = int((a in cell) != (b in cell))
        elif shape["id"] == "5-cell":
            group = int(not outer)
        elif shape["id"] == "16-cell":
            group = int(pts[a, 3] == 0 and pts[b, 3] == 0)
        elif not outer:
            group = int(w[a] > 0.6 and w[b] > 0.6)
        radius = length * (0.023 if outer else 0.012)
        if a in shape["cellFaces"][0] and b in shape["cellFaces"][0]:
            group += 2
        if shape["id"] == "tesseract" and b in cell and a not in cell:
            a, b = b, a  # The light travels from the outer cube toward the inner one.
        instances.append([*projected[a], *projected[b], radius, group])
    # The POV starts in the chosen cell's hyperplane. Its 4D centre and three
    # independent directions give a unique lift for every 3D camera position.
    affine = np.linalg.lstsq(
        np.column_stack((projected[cell], np.ones(len(cell)))), pts[cell], rcond=None
    )[0]
    return np.float32(planes), np.float32(instances), affine


def tube():
    triangles = []
    for i in range(12):
        first, second = 2 * np.pi * np.array([i, i + 1]) / 12
        a, b = (np.cos(first), np.sin(first)), (np.cos(second), np.sin(second))
        triangles.extend([(*a, 0), (*b, 0), (*b, 1), (*a, 0), (*b, 1), (*a, 1)])
    return np.float32(triangles)


def setup(ctx, shape, size):
    planes, edges, affine = projection(shape)
    wall = ctx.program(vertex_shader=VERTEX, fragment_shader=(HERE / "mirrors.frag").read_text())
    quad = ctx.vertex_array(
        wall, [(ctx.buffer(np.float32([[-1, -1], [3, -1], [-1, 3]])), "2f", "xy")]
    )
    rails = ctx.program(
        vertex_shader=(HERE / "struts.vert").read_text(),
        fragment_shader=(HERE / "struts.frag").read_text(),
    )
    ribs = ctx.vertex_array(
        rails,
        [
            (ctx.buffer(tube()), "3f", "local"),
            (ctx.buffer(edges), "3f 3f 1f 1f /i", "endA", "endB", "radius", "family"),
        ],
    )
    wall["faceCount"].value = len(planes)
    wall["planes"].write(np.pad(planes, ((0, 12 - len(planes)), (0, 0))).tobytes())
    positions, aims, banks, tint, accent = PATHS[shape["id"]]
    splines = [CubicSpline(TIMES, values, bc_type="natural") for values in (positions, aims, banks)]
    for p in [wall, rails]:
        p["resolution"].value = size
        p["tint"].value = tint
        p["accent"].value = accent
        p["focal"].value = 1.73  # 60 degree vertical field of view
    beacon = None
    if shape["id"] == "5-cell":
        # The four tetrahedral base corners surround the projected fifth vertex at the origin.
        glow = ctx.program(vertex_shader=VERTEX, fragment_shader=(HERE / "beacon.frag").read_text())
        beacon = ctx.vertex_array(
            glow, [(ctx.buffer(np.float32([[-1, -1], [3, -1], [-1, 3]])), "2f", "xy")]
        )

    cell = set(shape["cell"])
    map_edges = [e for e in shape["edges"] if all(v in cell for v in e)]
    points = np.array(shape["vertices"])
    gate = points[shape["cellFaces"][0]].mean(axis=0)
    path = splines[0](np.linspace(0, 1, 100))
    bounds = np.vstack([points[list(cell)], np.column_stack([path, np.ones(len(path))]) @ affine])
    nav = Navigator(points, map_edges, bounds, "Doorway")

    def draw(t, fade):
        pos, aim, bank = (s(t) for s in splines)
        back = unit(pos - aim)
        right = unit(np.cross([0, 1, 0], back))
        up = unit(np.cross(back, right))
        angle = np.deg2rad(bank)
        cam = np.float32(
            [
                right * np.cos(angle) + up * np.sin(angle),
                up * np.cos(angle) - right * np.sin(angle),
                back,
            ]
        )
        for p in [wall, rails]:
            p["eye"].value = tuple(pos)
            p["camera"].write(cam.tobytes())
            p["reveal"].value = float(smooth(0.34, 0.69, t))
            p["time"].value = t * shape["flightLength"]
            p["fade"].value = float(fade)
        ctx.disable(gl.DEPTH_TEST)
        quad.render()
        ctx.enable(gl.DEPTH_TEST)
        ribs.render(instances=len(edges))
        if beacon is not None:
            relative = cam @ (-pos)
            if relative[2] < -0.035:
                xy = relative[:2] * 1.73 / -relative[2] * size[1] / 2
                glow["center"].value = tuple(np.array(size) * 0.5 + xy)
                glow["scale"].value = float(size[1] * 0.008 / -relative[2])
                glow["strength"].value = float(fade * smooth(0.2, 0.53, t))
                ctx.disable(gl.DEPTH_TEST)
                ctx.enable(gl.BLEND)
                ctx.blend_func = gl.ONE, gl.ONE
                beacon.render()
                ctx.disable(gl.BLEND)

        return nav, np.r_[pos, 1] @ affine, unit(-cam[2] @ affine[:3]), gate

    return draw


def title_card(shape, size):
    width, height = size
    img = Image.new("RGB", size, (3, 5, 8))
    out = ImageDraw.Draw(img)

    def line(txt, y, font, pixels, fill):
        font = ImageFont.truetype("/usr/share/fonts/truetype/" + font, round(height * pixels))
        out.text((width / 2, height * y), txt, font=font, fill=fill, anchor="mm")

    line(shape["title"], 0.414, "dejavu/DejaVuSerif.ttf", 0.107, (232, 237, 237))
    for i, txt in enumerate(shape["caption"]):
        line(txt, 0.565 + i * 0.060, "quicksand/Quicksand-Medium.ttf", 0.039, (196, 211, 214))
    return img


def render_shot(ctx, target, shape, card_seconds, size, out, still, act):
    draw = setup(ctx, shape, size)
    target.clear(0, 0, 0, 1, depth=1)
    draw(0.87, 1)
    backdrop = (
        Image.frombytes("RGB", size, target.read(components=3, alignment=1))
        .resize((384, 216))
        .filter(ImageFilter.GaussianBlur(3))
    )
    hinge = setup_hinge(ctx, shape, size, tube, backdrop)
    excursion = setup_excursion(ctx, shape, size, tube, backdrop)
    card = title_card(shape, size)
    last_pose = None
    last_image = None

    def frame(seconds):
        nonlocal last_pose, last_image
        if seconds < card_seconds:
            opacity = smooth(0, 0.52, seconds) * (
                1 - smooth(card_seconds - 0.65, card_seconds, seconds)
            )
            return card.point([round(v * opacity) for v in range(256)] * 3).tobytes()
        target.clear(0, 0, 0, 1, depth=1)
        if seconds < shape["flightLength"]:
            t = flight_pose(seconds, shape["flightLength"], shape["id"])
            fade = smooth(0, 0.70, seconds - card_seconds) * (
                1 - smooth(shape["flightLength"] - 0.78, shape["flightLength"], seconds)
            )
            if last_pose == (t, fade):
                return last_image
            last_pose = (t, fade)
            nav, eye, direction, poi = draw(t, fade)
            marker = None
        elif seconds < shape["flightLength"] + SECONDS:
            t = seconds - shape["flightLength"]
            fade = smooth(0, 0.65, t) * (1 - smooth(SECONDS - 0.65, SECONDS, t))
            nav, eye, direction, poi, marker = excursion(t, fade)
        else:
            t = (seconds - shape["flightLength"] - SECONDS) / (
                shape["length"] - shape["flightLength"] - SECONDS
            )
            fade = smooth(0, 0.033, t) * (1 - smooth(0.963, 1, t))
            nav, eye, direction, poi, marker = hinge(t, fade)
        data = target.read(components=3, alignment=1)
        img = Image.frombytes("RGB", size, data, "raw", "RGB", 0, -1)
        if marker is not None and fade > 0.15:
            # Corners of an open reticle leave the actual vertex or face visible.
            overlay = ImageDraw.Draw(img)
            r = max(3, round(size[1] * 0.012))
            x, y = marker
            for a in range(0, 360, 90):
                overlay.arc(
                    [x - r, y - r, x + r, y + r],
                    a + 10,
                    a + 72,
                    fill=tuple(round(c * fade) for c in (255, 205, 87)),
                    width=max(1, round(r * 0.2)),
                )
        nav.stamp(img, eye, direction, poi, fade)
        last_image = img.tobytes()
        return last_image

    if still:
        for second in still:
            img = Image.frombytes("RGB", size, frame(second))
            img.save(out / f"{shape['id']}-{second:05.1f}.jpg", quality=94)
        return
    captions = tempfile.TemporaryDirectory(prefix="soy-flight-")
    subtitle = Path(captions.name) / "cues.ass"
    start = shape["flightLength"] if act == "landmarks" else 0
    end = {"flight": shape["flightLength"], "landmarks": start + SECONDS, "both": shape["length"]}[
        act
    ]
    script(shape, subtitle, start)
    args = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{size[0]}x{size[1]}",
        "-r",
        str(FPS),
        "-i",
        "-",
        "-an",
        "-vf",
        f"ass={subtitle}",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "19",
        "-maxrate",
        "16M",
        "-bufsize",
        "18M",
        "-pix_fmt",
        "yuv420p",
        "-g",
        "60",
        "-keyint_min",
        "60",
        "-sc_threshold",
        "0",
        "-profile:v",
        "high",
        "-level",
        "4.2",
        "-movflags",
        "+faststart",
        str(out / (shape["id"] + ".mp4")),
    ]
    with subprocess.Popen(args, stdin=subprocess.PIPE) as enc:
        for i in range(FPS * start, FPS * end):
            enc.stdin.write(frame(i / FPS))
        enc.stdin.close()
        if enc.wait():
            raise RuntimeError("Video encoder failed")
    captions.cleanup()


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("out", type=Path)
    cli.add_argument("--shape")
    cli.add_argument(
        "--act",
        choices=["flight", "landmarks", "both"],
        default="both",
        help="render one camera act for an edit, or the complete chapter",
    )
    cli.add_argument("--width", type=int, default=1920)
    cli.add_argument("--still", type=float, nargs="+")
    args = cli.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    data = json.loads(subprocess.check_output(["node", HERE / "model.mjs"]))
    ctx = gl.create_standalone_context(backend="egl")
    print(ctx.info["GL_RENDERER"], flush=True)
    size = (args.width, round(args.width * 9 / 16))
    target = ctx.simple_framebuffer(size, components=3)
    target.use()
    for s in data["shapes"]:
        if not args.shape or s["id"] == args.shape:
            print(s["id"], flush=True)
            render_shot(ctx, target, s, data["cardSeconds"], size, args.out, args.still, args.act)


if __name__ == "__main__":
    main()
