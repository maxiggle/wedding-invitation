"""Flower photo → transparent arrangement cut-out without its vase.

    python tools/flower_cutout.py <photo> <matte.png> <out.webp> --vase x0,y0,x1,y1 [--height 1600]

The matte comes from rembg (birefnet-general), run locally like tools/cutout.py.
Inside the --vase box (the photo's vase, in source pixels) only leaf pixels are
kept (green over red), so leaves hanging in front of the vase survive and the
vase itself drops out. The cut-out's bottom edge is the vase mouth (the box top),
which the runtime seats in our own vase. Edges are decontaminated (the dark
studio background must not fringe on the white set) and the image is lifted to
a neutral white so the petals match the bright room.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
from cutout import _blur, decontaminate  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("photo")
    ap.add_argument("matte")
    ap.add_argument("out")
    ap.add_argument("--vase", required=True, help="x0,y0,x1,y1 of the photo's vase (y0 = mouth)")
    ap.add_argument("--height", type=int, default=1600)
    ap.add_argument("--white", type=float, default=0.985, help="petal highlight level after the lift (0–1)")
    a = ap.parse_args()

    rgb = np.asarray(Image.open(a.photo).convert("RGB"), np.float32)
    al = np.asarray(Image.open(a.matte).convert("L"), np.float32) / 255
    x0, y0, x1, y1 = map(int, a.vase.split(","))

    # Vase removal: inside the box keep only green (leaf) pixels, softly.
    r, g = rgb[..., 0], rgb[..., 1]
    leaf = np.clip((g - r + 2) / 10, 0, 1)
    leaf = np.clip(_blur(leaf, 3) * 1.4, 0, 1)
    box = np.zeros_like(al)
    box[y0:y1, x0:x1] = 1
    box = _blur(box, 4)
    al = al * (1 - box * (1 - leaf))
    al[(box > 0.5) & (al < 0.4)] = 0               # thin vase-rim remnants
    al[al < 0.03] = 0
    rgb = decontaminate(rgb, al)

    # Neutral lift: white-balance on the brightest petals, then scale them to --white.
    lum = rgb @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    petals = (al > 0.95) & (lum > np.percentile(lum[al > 0.95], 80))
    ref = rgb[petals].mean(0)
    rgb = rgb * (ref.mean() / ref)                       # neutralise the warm room light
    hi = np.percentile((rgb @ np.array([0.2126, 0.7152, 0.0722]))[al > 0.95], 97)
    rgb = rgb * (a.white * 255 / hi)

    ys, xs = np.nonzero(al > 0.05)
    pad = 4
    top, bot = max(0, ys.min() - pad), y1
    left, right = max(0, xs.min() - pad), min(al.shape[1], xs.max() + 1 + pad)
    rgba = np.dstack([rgb, al * 255]).clip(0, 255).astype(np.uint8)[top:bot, left:right]
    out = Image.fromarray(rgba, "RGBA")
    if out.height > a.height:
        out = out.resize((round(out.width * a.height / out.height), a.height), Image.LANCZOS)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    if a.out.lower().endswith(".webp"):
        out.save(a.out, "WEBP", quality=90, alpha_quality=100, method=6)
    else:
        out.save(a.out, optimize=True)
    mouth = (y0 - top) / (bot - top)
    cx = ((x0 + x1) / 2 - left) / (right - left)
    print(f"wrote {a.out} {out.width}x{out.height} {Path(a.out).stat().st_size // 1000} KB; "
          f"vase mouth at v={mouth:.3f}, centre u={cx:.3f}")


if __name__ == "__main__":
    main()
