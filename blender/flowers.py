"""Procedural flowers + dense arrangements (all original geometry, no downloads).

Prototypes (several seeded variants each) are built once; arrangements place
linked duplicates (shared mesh data), so a dense dome costs little memory.

  anthurium  glossy cupped heart-shaped spathe + spadix + stem
  rose       ~28 cupped petals on a golden-angle spiral, opening outward
  pampas     tube stem + a plume of ~1800 hair strands (Curves)
  fern       arching rachis with serrated, tapering pinnae
  gyp        dried baby's breath: recursive branching with tiny florets
"""
from __future__ import annotations

import math

import bpy
import numpy as np
from mathutils import Quaternion, Vector

import materials as M
from common import link, rng


class MeshBuilder:
    def __init__(self):
        self.v: list[tuple] = []
        self.f: list[tuple] = []
        self.mi: list[int] = []
        self.mats: list[bpy.types.Material] = []

    def mat(self, m) -> int:
        if m not in self.mats:
            self.mats.append(m)
        return self.mats.index(m)

    def grid(self, fn, nu: int, nv: int, mat):
        """fn(u, v) → (x, y, z) with u, v in [0, 1]."""
        k = self.mat(mat)
        base = len(self.v)
        for j in range(nv + 1):
            for i in range(nu + 1):
                self.v.append(tuple(fn(i / nu, j / nv)))
        w = nu + 1
        for j in range(nv):
            for i in range(nu):
                a = base + j * w + i
                self.f.append((a, a + 1, a + w + 1, a + w))
                self.mi.append(k)

    def tube(self, pts, radius, mat, sides=6, cap=True):
        """Tube along a polyline. radius: float or fn(t)."""
        k = self.mat(mat)
        pts = [Vector(p) for p in pts]
        base = len(self.v)
        n = len(pts)
        prev_side = None
        for i, p in enumerate(pts):
            t = i / (n - 1)
            d = (pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]).normalized()
            side = prev_side if prev_side is not None else d.orthogonal().normalized()
            side = (side - d * side.dot(d)).normalized()
            prev_side = side
            up = d.cross(side).normalized()
            r = radius(t) if callable(radius) else radius
            for s in range(sides):
                a = 2 * math.pi * s / sides
                self.v.append(tuple(p + (side * math.cos(a) + up * math.sin(a)) * r))
        for i in range(n - 1):
            for s in range(sides):
                a = base + i * sides + s
                b = base + i * sides + (s + 1) % sides
                self.f.append((a, b, b + sides, a + sides))
                self.mi.append(k)
        if cap:
            self.f.append(tuple(base + (n - 1) * sides + s for s in range(sides)))
            self.mi.append(k)

    def sphere(self, centre, r, mat, squash=(1, 1, 1)):
        k = self.mat(mat)
        t = (1 + 5 ** 0.5) / 2
        ico = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t),
               (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
        faces = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2),
                 (10, 7, 6), (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5),
                 (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
        base = len(self.v)
        for x, y, z in ico:
            n = Vector((x, y, z)).normalized()
            self.v.append((centre[0] + n.x * r * squash[0], centre[1] + n.y * r * squash[1], centre[2] + n.z * r * squash[2]))
        for f in faces:
            self.f.append(tuple(base + i for i in f))
            self.mi.append(k)

    def build(self, name: str, col) -> bpy.types.Object:
        me = bpy.data.meshes.new(name)
        me.from_pydata(self.v, [], self.f)
        for m in self.mats:
            me.materials.append(m)
        me.polygons.foreach_set("material_index", self.mi)
        me.validate()
        me.shade_smooth()
        ob = bpy.data.objects.new(name, me)
        return link(ob, col)


# ------------------------------------------------------------------ prototypes
def anthurium(seed: int, col) -> bpy.types.Object:
    r = rng(seed)
    a = 0.05 * r.uniform(0.9, 1.15)         # cardioid scale → spathe ≈ 2a long
    cup = r.uniform(0.18, 0.3)
    curl = r.uniform(0.05, 0.12)
    b = MeshBuilder()
    spathe = M.get("anthurium")

    def spathe_pt(u, v):
        th = 1e-3 + u * (2 * math.pi - 2e-3)
        rr = a * (1 - math.cos(th)) * (1 + 0.28 * math.exp(-((th - math.pi) / 0.45) ** 2))
        rr *= v
        ph = th - math.pi / 2                 # tip along +Y
        x, y = rr * math.cos(ph), rr * math.sin(ph)
        z = cup * x * x / a - curl * max(0, y) ** 2 / a + 0.0015 * math.sin(x * 260) * math.sin(y * 230) * v
        return (x, y, z)

    b.grid(spathe_pt, 40, 10, spathe)
    # Spadix: tapered, curving up and toward the tip.
    sp = [(0, 0.004 * s, 0.002 + 0.055 * s * (1 - 0.35 * s)) for s in np.linspace(0, 1, 8)]
    sp = [(x, y + 0.03 * s * s, z) for (x, y, z), s in zip(sp, np.linspace(0, 1, 8))]
    b.tube(sp, lambda t: 0.0055 * (1 - 0.45 * t), M.get("spadix"), sides=10)
    # Stem behind, into the arrangement.
    stem = [(0, -0.004 * s, -0.24 * s) for s in np.linspace(0, 1, 6)]
    b.tube(stem, 0.0032, M.get("stem"), sides=6, cap=False)
    return b.build(f"proto_anthurium_{seed}", col)


def rose(seed: int, col, openness: float = 1.0) -> bpy.types.Object:
    r = rng(seed)
    b = MeshBuilder()
    pm = M.get("rose")
    N = 30
    golden = math.radians(137.508)
    for k in range(N):
        t = k / (N - 1)
        phi = k * golden + r.uniform(-0.15, 0.15)
        Lp = (0.016 + 0.032 * t ** 0.75) * r.uniform(0.92, 1.08)
        W = Lp * (0.95 + 0.25 * t)
        open_a = math.radians(6 + 82 * openness * t ** 1.35 + r.uniform(-4, 4))
        r0 = 0.002 + 0.011 * t
        cupk = 0.55 * (1 - t) + 0.18
        reflex = max(0, t - 0.55) * 0.9 * openness

        def petal(u, v, Lp=Lp, W=W, open_a=open_a, r0=r0, cupk=cupk, reflex=reflex, phi=phi):
            uu = u * 2 - 1
            prof = math.sin(math.pi * (0.12 + 0.88 * v)) ** 0.55 * (1 - 0.1 * v) + 0.15 * v
            across = uu * W / 2 * prof
            along = v * Lp
            radial = -cupk * (1 - uu * uu) * W * 0.35 * (0.3 + v)   # cup toward the centre
            radial += reflex * (v ** 3) * Lp * (0.6 + 0.4 * uu * uu)   # outer petal edges roll back
            radial += 0.0012 * math.sin(uu * 7 + v * 5)              # slight ruffle
            # petal plane: x = radial (outward), y = across, z = along (up); tilt outward by open_a
            x = radial * math.cos(open_a) + along * math.sin(open_a)
            z = -radial * math.sin(open_a) + along * math.cos(open_a)
            x += r0
            c, s = math.cos(phi), math.sin(phi)
            return (x * c - across * s, x * s + across * c, z)

        b.grid(petal, 6, 6, pm)
    # sepals hidden below; stem
    stem = [(0, 0, -0.01 - 0.25 * s) for s in np.linspace(0, 1, 5)]
    b.tube(stem, lambda t: 0.004 * (1 - 0.2 * t), M.get("stem"), sides=6, cap=False)
    b.sphere((0, 0, -0.006), 0.009, M.get("stem"), squash=(1, 1, 0.8))
    return b.build(f"proto_rose_{seed}", col)


def pampas(seed: int, col):
    """Returns (stem mesh object, plume curves object), both in the same local frame."""
    r = rng(seed)
    Lp = 0.26 * r.uniform(0.85, 1.15)
    b = MeshBuilder()
    stem = [(0.01 * math.sin(s * 2), 0, -0.4 + 0.42 * s) for s in np.linspace(0, 1, 8)]
    b.tube(stem, 0.0028, M.get("pampas_stem"), sides=6)
    stem_ob = b.build(f"proto_pampas_stem_{seed}", col)

    n, P = 1800, 5
    rs = np.random.default_rng(seed)
    h = rs.random(n) ** 0.9
    az = rs.random(n) * 2 * math.pi
    length = (0.03 + 0.045 * np.sin(np.pi * (0.15 + 0.8 * h))) * rs.uniform(0.7, 1.15, n)
    roots = np.stack([0.004 * np.cos(az), 0.004 * np.sin(az), h * Lp], 1)
    out = np.stack([np.cos(az), np.sin(az), np.zeros(n)], 1)
    up = np.array([0, 0, 1.0])
    d = out * 0.6 + up * 0.75
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    pts = np.zeros((n, P, 3), np.float32)
    for i in range(P):
        s = i / (P - 1)
        jitter = rs.normal(0, 0.003, (n, 3)) * s
        pts[:, i] = roots + d * (length * s)[:, None] - up * (0.25 * (length * s * s))[:, None] + jitter
    cv = bpy.data.hair_curves.new(f"proto_pampas_plume_{seed}")
    cv.add_curves([P] * n)
    cv.attributes["position"].data.foreach_set("vector", pts.ravel())
    if "radius" not in cv.attributes:
        cv.attributes.new("radius", "FLOAT", "POINT")
    rad = np.tile(np.linspace(0.00028, 0.00008, P, dtype=np.float32), n)
    cv.attributes["radius"].data.foreach_set("value", rad)
    cv.materials.append(M.get("pampas"))
    plume = link(bpy.data.objects.new(f"proto_pampas_plume_{seed}", cv), col)
    return stem_ob, plume


def fern(seed: int, col) -> bpy.types.Object:
    r = rng(seed)
    Lf = 0.42 * r.uniform(0.85, 1.15)
    droop = r.uniform(0.3, 0.5)
    b = MeshBuilder()
    fm = M.get("fern")

    def centre(s):
        return Vector((0.02 * math.sin(s * 3), Lf * s, -droop * Lf * s * s))

    rach = [centre(s) for s in np.linspace(0, 1, 16)]
    b.tube(rach, lambda t: 0.0022 * (1 - 0.7 * t), M.get("stem"), sides=5)
    npairs = 24
    for k in range(npairs):
        s = 0.1 + 0.87 * k / (npairs - 1)
        c = centre(s)
        tang = (centre(min(1, s + 0.01)) - centre(max(0, s - 0.01))).normalized()
        side = Vector((1, 0, 0))
        normal = side.cross(tang).normalized()
        plen = 0.075 * math.sin(math.pi * (0.08 + 0.9 * s)) ** 0.7 * (1 - 0.55 * s) + 0.012
        for sgn in (-1, 1):
            fwd = (side * sgn * math.cos(0.55) + tang * math.sin(0.55)).normalized()

            def pinna(u, v, c=c, fwd=fwd, normal=normal, plen=plen, sgn=sgn):
                t = v
                w = 0.0065 * (1 - t) ** 0.7 * (0.55 + 0.45 * abs(math.sin(13 * math.pi * t))) + 0.0005
                across = (u * 2 - 1) * w
                lateral = fwd.cross(normal).normalized() * sgn
                p = c + fwd * (plen * t) + lateral * across - normal * (0.012 * t * t) + normal * (0.0015 * (1 - (u * 2 - 1) ** 2))
                return tuple(p)

            b.grid(pinna, 2, 10, fm)
    stem = [(0, -0.2 * s, 0.05 * s) for s in np.linspace(0, 1, 4)]
    b.tube(stem, 0.0022, M.get("stem"), sides=5, cap=False)
    return b.build(f"proto_fern_{seed}", col)


def gyp(seed: int, col) -> bpy.types.Object:
    r = rng(seed)
    b = MeshBuilder()
    sm, fm = M.get("gyp_stem"), M.get("gyp")

    def branch(p: Vector, d: Vector, length: float, depth: int):
        end = p + d * length
        b.tube([p, (p + end) / 2 + Vector((r.uniform(-1, 1), r.uniform(-1, 1), 0)) * length * 0.08, end],
               0.00045 + 0.0002 * depth, sm, sides=4, cap=False)
        if depth == 0:
            for _ in range(r.randint(2, 4)):
                off = Vector((r.uniform(-1, 1), r.uniform(-1, 1), r.uniform(-0.3, 1))).normalized() * 0.0035
                b.sphere(end + off, r.uniform(0.0018, 0.0028), fm, squash=(1, 1, 0.75))
            return
        for _ in range(r.choice((2, 3, 3))):
            axis = d.orthogonal().normalized()
            q = Quaternion(d, r.uniform(0, 2 * math.pi)) @ Quaternion(axis, r.uniform(0.35, 0.75))
            nd = (q @ d).normalized()
            nd = (nd + Vector((0, 0, 0.25))).normalized()
            branch(end, nd, length * r.uniform(0.55, 0.7), depth - 1)

    branch(Vector((0, 0, -0.18)), Vector((0, 0, 1)), 0.2, 5)
    return b.build(f"proto_gyp_{seed}", col)


def blade(seed: int, col) -> bpy.types.Object:
    """Long, narrow arching leaf: base at the origin, runs along +Y, arches down (−Z)."""
    r = rng(seed)
    Lb = 0.5 * r.uniform(0.85, 1.2)
    Wb = 0.03 * r.uniform(0.8, 1.2)
    arch = r.uniform(0.35, 0.6)
    twist = r.uniform(-0.5, 0.5)
    b = MeshBuilder()

    def pt(u, v):
        across = (u * 2 - 1) * Wb / 2 * math.sin(math.pi * (0.06 + 0.94 * v)) ** 0.6
        y = Lb * v
        z = -arch * Lb * v * v
        a = twist * v
        fold = 0.004 * (1 - (u * 2 - 1) ** 2)           # shallow midrib fold
        return (across * math.cos(a), y, z + across * math.sin(a) + fold)

    b.grid(pt, 2, 16, M.get("leaf"))
    return b.build(f"proto_blade_{seed}", col)


# ------------------------------------------------------------------ arrangements
class Protos:
    def __init__(self, col):
        self.anthurium = [anthurium(s, col) for s in (1, 2, 3)]
        self.rose = [rose(s, col, o) for s, o in ((11, 1.0), (12, 0.85), (13, 0.65), (14, 0.95))]
        self.pampas = [pampas(s, col) for s in (21, 22)]
        self.fern = [fern(s, col) for s in (31, 32, 33)]
        self.gyp = [gyp(s, col) for s in (41, 42, 43)]
        self.blade = [blade(s, col) for s in (51, 52, 53)]


def _place(proto, col, loc: Vector, rot: Quaternion, scale: float, name: str):
    ob = bpy.data.objects.new(name, proto.data)
    ob.location = loc
    ob.rotation_mode = "QUATERNION"
    ob.rotation_quaternion = rot
    ob.scale = (scale,) * 3
    return link(ob, col)


def _orient(normal: Vector, r, tilt=0.25) -> Quaternion:
    n = (normal + Vector((r.uniform(-tilt, tilt), r.uniform(-tilt, tilt), r.uniform(-tilt, tilt)))).normalized()
    q = Vector((0, 0, 1)).rotation_difference(n)
    return q @ Quaternion((0, 0, 1), r.uniform(0, 2 * math.pi))


def fib_dome(n: int, zmin: float):
    """Fibonacci points on the unit sphere with z >= zmin."""
    out = []
    golden = math.pi * (3 - 5 ** 0.5)
    for i in range(n):
        z = 1 - (1 - zmin) * (i + 0.5) / n
        rr = math.sqrt(max(0, 1 - z * z))
        a = i * golden
        out.append(Vector((rr * math.cos(a), rr * math.sin(a), z)))
    return out


def arrangement(protos: Protos, col, centre: Vector, radius: float, seed: int, density: float = 1.0,
                rim_z: float | None = None):
    """Dense dome of anthuriums + roses with pampas spikes, fern skirt and gypsophila fill."""
    r = rng(seed)
    R = radius
    sq = Vector((1.0, 0.82, 0.78))   # slightly shallow front-to-back, lower than wide
    pts = fib_dome(int(380 * density * (R / 0.55) ** 2), -0.35)
    placed = 0
    for i, n in enumerate(pts):
        k = r.random()
        pos = centre + Vector((n.x * R * sq.x, n.y * R * sq.y, n.z * R * sq.z))
        if k < 0.58:
            p = r.choice(protos.rose)
            _place(p, col, pos + n * r.uniform(-0.02, 0.01), _orient(n, r), r.uniform(0.85, 1.15), f"rose_{seed}_{i}")
        elif k < 0.82:
            p = r.choice(protos.anthurium)
            _place(p, col, pos + n * r.uniform(0.01, 0.05), _orient(n, r, 0.45), r.uniform(0.9, 1.2), f"anth_{seed}_{i}")
        else:
            p = r.choice(protos.gyp)
            _place(p, col, pos - n * 0.02, _orient(n, r, 0.3), r.uniform(0.6, 0.9), f"gyp_{seed}_{i}")
        placed += 1
    # Inner body so gaps read as shadowed foliage, not empty space.
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12, radius=1, location=centre)
    core = bpy.context.object
    for c in core.users_collection:
        c.objects.unlink(core)
    link(core, col)
    core.name = f"core_{seed}"
    core.scale = (R * sq.x * 0.74, R * sq.y * 0.74, R * sq.z * 0.74)
    core.data.materials.append(M.get("foliage_core"))
    # Pampas spikes from the core, out and up.
    for i in range(int(10 * density * R / 0.55)):
        a = r.uniform(0, 2 * math.pi)
        d = Vector((math.cos(a), math.sin(a) * 0.7, r.uniform(0.6, 1.6))).normalized()
        stem, plume = r.choice(protos.pampas)
        q = Vector((0, 0, 1)).rotation_difference(d)
        base = centre + d * R * 0.75
        s = r.uniform(0.9, 1.25) * (R / 0.55) ** 0.5
        _place(stem, col, base, q, s, f"pampasS_{seed}_{i}")
        _place(plume, col, base, q, s, f"pampasP_{seed}_{i}")
    # Fern skirt around the lower rim, drooping outward.
    zr = rim_z if rim_z is not None else -0.45
    for i in range(int(16 * density * R / 0.55)):
        a = 2 * math.pi * i / int(16 * density * R / 0.55) + r.uniform(-0.2, 0.2)
        out = Vector((math.cos(a), math.sin(a), 0))
        base = centre + Vector((out.x * R * 0.6, out.y * R * 0.5, zr * R))
        # local +Y of the frond → outward, frond plane roughly horizontal
        q = Vector((0, 1, 0)).rotation_difference(out)
        q = q @ Quaternion((0, 1, 0), r.uniform(-0.4, 0.4))
        _place(r.choice(protos.fern), col, base, q, r.uniform(0.85, 1.2) * (R / 0.55) ** 0.6, f"fern_{seed}_{i}")
    return placed


def gyp_vase(protos: Protos, col, mouth: Vector, seed: int, count: int = 16, spread: float = 0.12):
    r = rng(seed)
    for i in range(count):
        a = r.uniform(0, 2 * math.pi)
        d = Vector((math.cos(a) * r.uniform(0.2, 0.9), math.sin(a) * r.uniform(0.2, 0.9), 1)).normalized()
        q = Vector((0, 0, 1)).rotation_difference(d) @ Quaternion((0, 0, 1), r.uniform(0, 6.3))
        _place(r.choice(protos.gyp), col, mouth + d * 0.13, q, r.uniform(0.75, 1.0) * spread / 0.12, f"nsgyp_{seed}_{i}")


def upright(protos: Protos, col, mouth: Vector, height: float, radius: float, seed: int, density: float = 1.0) -> int:
    """Tall upright arrangement rising out of a short vase (teardrop column), with greenery and
    pampas cascading over the rim so it reads as planted in the vase, not perched on it.

    mouth: centre of the vase mouth. height: from the mouth to the top. radius: widest half-width.
    """
    r = rng(seed)
    H, R = height, radius
    mouth_r = R * 0.42

    def prof(t):                      # half-width of the teardrop at height fraction t
        return mouth_r + (R - mouth_r) * math.sin(math.pi * min(1.0, t / 0.62) / 2) ** 0.8 if t < 0.62 else \
            R * math.cos((t - 0.62) / 0.38 * math.pi / 2) ** 0.55

    # Blooms over the teardrop surface (area-weighted rows, golden-angle around).
    n = int(240 * density * (R / 0.33) * (H / 0.85))
    golden = math.pi * (3 - 5 ** 0.5)
    placed = 0
    for i in range(n):
        t = 0.06 + 0.94 * ((i + 0.5) / n) ** 0.85
        a = i * golden + r.uniform(-0.1, 0.1)
        w = prof(t)
        dw = (prof(min(1, t + 0.02)) - prof(max(0, t - 0.02))) / (0.04 * H)
        nrm = Vector((math.cos(a), math.sin(a), -dw)).normalized()
        if t > 0.9:
            nrm = (nrm + Vector((0, 0, (t - 0.9) * 8))).normalized()
        pos = mouth + Vector((w * math.cos(a), w * math.sin(a), t * H))
        k = r.random()
        if k < 0.38:
            _place(r.choice(protos.anthurium), col, pos + nrm * r.uniform(0.0, 0.03), _orient(nrm, r, 0.4),
                   r.uniform(0.95, 1.2), f"anth_{seed}_{i}")
        elif k < 0.78:
            _place(r.choice(protos.rose), col, pos + nrm * r.uniform(-0.015, 0.01), _orient(nrm, r),
                   r.uniform(0.85, 1.1), f"rose_{seed}_{i}")
        else:
            _place(r.choice(protos.gyp), col, pos - nrm * 0.02, _orient(nrm, r, 0.3), r.uniform(0.55, 0.8), f"gyp_{seed}_{i}")
        placed += 1
    # Inner body: shadowed foliage glimpsed between blooms, running down into the vase mouth.
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12, radius=1, location=mouth + Vector((0, 0, H * 0.42)))
    core = bpy.context.object
    for c in core.users_collection:
        c.objects.unlink(core)
    link(core, col)
    core.name = f"core_{seed}"
    core.scale = (R * 0.62, R * 0.62, H * 0.44)
    core.data.materials.append(M.get("foliage_core"))
    # Greenery spilling over the rim: long blades and ferns, outward and down, a few rising at the back.
    nb = int(32 * density * R / 0.33)
    for i in range(nb):
        a = 2 * math.pi * i / nb + r.uniform(-0.25, 0.25)
        out = Vector((math.cos(a), math.sin(a), 0))
        down = r.uniform(0.15, 0.75) if i % 5 else -r.uniform(0.6, 1.1)     # every 5th rises
        d = (out + Vector((0, 0, -down))).normalized()
        q = Vector((0, 1, 0)).rotation_difference(d) @ Quaternion((0, 1, 0), r.uniform(-0.4, 0.4))
        base = mouth + out * mouth_r * 0.9 + Vector((0, 0, r.uniform(0.0, 0.06) + (0.25 * H if down < 0 else 0)))
        _place(r.choice(protos.blade), col, base, q, r.uniform(0.8, 1.15) * (H / 0.85) ** 0.6, f"blade_{seed}_{i}")
    nf = int(13 * density * R / 0.33)
    for i in range(nf):
        a = 2 * math.pi * (i + 0.5) / nf + r.uniform(-0.3, 0.3)
        out = Vector((math.cos(a), math.sin(a), 0))
        q = Vector((0, 1, 0)).rotation_difference(out) @ Quaternion((0, 1, 0), r.uniform(-0.4, 0.4))
        _place(r.choice(protos.fern), col, mouth + out * mouth_r + Vector((0, 0, 0.04)), q,
               r.uniform(0.95, 1.25) * (H / 0.85) ** 0.6, f"fern_{seed}_{i}")
    # Pampas: sprays sweeping out and down at the base, a few standing up out of the top.
    npm = int(15 * density * R / 0.33)
    for i in range(npm):
        a = 2 * math.pi * i / npm + r.uniform(-0.3, 0.3)
        out = Vector((math.cos(a), math.sin(a), 0))
        if i % 3 == 2:
            d = (out * 0.45 + Vector((0, 0, 1))).normalized()
            base = mouth + Vector((0, 0, H * 0.55)) + out * R * 0.4
        else:
            d = (out + Vector((0, 0, -r.uniform(0.1, 0.6)))).normalized()
            base = mouth + out * mouth_r * 0.8 + Vector((0, 0, 0.05))
        q = Vector((0, 0, 1)).rotation_difference(d)
        stem, plume = r.choice(protos.pampas)
        s_ = r.uniform(0.95, 1.3) * (H / 0.85) ** 0.6
        _place(stem, col, base + d * 0.38 * s_, q, s_, f"pampasS_{seed}_{i}")
        _place(plume, col, base + d * 0.38 * s_, q, s_, f"pampasP_{seed}_{i}")
    return placed
