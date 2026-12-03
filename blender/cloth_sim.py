"""Swag drapes from a real cloth simulation, cached to blender/cache/.

Each swag is a fabric strip that is longer and wider than the span it hangs
across. Its two ends are pinned and gathered into a tight bundle at the top
corners; the rest shape (a shape key) is the flat strip. Gravity plus the
gathered ends make the radiating folds and the sagging arc. The settled mesh is
cached (keyed by a hash of the inputs) so build_scene.py can reuse it.

    python blender/cloth_sim.py            # simulate any swag whose cache is stale
"""
from __future__ import annotations

import sys
import math
import time

import bpy
import numpy as np

sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from common import CACHE, L, load_layout, params_hash, reset_scene  # noqa: E402

NU, NV = 150, 34          # resolution along the span / across the fabric width
FRAMES = 40
VERSION = 5               # bump to invalidate caches when the algorithm changes


def swag_params(name: str, o: dict) -> dict:
    return {
        "name": name, "version": VERSION, "pos": o["pos"], "span": o["span"], "sag": o["sag"],
        # A narrow strip with plenty of slack hangs as a festoon with folds (a wide one hangs as a flat sheet).
        "fabric_len": o["span"] * (1.3 + 0.15 * o["sag"]), "fabric_w": 0.85 + 0.25 * o["sag"],
        "gather_h": 0.16, "seed": sum(map(ord, name)) * 7919 % 1000,
    }


def cache_path(p: dict):
    return CACHE / f"swag_{p['name']}_{params_hash(p)}.npz"


def simulate(p: dict):
    reset_scene()
    centre = L(p["pos"])
    span, Lf, W = p["span"], p["fabric_len"], p["fabric_w"]
    rs = np.random.default_rng(p["seed"])

    # Festoon with folds: the fabric's width is gathered to a bundle at each pinned end and opens up
    # toward the middle; folds run end to end and converge into the gathers (deepest near the ends).
    # This shape is also the cloth's rest shape, so the sim adds sag and settling but keeps the folds.
    sag, g = p["sag"], p["gather_h"]
    nf = 5 + int(rs.integers(0, 2))
    phase = rs.uniform(0, 2 * math.pi)
    start, faces, pin = [], [], []
    for j in range(NV + 1):
        v = j / NV                       # 0 = top edge, 1 = bottom edge
        for i in range(NU + 1):
            u = i / NU
            sn = math.sin(math.pi * u)
            w = g + (W - g) * sn ** 0.7
            x = (u - 0.5) * span
            z = -sn * sag * (0.3 + 0.7 * v) - v * w * 0.35
            amp = 0.018 + 0.05 * (1 - sn) ** 1.5
            y = amp * math.sin(2 * math.pi * nf * v + phase + 0.6 * math.sin(3 * u)) - 0.14 * sn * v
            y += rs.normal(0, 0.0015)
            if i <= 1 or i >= NU - 1:
                pin.append(j * (NU + 1) + i)
            start.append((x, y, z))
    flat = start
    w = NU + 1
    for j in range(NV):
        for i in range(NU):
            a = j * w + i
            faces.append((a, a + 1, a + w + 1, a + w))

    me = bpy.data.meshes.new("swag")
    me.from_pydata(start, [], faces)
    ob = bpy.data.objects.new("swag", me)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = centre
    ob.shape_key_add(name="Basis")
    flat_key = ob.shape_key_add(name="Rest")
    for k, co in enumerate(flat):
        flat_key.data[k].co = co
    vg = ob.vertex_groups.new(name="pin")
    vg.add(pin, 1.0, "REPLACE")

    # A wall just behind so the fabric can't swing into the backdrop.
    bpy.ops.mesh.primitive_plane_add(size=12, location=(0, centre.y + 0.32, 2.5), rotation=(1.5708, 0, 0))
    wall = bpy.context.object
    wall.modifiers.new("Collision", "COLLISION")

    cl = ob.modifiers.new("Cloth", "CLOTH")
    s = cl.settings
    s.quality = 7
    s.mass = 0.12
    s.air_damping = 2.0
    s.tension_stiffness = 12
    s.compression_stiffness = 6
    s.shear_stiffness = 4
    s.bending_stiffness = 0.08
    s.vertex_group_mass = "pin"
    s.rest_shape_key = flat_key
    s.shrink_min = 0.0
    cl.collision_settings.use_self_collision = False
    cl.collision_settings.distance_min = 0.004
    sc = bpy.context.scene
    sc.frame_start, sc.frame_end = 1, FRAMES
    cl.point_cache.frame_end = FRAMES

    t0 = time.time()
    for f in range(1, FRAMES + 1):
        sc.frame_set(f)
    dg = bpy.context.evaluated_depsgraph_get()
    ev = ob.evaluated_get(dg)
    m = ev.to_mesh()
    co = np.empty(len(m.vertices) * 3, np.float32)
    m.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3) + np.array(centre, np.float32)
    uv = np.array([((i % w) / NU, 1 - (i // w) / NV) for i in range(len(co))], np.float32)
    ev.to_mesh_clear()
    print(f"  {p['name']}: simulated {FRAMES} frames in {time.time() - t0:.1f}s")
    return co, np.array(faces, np.int32), uv


def ensure_swags(layout: dict | None = None) -> dict[str, str]:
    """Simulate any swag whose cache is missing/stale. Returns name → cache file."""
    layout = layout or load_layout()
    out = {}
    for name, o in layout["objects"].items():
        if o.get("kind") != "swag":
            continue
        p = swag_params(name, o)
        path = cache_path(p)
        if not path.exists():
            co, faces, uv = simulate(p)
            np.savez_compressed(path, co=co, faces=faces, uv=uv)
        else:
            print(f"  {name}: cached ({path.name})")
        out[name] = str(path)
    return out


if __name__ == "__main__":
    ensure_swags()
