"""Cycles look-dev stills per shot (one shot per invocation keeps each run short).

    python blender/render_stills.py --shot S2 [--preview] [--samples 128] [--width 1280] [--out DIR]

Writes <out>/<shot>.png and a light <out>/<shot>.jpg (≤1600 px, ≤400 KB).
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from common import OUT  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shot", required=True, help="S2 | S3 | S4 | S2_phone")
    ap.add_argument("--preview", action="store_true")
    ap.add_argument("--samples", type=int, default=0)
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--threads", type=int, default=0)
    ap.add_argument("--out", default=str(OUT / "stills"))
    a = ap.parse_args()

    blend = OUT / ("scene_preview.blend" if a.preview else "scene.blend")
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    sc = bpy.context.scene
    cam = bpy.data.objects[f"CAM_{a.shot}"]
    sc.camera = cam
    if a.shot.endswith("_phone"):
        sc.render.resolution_x, sc.render.resolution_y = round(a.width * 390 / 844), a.width
    else:
        sc.render.resolution_x, sc.render.resolution_y = a.width, round(a.width / 1.6)
    if a.samples:
        sc.cycles.samples = a.samples
    if a.threads:
        sc.render.threads_mode = "FIXED"
        sc.render.threads = a.threads
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    sc.render.filepath = str(out / f"{a.shot}.png")
    sc.render.image_settings.file_format = "PNG"
    t0 = time.time()
    bpy.ops.render.render(write_still=True)
    dt = time.time() - t0
    from PIL import Image
    im = Image.open(out / f"{a.shot}.png").convert("RGB")
    if im.width > 1600:
        im = im.resize((1600, round(im.height * 1600 / im.width)), Image.LANCZOS)
    q = 88
    while True:
        im.save(out / f"{a.shot}.jpg", "JPEG", quality=q, optimize=True)
        if (out / f"{a.shot}.jpg").stat().st_size <= 400_000 or q <= 50:
            break
        q -= 6
    print(f"rendered {a.shot} {sc.render.resolution_x}x{sc.render.resolution_y} @{sc.cycles.samples}spp in {dt:.0f}s")


if __name__ == "__main__":
    main()
