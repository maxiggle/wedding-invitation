"""Couple photo → transparent billboard cut-out (couples/<slug>/couple.png).

    python tools/cutout.py <photo.jpg> <out couple.webp|couple.png> [--height 1280] [--model birefnet-portrait]

WebP (lossy colour, near-lossless alpha) is ~6x smaller than PNG and loads before
the doors, so prefer it; point config `couple.image` at whichever you write.

Runs locally (rembg + onnxruntime on CPU; the model, ~1 GB, is downloaded once
into ~/.u2net by rembg). The photo never leaves the machine. Steps:

1. portrait matte (soft alpha, keeps hair and shoe edges);
2. edge decontamination: semi-transparent pixels take their colour from the
   nearby opaque subject, so the studio background doesn't fringe in the room;
3. tight crop: top of the head to the lowest sole (the billboard maps the full
   image height to config `couple.heightM`, feet on the bottom edge);
4. resize to --height px and save RGBA WebP (or PNG).

Setup (separate from the Blender venv):
    uv venv -p 3.12 ~/.venvs/matte && VIRTUAL_ENV=~/.venvs/matte uv pip install "rembg[cpu]" pillow
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
from PIL import Image


def matte(im: Image.Image, model: str) -> Image.Image:
    from rembg import new_session, remove
    return remove(im, session=new_session(model), only_mask=True, post_process_mask=False).convert("L")


def _box(x: np.ndarray, r: int) -> np.ndarray:
    """Separable box blur (edge-clamped) via cumulative sums."""
    for ax in (0, 1):
        pad = [(0, 0)] * x.ndim
        pad[ax] = (r + 1, r)
        c = np.cumsum(np.pad(x, pad, mode="edge"), axis=ax, dtype=np.float64)
        hi = np.take(c, np.arange(2 * r + 1, c.shape[ax]), axis=ax)
        lo = np.take(c, np.arange(0, c.shape[ax] - 2 * r - 1), axis=ax)
        x = ((hi - lo) / (2 * r + 1)).astype(np.float32)
    return x


def _blur(x: np.ndarray, r: int) -> np.ndarray:
    for _ in range(3):              # three box passes ≈ Gaussian
        x = _box(x, max(1, r // 2))
    return x


def decontaminate(rgb: np.ndarray, a: np.ndarray, radius: int = 6) -> np.ndarray:
    """Replace edge colours with a blur of the confidently-opaque subject (normalised by coverage)."""
    solid = (a > 0.97).astype(np.float32)
    acc = np.zeros_like(rgb)
    w = np.zeros(a.shape, np.float32)
    # Grow the solid colour outward in a few passes so wide hair edges get filled too.
    src, wsrc = rgb * solid[..., None], solid
    for r in (radius, radius * 3, radius * 8):
        num = np.stack([_blur(src[..., c], r) for c in range(3)], -1)
        den = _blur(wsrc, r)
        take = (w < 1e-3) & (den > 1e-3)
        acc[take] = num[take] / den[take, None]
        w[take] = 1
    filled = np.where(w[..., None] > 0, acc, rgb)
    # Blend: keep the original where the matte is solid, the filled colour at the soft edge.
    k = np.clip((a - 0.5) / 0.47, 0, 1)[..., None]
    return rgb * k + filled * (1 - k)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("photo")
    ap.add_argument("out")
    ap.add_argument("--height", type=int, default=1280)
    ap.add_argument("--model", default="birefnet-portrait")
    ap.add_argument("--mask", help="reuse a precomputed matte (PNG, white = subject)")
    a = ap.parse_args()

    im = Image.open(a.photo).convert("RGB")
    m = Image.open(a.mask).convert("L") if a.mask else matte(im, a.model)
    rgb = np.asarray(im, np.float32)
    al = np.asarray(m, np.float32) / 255
    al[al < 0.02] = 0
    rgb = decontaminate(rgb, al)

    ys, xs = np.nonzero(al > 0.08)
    pad = 6
    top, bot = max(0, ys.min() - pad), min(al.shape[0], ys.max() + 1)   # feet exactly on the bottom edge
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
    print(f"wrote {a.out} {out.width}x{out.height} {Path(a.out).stat().st_size // 1000} KB "
          f"(crop {left},{top}–{right},{bot} of {im.width}x{im.height})")


if __name__ == "__main__":
    main()
