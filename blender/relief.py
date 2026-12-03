"""Procedural heightmap for the invitation card's raised floral border.

Leaf and petal shapes are drawn along a vine that runs round a 10 mm border
band, with five-petal flowers at the corners and mid-edges, then blurred into a
soft height field (white = raised). The centre panel stays flat: the runtime
card text is laid over it.

    python blender/relief.py   → assets/generated/card_relief.png (10 px/mm)
"""
from __future__ import annotations

import math
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).parent))
from common import GENERATED, load_layout  # noqa: E402

PX_PER_MM = 10


def leaf(d: ImageDraw.ImageDraw, x, y, ang, length, width, fill):
    """Pointed leaf as a polygon (two arcs)."""
    pts_l, pts_r = [], []
    for i in range(17):
        t = i / 16
        w = math.sin(math.pi * t) ** 0.8 * width / 2
        px, py = t * length, w
        for pts, s in ((pts_l, 1), (pts_r, -1)):
            rx = px * math.cos(ang) - s * py * math.sin(ang)
            ry = px * math.sin(ang) + s * py * math.cos(ang)
            pts.append((x + rx, y + ry))
    d.polygon(pts_l + pts_r[::-1], fill=fill)


def flower(d, x, y, r, rot=0.0):
    for k in range(5):
        a = rot + k * 2 * math.pi / 5
        leaf(d, x, y, a, r, r * 0.75, 200)
    d.ellipse((x - r * 0.28, y - r * 0.28, x + r * 0.28, y + r * 0.28), fill=255)


def make(width_mm: float, height_mm: float, out: Path) -> Path:
    W, H = int(width_mm * PX_PER_MM), int(height_mm * PX_PER_MM)
    img = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(img)
    rnd = random.Random(7)
    band = 10 * PX_PER_MM          # border band width
    inset = band * 0.5             # vine runs down the middle of the band

    # Inner rule (raised fine line) framing the flat text panel.
    rule = band + 2 * PX_PER_MM
    d.rounded_rectangle((rule, rule, W - rule, H - rule), radius=12, outline=150, width=6)
    # Outer bead edge.
    d.rounded_rectangle((18, 18, W - 18, H - 18), radius=10, outline=110, width=5)

    # Vine path around the border (clockwise), as a list of points.
    path = []
    per = 2 * (W + H - 4 * inset)
    n = int(per / 6)
    for i in range(n):
        s = i / n * per
        if s < W - 2 * inset:
            x, y, ang = inset + s, inset, 0.0
        elif s < W + H - 4 * inset:
            x, y, ang = W - inset, inset + (s - (W - 2 * inset)), math.pi / 2
        elif s < 2 * W + H - 6 * inset:
            x, y, ang = W - inset - (s - (W + H - 4 * inset)), H - inset, math.pi
        else:
            x, y, ang = inset, H - inset - (s - (2 * W + H - 6 * inset)), -math.pi / 2
        wob = math.sin(s / 38) * band * 0.16
        x += -math.sin(ang) * wob
        y += math.cos(ang) * wob
        path.append((x, y, ang, s))
    for (x0, y0, *_), (x1, y1, *_) in zip(path, path[1:]):
        d.line((x0, y0, x1, y1), fill=170, width=9)

    # Leaves alternating off the vine.
    for i, (x, y, ang, s) in enumerate(path):
        if i % 7:
            continue
        side = 1 if (i // 7) % 2 else -1
        a = ang + side * rnd.uniform(0.6, 0.95) + rnd.uniform(-0.15, 0.15)
        leaf(d, x, y, a, rnd.uniform(5.5, 7.0) * PX_PER_MM, rnd.uniform(2.4, 3.0) * PX_PER_MM, 215)

    # Flowers at the corners and mid-edges, plus small buds.
    for fx, fy in ((inset, inset), (W - inset, inset), (W - inset, H - inset), (inset, H - inset),
                   (W / 2, inset), (W / 2, H - inset), (inset, H / 2), (W - inset, H / 2)):
        flower(d, fx, fy, 6.0 * PX_PER_MM, rnd.uniform(0, 1.2))
    for x, y, ang, s in path[5::31]:
        d.ellipse((x - 9, y - 9, x + 9, y + 9), fill=235)

    img = img.filter(ImageFilter.GaussianBlur(4)).filter(ImageFilter.GaussianBlur(2))
    img.save(out)
    return out


if __name__ == "__main__":
    card = load_layout()["card"]
    p = make(card["width"] * 1000, card["height"] * 1000, GENERATED / "card_relief.png")
    print("wrote", p)
