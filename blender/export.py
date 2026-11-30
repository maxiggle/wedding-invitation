"""Export scene data for the web runtime.

    python blender/export.py --paths-only     # no bpy needed: layout.json -> web/public/scene/paths.json
    python blender/export.py                  # (M3) full export: baked glTF + paths

The camera choreography and anchors live in blender/layout.json (the single
source of truth also read by build_scene.py). This script copies the parts the
runtime needs into web/public/scene/paths.json.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAYOUT = ROOT / "blender" / "layout.json"
OUT_DIR = ROOT / "web" / "public" / "scene"


def export_paths() -> Path:
    layout = json.loads(LAYOUT.read_text())
    out = {
        "version": 1,
        "anchors": layout["anchors"],
        "card": layout["card"],
        "couple": layout["couple"],
        "shots": layout["shots"],
        # Graybox geometry: used by the web runtime until baked glTF exists (M1/M2).
        "graybox": layout["objects"],
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / "paths.json"
    path.write_text(json.dumps(out, indent=1) + "\n")
    return path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--paths-only", action="store_true")
    args = ap.parse_args()
    p = export_paths()
    print(f"wrote {p.relative_to(ROOT)}")
    if not args.paths_only:
        raise SystemExit("Full glTF export lands in M3 (needs baked scene).")


if __name__ == "__main__":
    main()
