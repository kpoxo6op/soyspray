"""One-line film cues. Times in the second act follow the 4D hinge motion."""

from landmarks import CUES, SECONDS
from timing import FIRST_HOLD, SECOND_HOLD, markers

POV = {
    "120-cell": (
        "Look for the gold pentagon. It is our doorway.",
        "We pass through it and bank toward the next passage.",
        "The smaller pentagons are reflections in the walls.",
    ),
    "tesseract": (
        "The gold square marks the front of the outer cube.",
        "We cross that square and follow a bridge inward.",
        "Eight bridges connect the two cubes in the fourth direction.",
    ),
    "5-cell": (
        "The gold triangle is one face of a tetrahedron.",
        "We fly through the triangle, toward a fifth corner.",
        "Four spokes meet at the glowing gold point.",
    ),
    "16-cell": (
        "The gold triangle marks the entrance to a tetrahedral cell.",
        "We cross its face and turn toward the middle.",
        "The lit edges trace an octahedron around the middle.",
    ),
}
HINGES = {
    "120-cell": ("pentagon", "dodecahedra"),
    "tesseract": ("square", "cubes"),
    "5-cell": ("triangle", "tetrahedra"),
    "16-cell": ("triangle", "tetrahedra"),
}


def script(shape, path, start=0):
    face, solids = HINGES[shape["id"]]
    at = shape["flightLength"]
    first, second = markers(at)
    enter, turn, inside = POV[shape["id"]]
    pov = [
        (max(4.3, first - 3.25), first + FIRST_HOLD, enter),
        (first + FIRST_HOLD + 0.5, second - 1.6, turn),
        (second - 1.3, second + SECOND_HOLD + 1.6, inside),
    ]
    first_poi, second_poi, third_poi = CUES[shape["id"]]
    # Announce the dive as we leave the triangle; finish the W-bridge ride
    # before naming its matching square at the other end.
    third_cue = {"16-cell": 17.80, "tesseract": 21.1}.get(shape["id"], 16.0)
    landmarks = [
        (0.65, 5.1, first_poi),
        (5.25, 9.7, "White is your camera. Both gold rings mark the same spot."),
        (9.85, third_cue - 0.15, second_poi),
        (third_cue, 29.45, third_poi),
    ]
    hinge = [
        (0.75, 6.70, f"Two {solids} share this gold {face}."),
        (6.85, 12.9, "Follow the corner ring as the teal room swings open."),
        (13.05, 15.95, "Fully open, the rooms fit side by side in ordinary space."),
        (16.1, 22.95, f"Seen edge-on, the gold {face} shrinks to a line."),
        (23.05, 26.65, "From the side, the whole face comes back into view."),
        (26.75, 31.6, "Teal swings back. Its gold corner moves in the fourth direction."),
        (31.7, 33.8, "The gold hinge stayed fixed."),
    ]
    cues = (
        pov
        + [(at + a, at + b, s) for a, b, s in landmarks]
        + [(at + SECONDS + a, at + SECONDS + b, s) for a, b, s in hinge]
    )

    def time(s):
        return f"0:{int(s) // 60:02d}:{int(s) % 60:02d}.{round(s % 1 * 100):02d}"

    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Guide,Quicksand SemiBold,58,&H00F9F9F5,&H00FFFFFF,&H54090B0D,&H9008090A,0,0,0,0,100,100,0,0,3,7,0,2,60,60,52,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    path.write_text(
        header
        + "".join(
            f"Dialogue: 0,{time(max(0, a - start))},{time(b - start)},Guide,,0,0,0,,{{\\move(996,1020,924,1020)\\fad(220,260)}}{s}\n"
            for a, b, s in cues
            if b > start
        )
    )
