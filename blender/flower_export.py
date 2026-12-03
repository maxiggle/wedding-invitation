"""Web-weight flower arrangements for baking and export.

The look-dev arrangements are ~4 M triangles of linked duplicates. For the web
each arrangement becomes ONE mesh whose lighting is baked into per-corner
vertex colours (no texture atlas for thousands of blooms):

- roses, anthuriums, ferns: their petal / spathe / leaflet grids resampled at a
  coarser resolution (shape kept); the stems hidden inside the dome are dropped;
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

DROP = {"stem"}                     # material names never seen inside a dense dome

# Petal / spathe / leaflet grids (flowers.py MeshBuilder.grid calls) are resampled
# at a coarser resolution, which keeps their shape (decimation shreds them):
#   material: (nu, nv, step_u, step_v, blocks to skip at the start)
# Each resampled face is also wound so its normal points at the side people see
# (the bake lights the side the normal faces): rose petals away from the bloom
# axis, anthurium spathes and fern leaflets toward local +Z (the spadix / sky side).
FACING = {"rose": "radial", "anthurium": "up", "fern": "up", "leaf": "up"}
GRIDS = {
    "rose": (6, 6, 2, 2, 8),          # 30 petals 6×6 → outer 22 at 3×3 (inner bud petals are hidden)
    "anthurium": (40, 10, 4, 2, 0),   # spathe 40×10 → 10×5
    "fern": (2, 10, 1, 2, 0),         # leaflets 2×10 → 2×5
    "leaf": (2, 16, 1, 2, 0),         # long cascading blades 2×16 → 2×8
}


def hash_name(s: str) -> int:       # same as build_scene.hash_name
    return sum(map(ord, s)) * 131 % 10007


ARRANGEMENTS = {"standFL_flw": hash_name("standFL_flw"), "standFR_flw": hash_name("standFR_flw"),
                "rearL_flw": hash_name("rearL_flw"), "rearR_flw": hash_name("rearR_flw"), "ns_gyp": 5}


def instances(seed: int) -> list:
    pat = re.compile(rf"^(rose|anth|gyp|nsgyp|fern|blade|pampasS|pampasP)_{seed}_\d+$|^core_{seed}$")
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


def _lod(proto) -> Part:
    """Drop hidden stems; resample MeshBuilder grids (GRIDS) coarser; keep everything else as is."""
    me = proto.data
    names = [m.name if m else "" for m in me.materials]
    v, tot, lv, mi = _arrays(me)
    starts = np.concatenate([[0], np.cumsum(tot)[:-1]])
    fname = np.array([names[i] for i in mi], object)
    out_v, out_t, out_l, out_m = [], [], [], []
    nv_out = 0
    # Kept as is: faces whose material is neither dropped nor a resampled grid.
    keep = [k for k in range(len(tot)) if fname[k] not in DROP and fname[k] not in GRIDS]
    if keep:
        used = np.unique(np.concatenate([lv[starts[k]:starts[k] + tot[k]] for k in keep]))
        remap = {int(o): i for i, o in enumerate(used)}
        out_v.append(v[used])
        nv_out = len(used)
        for k in keep:
            out_t.append(int(tot[k]))
            out_l += [remap[int(x)] for x in lv[starts[k]:starts[k] + tot[k]]]
            out_m.append(fname[k])
    for mat, (nu, nvv, su, sv, skip) in GRIDS.items():
        faces = [k for k in range(len(tot)) if fname[k] == mat]
        if not faces:
            continue
        gv = np.unique(np.concatenate([lv[starts[k]:starts[k] + tot[k]] for k in faces]))
        bs = (nu + 1) * (nvv + 1)
        blocks = gv[: len(gv) // bs * bs].reshape(-1, nvv + 1, nu + 1)[skip:]
        cols = list(range(0, nu + 1, su))
        rows = list(range(0, nvv + 1, sv))
        if cols[-1] != nu:
            cols.append(nu)
        if rows[-1] != nvv:
            rows.append(nvv)
        w = len(cols)
        for blk in blocks:
            sub = blk[np.ix_(rows, cols)]
            pv = v[sub.ravel()]
            out_v.append(pv)
            for j in range(len(rows) - 1):
                for i in range(w - 1):
                    q = [j * w + i, j * w + i + 1, (j + 1) * w + i + 1, (j + 1) * w + i]
                    p0, p1, p2, p3 = pv[q]
                    n = np.cross(p2 - p0, p3 - p1)
                    c = (p0 + p1 + p2 + p3) / 4
                    ref = np.array([c[0], c[1], 0.25 * np.hypot(c[0], c[1])]) if FACING[mat] == "radial" else np.array([0, 0, 1.0])
                    if n @ ref < 0:
                        q = q[::-1]
                    out_t.append(4)
                    out_l += [nv_out + k for k in q]
                    out_m.append(mat)
            nv_out += sub.size
    return Part(np.concatenate(out_v).astype(np.float32), np.array(out_t, np.int32),
                np.array(out_l, np.int32), np.array(out_m, object))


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
        else:                                   # roses, anthuriums, ferns, pampas stems, core
            part = _lod(ob)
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
