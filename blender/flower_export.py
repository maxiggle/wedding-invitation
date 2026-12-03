"""Web-weight flower arrangements for baking and export.

The look-dev arrangements are ~4 M triangles of linked duplicates. For the web
each arrangement becomes ONE mesh whose lighting is baked into per-corner
vertex colours (no texture atlas for thousands of blooms):

- roses, anthuriums, ferns: decimated prototype LODs; the stems hidden inside
  the dome are dropped;
- gypsophila: every floret becomes a small tetrahedron (the exporter turns each
  one into a point sprite with the average of its baked corner colours). The
  stems are left out of the bake: the exporter draws them as thin lines from the
  prototype polylines, tinted from their nearest florets;
- pampas: each hair-curve plume becomes two crossed, subdivided cards (an alpha
  texture of the plume is rendered for them at export time);
- the inner foliage core is kept as is.

Instances are grouped by the seed in their names (see flowers.arrangement).
"""
from __future__ import annotations

import math
import re

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

LOD_TRIS = {"rose": 300, "anthurium": 170, "fern": 380}
DROP = {"stem"}                     # material names never seen inside a dense dome


def hash_name(s: str) -> int:       # same as build_scene.hash_name
    return sum(map(ord, s)) * 131 % 10007


ARRANGEMENTS = {"standFL_flw": hash_name("standFL_flw"), "standFR_flw": hash_name("standFR_flw"),
                "rearL_flw": hash_name("rearL_flw"), "rearR_flw": hash_name("rearR_flw"), "ns_gyp": 5}


def instances(seed: int) -> list:
    pat = re.compile(rf"^(rose|anth|gyp|nsgyp|fern|pampasS|pampasP)_{seed}_\d+$|^core_{seed}$")
    return [o for o in bpy.data.objects if pat.match(o.name)]


def _arrays(me):
    v = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", v)
    tot = np.empty(len(me.polygons), np.int32)
    me.polygons.foreach_get("loop_total", tot)
    lv = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", lv)
    mi = np.empty(len(me.polygons), np.int32)
    me.polygons.foreach_get("material_index", mi)
    return v.reshape(-1, 3), tot, lv, mi


class Part:
    """Geometry in prototype space + material names per face."""

    def __init__(self, v, tot, lv, mats):
        self.v, self.tot, self.lv, self.mats = v, tot, lv, mats


def _drop_and_decimate(proto, target_tris: int | None) -> Part:
    me = proto.data.copy()
    bm = bmesh.new()
    bm.from_mesh(me)
    names = [m.name if m else "" for m in me.materials]
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if names[f.material_index] in DROP], context="FACES")
    bm.to_mesh(me)
    bm.free()
    if target_tris:
        tris = sum(len(p.vertices) - 2 for p in me.polygons)
        o = bpy.data.objects.new("_lod", me)
        bpy.context.scene.collection.objects.link(o)
        d = o.modifiers.new("dec", "DECIMATE")
        d.ratio = min(1.0, target_tris / max(1, tris))
        d.use_collapse_triangulate = True
        dg = bpy.context.evaluated_depsgraph_get()
        me2 = bpy.data.meshes.new_from_object(o.evaluated_get(dg))
        bpy.data.objects.remove(o)
        bpy.data.meshes.remove(me)
        me = me2
    v, tot, lv, mi = _arrays(me)
    mats = [names[i] if i < len(names) else "" for i in mi]
    # new_from_object keeps the material list order, so names map through the original list.
    bpy.data.meshes.remove(me)
    return Part(v, tot, lv, np.array(mats, object))


_TET_V = np.array([(1, 1, 1), (1, -1, -1), (-1, 1, -1), (-1, -1, 1)], np.float32) / math.sqrt(3)
_TET_F = np.array([(0, 1, 2), (0, 3, 1), (0, 2, 3), (1, 3, 2)], np.int32)


def _gyp_part(proto) -> Part:
    """Florets (connected 'gyp' components) → tetrahedra; stems dropped (exported as lines)."""
    me = proto.data
    names = [m.name for m in me.materials]
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.verts.ensure_lookup_table()
    seen, florets = set(), []
    for f in bm.faces:
        if names[f.material_index] != "gyp" or f.index in seen:
            continue
        stack, comp = [f], []
        seen.add(f.index)
        while stack:
            g = stack.pop()
            comp.append(g)
            for e in g.edges:
                for h in e.link_faces:
                    if h.index not in seen and names[h.material_index] == "gyp":
                        seen.add(h.index)
                        stack.append(h)
        pts = np.array([v.co for g in comp for v in g.verts])
        c = pts.mean(0)
        florets.append((c, np.abs(pts - c).max(0)))
    bm.free()
    vs, tot, lv, mats = [], [], [], []
    for c, r in florets:
        base = len(vs)
        vs += [tuple(c + o * r.max()) for o in _TET_V]
        for tri in _TET_F:
            tot.append(3)
            lv += [base + int(i) for i in tri]
            mats.append("gyp")
    return Part(np.array(vs, np.float32), np.array(tot, np.int32), np.array(lv, np.int32), np.array(mats, object))


def _plume_card(plume) -> Part:
    """Two crossed cards spanning a hair-curve plume's bounds, subdivided for vertex lighting."""
    pos = np.empty(len(plume.data.points) * 3, np.float32)
    plume.data.points.foreach_get("position", pos)
    pos = pos.reshape(-1, 3)
    lo, hi = pos.min(0), pos.max(0)
    cx, cy = (lo[:2] + hi[:2]) / 2
    rx, ry = (hi[:2] - lo[:2]) / 2
    nu, nv = 3, 10
    vs, tot, lv = [], [], []
    for axis in (0, 1):
        base = len(vs)
        for j in range(nv + 1):
            z = lo[2] + (hi[2] - lo[2]) * j / nv
            for i in range(nu + 1):
                s = (i / nu - 0.5) * 2
                vs.append((cx + s * rx, cy, z) if axis == 0 else (cx, cy + s * ry, z))
        for j in range(nv):
            for i in range(nu):
                a = base + j * (nu + 1) + i
                tot.append(4)
                lv += [a, a + 1, a + nu + 2, a + nu + 1]
    return Part(np.array(vs, np.float32), np.array(tot, np.int32), np.array(lv, np.int32),
                np.array(["pampas"] * len(tot), object))


class LODs:
    def __init__(self):
        self.cache: dict[str, Part] = {}

    def get(self, ob) -> Part | None:
        key = ob.data.name
        if key in self.cache:
            return self.cache[key]
        kind = ob.name.split("_")[0]
        if ob.type == "CURVES":
            part = _plume_card(ob)
        elif kind in ("gyp", "nsgyp"):
            part = _gyp_part(ob)
        elif kind == "rose":
            part = _drop_and_decimate(ob, LOD_TRIS["rose"])
        elif kind == "anth":
            part = _drop_and_decimate(ob, LOD_TRIS["anthurium"])
        elif kind == "fern":
            part = _drop_and_decimate(ob, LOD_TRIS["fern"])
        else:                                   # pampas stems, core
            part = _drop_and_decimate(ob, None)
        self.cache[key] = part
        return part


def build_target(arr: str, name: str):
    """One mesh for an arrangement, in world space, with material slots by name."""
    objs = instances(ARRANGEMENTS[arr])
    lods = LODs()
    V, T, LV, MN = [], [], [], []
    off = 0
    for ob in sorted(objs, key=lambda o: o.name):
        p = lods.get(ob)
        m = np.array(ob.matrix_world, np.float32)
        v = p.v @ m[:3, :3].T + m[:3, 3]
        V.append(v)
        T.append(p.tot)
        LV.append(p.lv + off)
        MN.append(p.mats)
        off += len(v)
    v = np.concatenate(V)
    tot = np.concatenate(T)
    lv = np.concatenate(LV)
    mn = np.concatenate(MN)
    mat_names = sorted(set(mn))
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(v))
    me.vertices.foreach_set("co", v.ravel())
    me.loops.add(len(lv))
    me.loops.foreach_set("vertex_index", lv)
    me.polygons.add(len(tot))
    starts = np.concatenate([[0], np.cumsum(tot)[:-1]]).astype(np.int32)
    me.polygons.foreach_set("loop_start", starts)
    idx = {n: i for i, n in enumerate(mat_names)}
    me.polygons.foreach_set("material_index", np.array([idx[n] for n in mn], np.int32))
    me.update(calc_edges=True)
    me.validate()
    for n in mat_names:
        me.materials.append(bpy.data.materials.get(n))
    me.shade_smooth()
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    return o, objs
