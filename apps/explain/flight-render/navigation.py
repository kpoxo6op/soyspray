"""Paired plan views of the camera and landmark in the model's original X/Y/Z/W axes."""

import numpy as np
from PIL import Image, ImageDraw, ImageFont

WHITE = (241, 247, 250, 255)
GOLD = (255, 199, 73, 255)
PANES = ((0, 2), (1, 3))


class Navigator:
    def __init__(self, points, edges, bounds, label):
        self.width, self.height = 358, 170
        self.panel = Image.new("RGBA", (self.width, self.height))
        draw = ImageDraw.Draw(self.panel)
        draw.rounded_rectangle(
            (1, 1, 356, 168),
            radius=15,
            fill=(9, 18, 25, 220),
            outline=(109, 135, 145, 175),
            width=2,
        )
        font = ImageFont.truetype("/usr/share/fonts/truetype/quicksand/Quicksand-Bold.ttf", 22)
        self.locations = []
        for i, pair in enumerate(PANES):
            samples = np.array(bounds)[:, pair]
            low, high = samples.min(axis=0), samples.max(axis=0)
            mid = (high + low) / 2
            scale = min(94 / max(high[0] - low[0], 0.24), 73 / max(high[1] - low[1], 0.24))
            origin = np.array([88 + 177 * i, 72])
            self.locations.append((mid, scale, origin))
            left, top = origin - [63, 47]
            right, bottom = origin + [63, 46]
            line = (83, 106, 119, 240)
            draw.line((left, bottom, right, bottom), fill=line, width=2)
            draw.line((left, bottom, left, top), fill=line, width=2)
            draw.text((right + 4, bottom), "XYZW"[pair[0]], font=font, fill=WHITE, anchor="lm")
            draw.text((left, top - 2), "XYZW"[pair[1]], font=font, fill=WHITE, anchor="mb")
            for a, b in edges:
                p, q = self.xy(i, points[a]), self.xy(i, points[b])
                if all(left <= x <= right and top <= y <= bottom for x, y in (p, q)):
                    draw.line((p, q), fill=(91, 123, 138, 210), width=1)
        draw.polygon([(22, 150), (30, 133), (38, 150), (30, 146)], fill=WHITE)
        draw.text((45, 143), "View", font=font, fill=WHITE, anchor="lm")
        draw.ellipse((139, 136, 153, 150), outline=GOLD, width=3)
        draw.text((162, 143), label, font=font, fill=GOLD, anchor="lm")

    def xy(self, i, v):
        mid, scale, origin = self.locations[i]
        return tuple(origin + (np.asarray(v)[list(PANES[i])] - mid) * [scale, -scale])

    def stamp(self, frame, eye, heading, landmark, fade):
        panel = self.panel.copy()
        draw = ImageDraw.Draw(panel)
        for i, pair in enumerate(PANES):
            g = np.array(self.xy(i, landmark))
            p = np.array(self.xy(i, eye))
            d = np.asarray(heading)[list(pair)] * [1, -1]
            norm = np.linalg.norm(d)
            if norm > 0.04:
                d = d / norm
                across = np.array([-d[1], d[0]])
                draw.polygon(
                    [
                        tuple(p + 9 * d),
                        tuple(p - 6 * d + 5 * across),
                        tuple(p - 3 * d),
                        tuple(p - 6 * d - 5 * across),
                    ],
                    fill=WHITE,
                    outline=(21, 35, 42),
                )
            else:
                draw.ellipse((*tuple(p - 3), *tuple(p + 3)), fill=WHITE)
            draw.ellipse((*tuple(g - 5), *tuple(g + 5)), outline=GOLD, width=3)
        w = round(frame.width * self.width / 1920)
        if w != self.width:
            panel = panel.resize((w, round(w * self.height / self.width)), Image.Resampling.LANCZOS)
        mask = panel.getchannel("A")
        if fade < 0.999:
            mask = mask.point(lambda v: round(v * fade))
        frame.paste(
            panel, (frame.width - w - round(frame.width * 0.035), round(frame.height * 0.05)), mask
        )
