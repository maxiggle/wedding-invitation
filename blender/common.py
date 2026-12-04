"""Shared helpers for the scripted Blender pipeline (headless bpy 5.3, Cycles CPU).

Coordinates: blender/layout.json is Y-up (same as three.js / glTF). Blender is
Z-up, so a layout point (x, y, z) maps to Blender (x, -z, y). The glTF exporter
maps it back.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parent.parent
BLENDER_DIR = ROOT / "blender"
CACHE = BLENDER_DIR / "cache"
OUT = BLENDER_DIR / "out"
GENERATED = ROOT / "assets" / "generated"
for d in (CACHE, OUT, GENERATED):
    d.mkdir(parents=True, exist_ok=True)


def load_layout() -> dict:
    return json.loads((BLENDER_DIR / "layout.json").read_text())


def L(p) -> Vector:
    """Layout (Y-up) → Blender (Z-up)."""
    return Vector((p[0], -p[2], p[1]))


def L_dir(d) -> Vector:
    return Vector((d[0], -d[2], d[1])).normalized()


def params_hash(*parts) -> str:
    h = hashlib.sha1()
    for p in parts:
        h.update(json.dumps(p, sort_keys=True, default=str).encode() if not isinstance(p, bytes) else p)
    return h.hexdigest()[:16]


SCENE_SOURCES = ("build_scene.py", "materials.py", "flowers.py", "cloth_sim.py", "common.py")


def scene_inputs_hash() -> str:
    """Hash of everything that shapes the baked scene (not camera shots or couple data)."""
    lay = load_layout()
    parts = [{k: lay[k] for k in ("objects", "card")}, {k: lay["anchors"][k] for k in ("card", "cardNormal", "keyLightDir")}]
    parts += [(BLENDER_DIR / f).read_bytes() for f in SCENE_SOURCES]
    # Photo flower cut-outs cast shadows into the bakes.
    for o in lay["objects"].values():
        if "image" in o:
            parts.append((ROOT / "web/public/scene" / o["image"]).read_bytes())
    relief = GENERATED / "card_relief.png"
    if relief.exists():
        parts.append(relief.read_bytes())
    return params_hash(*parts)


# --------------------------------------------------------------------------- colour
def srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_rgba(h: str, a: float = 1.0):
    h = h.lstrip("#")
    return tuple(srgb_to_linear(int(h[i:i + 2], 16) / 255) for i in (0, 2, 4)) + (a,)


def kelvin_rgb(k: float):
    """Approximate blackbody colour (linear-ish, normalised)."""
    t = k / 100
    r = 255 if t <= 66 else 329.7 * ((t - 60) ** -0.1332)
    g = 99.47 * math.log(t) - 161.12 if t <= 66 else 288.12 * ((t - 60) ** -0.0755)
    b = 255 if t >= 66 else (0 if t <= 19 else 138.52 * math.log(t - 10) - 305.04)
    rgb = [max(0, min(255, v)) / 255 for v in (r, g, b)]
    rgb = [srgb_to_linear(v) for v in rgb]
    m = max(rgb)
    return tuple(v / m for v in rgb)


# --------------------------------------------------------------------------- scene
def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.unit_settings.system = "METRIC"
    return sc


def collection(name: str, parent=None):
    col = bpy.data.collections.get(name) or bpy.data.collections.new(name)
    par = parent or bpy.context.scene.collection
    if col.name not in [c.name for c in par.children]:
        par.children.link(col)
    return col


def link(obj, col=None):
    (col or bpy.context.scene.collection).objects.link(obj)
    return obj


def mesh_object(name: str, verts, faces, col=None, smooth=True, mat=None, uvs=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], [tuple(f) for f in faces])
    if uvs is not None:
        uvl = me.uv_layers.new(name="UVMap")
        loop_uv = [uvs[vi] for poly in me.polygons for vi in poly.vertices]
        uvl.data.foreach_set("uv", np.array(loop_uv, np.float32).ravel())
    me.validate()
    if smooth:
        me.shade_smooth()
    if mat:
        me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    return link(ob, col)


def grid(nx: int, ny: int, sx: float, sy: float):
    """Grid in local XY, centred, with UVs. Returns verts, faces, uvs (index-aligned)."""
    xs = np.linspace(-sx / 2, sx / 2, nx + 1)
    ys = np.linspace(-sy / 2, sy / 2, ny + 1)
    verts, uvs = [], []
    for j, y in enumerate(ys):
        for i, x in enumerate(xs):
            verts.append([x, y, 0.0])
            uvs.append((i / nx, j / ny))
    faces = []
    w = nx + 1
    for j in range(ny):
        for i in range(nx):
            a = j * w + i
            faces.append((a, a + 1, a + w + 1, a + w))
    return np.array(verts), faces, uvs


def lathe(profile, segments=64, cap_bottom=True):
    """Revolve a (radius, height) profile around Z. Returns verts, faces, uvs."""
    verts, uvs, faces = [], [], []
    n = len(profile)
    lengths = [0.0]
    for i in range(1, n):
        lengths.append(lengths[-1] + math.dist(profile[i - 1], profile[i]))
    total = lengths[-1] or 1
    for s in range(segments + 1):
        a = 2 * math.pi * s / segments
        ca, sa = math.cos(a), math.sin(a)
        for i, (r, h) in enumerate(profile):
            verts.append((r * ca, r * sa, h))
            uvs.append((s / segments, lengths[i] / total))
    for s in range(segments):
        for i in range(n - 1):
            a = s * n + i
            b = (s + 1) * n + i
            faces.append((a, b, b + 1, a + 1))
    if cap_bottom and profile[0][0] > 1e-6:
        c = len(verts)
        verts.append((0, 0, profile[0][1]))
        uvs.append((0.5, 0))
        for s in range(segments):
            faces.append((c, (s + 1) * n, s * n))
    return verts, faces, uvs


def box(name, size, col=None, mat=None, bevel=0.006, segments=3):
    bpy.ops.mesh.primitive_cube_add(size=1)
    ob = bpy.context.object
    for c in ob.users_collection:
        c.objects.unlink(ob)
    link(ob, col)
    ob.name = name
    ob.data.name = name
    ob.scale = size
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    ob.select_set(False)
    if bevel:
        m = ob.modifiers.new("Bevel", "BEVEL")
        m.width = bevel
        m.segments = segments
        m.limit_method = "ANGLE"
        m.harden_normals = False
    ob.data.shade_smooth()
    if mat:
        ob.data.materials.append(mat)
    return ob


def add_bevel_smooth(ob):
    """Auto-smooth-ish result for bevelled hard-surface meshes."""
    mod = ob.modifiers.new("WeightedNormal", "WEIGHTED_NORMAL")
    mod.keep_sharp = True


def look_at(ob, target: Vector, up_axis="Y"):
    d = (target - ob.location).normalized()
    ob.rotation_mode = "QUATERNION"
    ob.rotation_quaternion = d.to_track_quat("-Z", up_axis)


def ray_visibility(ob, camera=True, diffuse=True, glossy=True, transmission=True, shadow=True, scatter=True):
    ob.visible_camera = camera
    ob.visible_diffuse = diffuse
    ob.visible_glossy = glossy
    ob.visible_transmission = transmission
    ob.visible_shadow = shadow
    ob.visible_volume_scatter = scatter


def rng(seed: int):
    return random.Random(seed)


def apply_transform(ob):
    bpy.context.view_layer.objects.active = ob
    for o in bpy.context.selected_objects:
        o.select_set(False)
    ob.select_set(True)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    ob.select_set(False)


def matrix_from(loc: Vector, rot_quat=None, scale=1.0) -> Matrix:
    m = Matrix.Translation(loc)
    if rot_quat is not None:
        m = m @ rot_quat.to_matrix().to_4x4()
    if scale != 1.0:
        m = m @ Matrix.Scale(scale, 4)
    return m
