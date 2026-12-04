"""Builds the whole stage from blender/layout.json (no hand-edited .blend is the source).

    python blender/build_scene.py [--preview]   → blender/out/scene.blend

--preview lowers rug/flower density for fast look-dev iterations.
"""
from __future__ import annotations

import math
import sys
import time
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

sys.path.insert(0, str(Path(__file__).parent))
import materials as M  # noqa: E402
from cloth_sim import ensure_swags  # noqa: E402
from common import (GENERATED, OUT, ROOT, L, L_dir, box, collection, grid, hex_rgba, kelvin_rgb, lathe,  # noqa: E402
                    link, load_layout, look_at, mesh_object, ray_visibility, reset_scene, scene_inputs_hash)
import flowers as F  # noqa: E402

PREVIEW = "--preview" in sys.argv


# ----------------------------------------------------------------------------- room
def build_room(lay, col):
    o = lay["objects"]
    f = o["floor"]
    v, fa, uv = grid(4, 4, f["size"][0], f["size"][2])
    floor = mesh_object("floor", v, fa, col, smooth=False, mat=M.get("floor"), uvs=uv)
    floor.location = L(f["pos"]) + Vector((0, 0, 0.01))
    for name, mat in (("wallL", "wall"), ("wallR", "wall"), ("ceiling", "ceiling")):
        w = o[name]
        sx, sy, sz = w["size"]
        ob = box(name, (sx, sz, sy), col, M.get(mat), bevel=0)
        ob.location = L(w["pos"])
        # The window (gobo) is notionally cut into these surfaces: they must not block the key sun.
        ray_visibility(ob, shadow=False)


def build_backdrop(lay, col):
    """Floor-to-ceiling pleats with irregular depth, pooling slightly at the floor."""
    c = lay["objects"]["backdrop"]
    W, H, _ = c["size"]
    pleats = c["pleats"]
    nx, nz = pleats * 12, 60
    rs = np.random.default_rng(3)
    jitter = np.cumsum(rs.normal(0, 0.06, nx + 1))
    jitter -= np.linspace(jitter[0], jitter[-1], nx + 1)
    verts, faces, uvs = [], [], []
    for j in range(nz + 1):
        t = j / nz                      # 0 floor → 1 top
        for i in range(nx + 1):
            u = i / nx
            x = (u - 0.5) * W
            ph = u * pleats * 2 * math.pi + jitter[i]
            amp = 0.05 * (1 + 0.3 * math.sin(u * 17.0) + 0.2 * math.sin(u * 5.3 + 1)) * (1 + 0.35 * (1 - t) ** 3)
            depth = amp * (math.sin(ph) + 0.25 * math.sin(2 * ph + 0.7))
            pool = -0.07 * max(0, 0.04 - t) / 0.04          # hem kicks forward at the floor
            verts.append((x, depth + pool, t * H))
            uvs.append((u * W / 2, t * H / 2))
    w = nx + 1
    for j in range(nz):
        for i in range(nx):
            a = j * w + i
            faces.append((a, a + 1, a + w + 1, a + w))
    ob = mesh_object("backdrop", verts, faces, col, mat=M.get("curtain"), uvs=uvs)
    p = L(c["pos"])
    ob.location = Vector((p.x, p.y, 0.0))
    s = ob.modifiers.new("Solidify", "SOLIDIFY")
    s.thickness = 0.004
    s.offset = 1
    sub = ob.modifiers.new("Subsurf", "SUBSURF")
    sub.levels = 0
    sub.render_levels = 1
    return ob


def build_valance(lay, col):
    """Straight, softly pleated satin band across the top: a clean top edge on tall (phone) framings."""
    c = lay["objects"].get("valance")
    if not c:
        return None
    W, H, _ = c["size"]
    pleats = c["pleats"]
    nx, nz = pleats * 10, 12
    verts, faces, uvs = [], [], []
    for j in range(nz + 1):
        t = j / nz                      # 0 hem → 1 top
        for i in range(nx + 1):
            u = i / nx
            ph = u * pleats * 2 * math.pi
            depth = 0.022 * (0.6 + 0.4 * t) * math.sin(ph) + 0.006 * math.sin(2 * ph + 0.5)
            hem = 0.012 * (1 - t) ** 6 * math.sin(u * 23.0)   # the hem undulates very slightly
            verts.append(((u - 0.5) * W, depth, t * H - H / 2 + hem))
            uvs.append((u * W / 2, t * H / 2))
    w = nx + 1
    faces = [(j * w + i, j * w + i + 1, (j + 1) * w + i + 1, (j + 1) * w + i) for j in range(nz) for i in range(nx)]
    ob = mesh_object("valance", verts, faces, col, mat=M.get("curtain"), uvs=uvs)
    ob.location = L(c["pos"])
    s = ob.modifiers.new("Solidify", "SOLIDIFY")
    s.thickness = 0.004
    s.offset = 1
    # Rolled hem: a soft tube along the bottom edge.
    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.014, depth=W, location=ob.location + Vector((0, 0.004, -H / 2)),
                                        rotation=(0, math.radians(90), 0))
    hem = bpy.context.object
    for cc in hem.users_collection:
        cc.objects.unlink(hem)
    link(hem, col)
    hem.name = "valance_hem"
    hem.data.materials.append(M.get("curtain"))
    hem.data.shade_smooth()
    return ob


def build_swags(lay, col):
    caches = ensure_swags(lay)
    for name, path in caches.items():
        d = np.load(path)
        co, faces, uv = d["co"], d["faces"], d["uv"]
        ob = mesh_object(name, co.tolist(), faces.tolist(), col, mat=M.get("swag"), uvs=[tuple(x) for x in uv])
        s = ob.modifiers.new("Solidify", "SOLIDIFY")
        s.thickness = 0.003
        sub = ob.modifiers.new("Subsurf", "SUBSURF")
        sub.levels = 0
        sub.render_levels = 1
        # Gathered bundles hiding the pinned ends at each top corner.
        o = lay["objects"][name]
        for side in (-1, 1):
            p = L(o["pos"]) + Vector((side * o["span"] / 2, 0, -0.06))
            bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=4, radius=0.13, location=p)
            k = bpy.context.object
            for cc in k.users_collection:
                cc.objects.unlink(k)
            link(k, col)
            k.name = f"{name}_gather_{'L' if side < 0 else 'R'}"
            k.scale = (0.9, 0.7, 1.2)
            dsp = k.modifiers.new("Displace", "DISPLACE")
            tex = bpy.data.textures.new(f"{k.name}_tex", "CLOUDS")
            tex.noise_scale = 0.05
            dsp.texture = tex
            dsp.strength = 0.06
            k.data.materials.append(M.get("swag"))
            k.data.shade_smooth()


def build_rug(lay, col):
    """Rug base + shag fibres as hair curves (clumped yarns leaning every which way)."""
    r = lay["objects"]["rug"]
    sx, sy, sz = r["size"]
    v, fa, uv = grid(60, 40, sx, sz)
    base = mesh_object("rug", v, fa, col, smooth=False, mat=M.get("rug_base"), uvs=uv)
    base.location = L(r["pos"]) + Vector((0, 0, 0.012))
    density = 1800 if PREVIEW else 6500          # yarn clumps per m²
    nclump = int(sx * sz * density)
    per = 7
    P = 5
    rs = np.random.default_rng(11)
    cx = rs.uniform(-sx / 2, sx / 2, nclump)
    cy = rs.uniform(-sz / 2, sz / 2, nclump)
    lean_az = rs.uniform(0, 2 * np.pi, nclump)
    lean = rs.uniform(0.2, 0.8, nclump)               # high pile: fluffier, more upright yarns
    ln = rs.uniform(0.05, 0.085, nclump)
    n = nclump * per
    ox = np.repeat(cx, per) + rs.normal(0, 0.0022, n)
    oy = np.repeat(cy, per) + rs.normal(0, 0.0022, n)
    az = np.repeat(lean_az, per) + rs.normal(0, 0.25, n)
    le = np.repeat(lean, per)
    L_ = np.repeat(ln, per) * rs.uniform(0.85, 1.1, n)
    twist = rs.uniform(0, 2 * np.pi, n)
    pts = np.zeros((n, P, 3), np.float32)
    for i in range(P):
        s = i / (P - 1)
        rise = np.sin(s * np.pi / 2 * (1.25 - 0.55 * le))
        horiz = s * le * 0.75
        curl = 0.003 * np.sin(twist + s * 5.0) * s
        pts[:, i, 0] = ox + (np.cos(az) * horiz) * L_ + curl
        pts[:, i, 1] = oy + (np.sin(az) * horiz) * L_ + curl
        pts[:, i, 2] = 0.004 + rise * L_ * (1 - 0.35 * le)
    cv = bpy.data.hair_curves.new("rug_fibres")
    cv.add_curves([P] * n)
    cv.attributes["position"].data.foreach_set("vector", pts.ravel())
    if "radius" not in cv.attributes:
        cv.attributes.new("radius", "FLOAT", "POINT")
    cv.attributes["radius"].data.foreach_set("value", np.tile(np.linspace(0.0013, 0.0006, P, dtype=np.float32), n))
    cv.materials.append(M.get("rug_fibre"))
    fib = link(bpy.data.objects.new("rug_fibres", cv), col)
    fib.location = base.location
    print(f"  rug: {n:,} fibres")
    return base, fib


# ----------------------------------------------------------------------------- vases
# Short floor vase: foot, gently flaring body, rolled lip, inner wall going down into the mouth.
VASE_PROFILE = [(0.0, 0.0), (0.78, 0.0), (0.84, 0.015), (0.8, 0.05), (0.83, 0.2), (0.9, 0.5), (0.98, 0.8),
                (1.03, 0.93), (1.06, 0.975), (1.03, 1.0), (0.95, 0.995), (0.9, 0.95), (0.86, 0.7)]


def vase(name, o, col):
    H, R = o["height"], o["radius"]
    v, f, uv = lathe([(r * R, h * H) for r, h in VASE_PROFILE], 72)
    ob = mesh_object(name, v, f, col, mat=M.get("urn"), uvs=uv)
    ob.location = L(o["pos"])
    sub = ob.modifiers.new("Subsurf", "SUBSURF")
    sub.levels = 0
    sub.render_levels = 2
    return ob


def photo_flowers(name, f, v, cam_pos, col):
    """A stand's arrangement: the cut-out photo (assets/flowers, see tools/flower_cutout.py) on a
    card standing in the vase, turned to face the stage camera. Same card as the web runtime
    (photoFlowers.ts), which turns it toward the live camera. Emissive so it keeps the photo's
    look; it casts shadows into the bakes but adds no light of its own."""
    img = bpy.data.images.load(str(ROOT / "web/public/scene" / f["image"]), check_existing=True)
    w_px, h_px = img.size
    W = f["width"]
    Hc = W * h_px / w_px
    u0, v0 = f["centreU"], f["mouthV"]          # the photo's vase mouth: u from the left, v from the top
    if f.get("flip"):
        u0 = 1 - u0
    # Plane in its own frame (x right, z up), the mouth point at the origin.
    x0, x1 = -u0 * W, (1 - u0) * W
    z0, z1 = -(1 - v0) * Hc, v0 * Hc
    uv = [(0, 0), (1, 0), (1, 1), (0, 1)]
    if f.get("flip"):
        uv = [(1 - a, b) for a, b in uv]
    me = bpy.data.meshes.new(name)
    me.from_pydata([(x0, 0, z0), (x1, 0, z0), (x1, 0, z1), (x0, 0, z1)], [], [(0, 1, 2, 3)])
    lay_uv = me.uv_layers.new(name="UVMap")
    for i, lp in enumerate(me.loops):
        lay_uv.data[i].uv = uv[lp.vertex_index]
    ob = bpy.data.objects.new(name, me)
    col.objects.link(ob)
    mouth = L(f["pos"])
    to_cam = Vector((cam_pos.x - mouth.x, cam_pos.y - mouth.y, 0)).normalized()
    ob.rotation_euler = (0, 0, math.atan2(to_cam.x, -to_cam.y))   # local -y faces the camera, +x to its right
    ob.location = mouth + to_cam * (v["radius"] * 0.6)      # leaves hang in front of the vase
    m = bpy.data.materials.get("photo_" + f["image"]) or _photo_material("photo_" + f["image"], img)
    me.materials.append(m)
    ray_visibility(ob, camera=True, diffuse=False, glossy=False, transmission=False, shadow=True, scatter=False)
    return ob


def _photo_material(name, img):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for nd in list(nt.nodes):
        if nd.type != "OUTPUT_MATERIAL":
            nt.nodes.remove(nd)
    ti = nt.nodes.new("ShaderNodeTexImage")
    ti.image = img
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = PHOTO_FLOWER_EXPOSURE
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(ti.outputs["Color"], em.inputs["Color"])
    nt.links.new(ti.outputs["Alpha"], mix.inputs["Fac"])
    nt.links.new(tr.outputs["BSDF"], mix.inputs[1])
    nt.links.new(em.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], nt.nodes["Material Output"].inputs["Surface"])
    return m


PHOTO_FLOWER_EXPOSURE = 0.9     # = photoFlowers.ts EXPOSURE


def build_flowers(lay, col):
    o = lay["objects"]
    proto_col = collection("flower_protos")
    proto_col.hide_render = True
    proto_col.hide_viewport = True
    protos = F.Protos(proto_col)
    cam = L(lay["shots"]["S2"]["pos"])
    for vs, flw in (("standFL_vase", "standFL_flw"), ("standFR_vase", "standFR_flw"),
                    ("rearL_vase", "rearL_flw"), ("rearR_vase", "rearR_flw")):
        vase(vs, o[vs], col)
        photo_flowers(flw, o[flw], o[vs], cam, col)
    print("  arrangements: 4 photo stands")
    return protos


def hash_name(s: str) -> int:
    return sum(map(ord, s)) * 131 % 10007


# ----------------------------------------------------------------------------- nightstand set
def build_nightstand(lay, col, protos):
    o = lay["objects"]
    ns = o["nightstand"]
    c = L(ns["pos"])
    w, h, d = ns["size"]                 # layout x, y(height), z(depth)
    top_z = c.z + h / 2
    body = box("ns_body", (w, d, h), col, M.get("paint"), bevel=0.008)
    body.location = c
    top = box("ns_top", (w + 0.02, d + 0.02, 0.025), col, M.get("paint"), bevel=0.008)
    top.location = Vector((c.x, c.y, top_z + 0.0125))
    surface = top_z + 0.025
    # Two drawers with a shadow gap, each with a round wooden knob.
    dh = (h - 0.05) / 2
    for k in range(2):
        z = c.z - h / 2 + 0.02 + dh / 2 + k * (dh + 0.01)
        fr = box(f"ns_drawer{k}", (w - 0.04, 0.018, dh), col, M.get("paint"), bevel=0.006)
        fr.location = Vector((c.x, c.y - d / 2 - 0.006, z))
        bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=0.017,
                                             location=(c.x, c.y - d / 2 - 0.03, z))
        kn = bpy.context.object
        for cc in kn.users_collection:
            cc.objects.unlink(kn)
        link(kn, col)
        kn.name = f"ns_knob{k}"
        kn.scale = (1, 0.8, 1)
        kn.data.materials.append(M.get("wood"))
        kn.data.shade_smooth()
    # Splayed tapered legs.
    leg_h = c.z - h / 2
    for ix in (-1, 1):
        for iy in (-1, 1):
            prof = [(0.0, 0.0), (0.011, 0.0), (0.013, 0.01), (0.017, leg_h * 0.9), (0.019, leg_h), (0.0, leg_h)]
            v, f, uv = lathe(prof, 20)
            leg = mesh_object(f"ns_leg{ix}{iy}", v, f, col, mat=M.get("wood"), uvs=uv)
            top_pt = Vector((c.x + ix * (w / 2 - 0.045), c.y + iy * (d / 2 - 0.045), 0))
            leg.location = top_pt + Vector((ix * 0.025, iy * 0.025, 0))
            leg.rotation_euler = (-iy * math.radians(7), ix * math.radians(7), 0)
    # Round matte vase with dried gypsophila.
    vo = o["ns_vase"]
    vp = L(vo["pos"])
    prof = [(0.0, 0.0), (0.035, 0.0), (0.055, 0.03), (0.066, 0.065), (0.058, 0.1), (0.03, 0.125), (0.024, 0.135),
            (0.028, 0.142), (0.022, 0.14)]
    v, f, uv = lathe(prof, 48)
    vase = mesh_object("ns_vase", v, f, col, mat=M.get("ceramic_matte"), uvs=uv)
    vase.location = Vector((vp.x, vp.y, surface))
    vs = vase.modifiers.new("Subsurf", "SUBSURF")
    vs.levels, vs.render_levels = 0, 2
    F.gyp_vase(protos, col, Vector((vp.x, vp.y, surface + 0.14)), seed=5, count=10 if PREVIEW else 18)
    # Two stacked books.
    bo = o["ns_books"]
    bp = L(bo["pos"])
    for k, (sz, mat, rot) in enumerate((((0.16, 0.22, 0.028), "book_a", 4), ((0.145, 0.2, 0.022), "book_b", -7))):
        z0 = surface + (0 if k == 0 else 0.028)
        cover = box(f"book{k}", sz, col, M.get(mat), bevel=0.003)
        cover.location = Vector((bp.x, bp.y, z0 + sz[2] / 2))
        cover.rotation_euler = (0, 0, math.radians(rot))
        pages = box(f"book{k}_pages", (sz[0] - 0.006, sz[1] - 0.01, sz[2] - 0.005), col, M.get("pages"), bevel=0.0)
        pages.location = cover.location + Vector((0.004, 0, 0))
        pages.rotation_euler = cover.rotation_euler
    return surface


def build_card(lay, col, surface: float):
    card = lay["card"]
    cw, chh = card["width"], card["height"]
    anchor = L(lay["anchors"]["card"])
    n = L_dir(lay["anchors"]["cardNormal"])
    up = Vector((0, 0, 1))
    x = up.cross(n).normalized()
    y = n.cross(x).normalized()
    basis = Matrix((x, y, n)).transposed().to_4x4()
    mw = Matrix.Translation(anchor) @ basis

    nx, ny = (127, 178) if PREVIEW else (254, 356)
    v, f, uv = grid(nx, ny, cw, chh)
    ob = mesh_object("card", v, f, col, smooth=True, uvs=uv)
    ob.matrix_world = mw
    img = bpy.data.images.load(str(GENERATED / "card_relief.png"))
    img.colorspace_settings.name = "Non-Color"
    tex = bpy.data.textures.new("card_relief", "IMAGE")
    tex.image = img
    tex.extension = "EXTEND"
    dsp = ob.modifiers.new("Relief", "DISPLACE")
    dsp.texture = tex
    dsp.texture_coords = "UV"
    dsp.strength = 0.0009
    dsp.mid_level = 0.0
    sol = ob.modifiers.new("Solidify", "SOLIDIFY")
    sol.thickness = 0.0008
    sol.offset = -1

    # Paper + (look-dev only) the runtime card text over the flat centre panel.
    mat = M.get("card_paper").copy()
    mat.name = "card_face_lookdev"
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    face = GENERATED / "lookdev_card_face.png"
    if face.exists():
        ti = nt.nodes.new("ShaderNodeTexImage")
        ti.image = bpy.data.images.load(str(face))
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.inputs[6].default_value = hex_rgba("#f8f4ea")
        nt.links.new(ti.outputs["Alpha"], mix.inputs["Factor"])
        nt.links.new(ti.outputs["Color"], mix.inputs[7])
        nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])
    ob.data.materials.append(mat)

    # Slotted wooden block: sits on the nightstand and holds the card's foot 8 mm deep.
    foot = anchor - y * (chh / 2)
    bh = max(0.012, foot.z - surface + 0.008)
    block = box("card_stand", (cw * 0.8, 0.034, bh), col, M.get("wood"), bevel=0.0025, segments=3)
    block.location = Vector((foot.x, foot.y, surface + bh / 2))
    block.rotation_euler = (0, 0, math.atan2(x.y, x.x))
    print(f"  card stand block {bh * 1000:.0f} mm tall")

    # Raking light that only reaches the card (light linking), so the raised border reads.
    rk = bpy.data.lights.new("card_rake", "AREA")
    rk.shape = "DISK"
    rk.size = 0.25
    rk.energy = 2.2
    rk.color = kelvin_rgb(4300)
    rake = link(bpy.data.objects.new("card_rake", rk), col)
    rake.location = anchor + (-x * 0.85 + y * 0.45 + n * 0.28).normalized() * 0.45
    look_at(rake, anchor)
    recv = bpy.data.collections.new("card_rake_receivers")   # not linked to the scene: a set, not a layer
    recv.objects.link(ob)
    rake.light_linking.receiver_collection = recv
    return ob


def build_couple_lookdev(lay, col):
    """Look-dev stand-in only: at runtime the couple is a per-couple billboard."""
    import json
    cdir = ROOT / "web/public/couples/adaeze-tobenna"
    cfg = json.loads((cdir / "config.json").read_text())["couple"]
    img = bpy.data.images.load(str(cdir / cfg["image"]))
    w_px, h_px = img.size
    Hm = cfg.get("heightM", 1.75)
    Wm = Hm * w_px / h_px
    v, f, uv = grid(1, 1, Wm, Hm)
    ob = mesh_object("couple_lookdev", v, f, col, smooth=False, uvs=uv)
    p = L(lay["couple"]["pos"])
    ob.location = Vector((p.x, p.y, Hm / 2))
    ob.rotation_euler = (math.radians(90), 0, 0)
    m = bpy.data.materials.new("couple_lookdev")
    m.use_nodes = True
    nt = m.node_tree
    for nd in list(nt.nodes):
        if nd.type != "OUTPUT_MATERIAL":
            nt.nodes.remove(nd)
    out = nt.nodes["Material Output"]
    ti = nt.nodes.new("ShaderNodeTexImage")
    ti.image = img
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = 0.85
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    # Same colour match as the runtime shader (couple.ts): exposure, temperature, saturation.
    e, t = 2 ** cfg.get("exposure", 0), cfg.get("temperature", 0)
    mul = nt.nodes.new("ShaderNodeMix")
    mul.data_type = "RGBA"
    mul.blend_type = "MULTIPLY"
    mul.inputs["Factor"].default_value = 1.0
    mul.inputs[7].default_value = (e * (1 + 0.12 * t), e, e * (1 - 0.12 * t), 1)
    hs = nt.nodes.new("ShaderNodeHueSaturation")
    hs.inputs["Saturation"].default_value = cfg.get("saturation", 1)
    nt.links.new(ti.outputs["Color"], mul.inputs[6])
    nt.links.new(mul.outputs[2], hs.inputs["Color"])
    nt.links.new(hs.outputs["Color"], em.inputs["Color"])
    nt.links.new(ti.outputs["Alpha"], mix.inputs["Fac"])
    nt.links.new(tr.outputs["BSDF"], mix.inputs[1])
    nt.links.new(em.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    ob.data.materials.append(m)
    ray_visibility(ob, camera=True, diffuse=False, glossy=False, transmission=False, shadow=False, scatter=False)
    return ob


# ----------------------------------------------------------------------------- light
def build_lights(lay, col):
    key_dir = L_dir(lay["anchors"]["keyLightDir"])          # direction the light travels
    patch = L((0.85, 1.3, -2.95))                             # where the window patch lands (curtain, above-right of the couple)
    warm = kelvin_rgb(4500)

    # Key: sun through a window (the gobo) → crisp-but-soft diagonal streaks.
    sun_d = bpy.data.lights.new("key_sun", "SUN")
    sun_d.energy = 4.0
    sun_d.color = warm
    sun_d.angle = math.radians(1.4)
    sun = link(bpy.data.objects.new("key_sun", sun_d), col)
    sun.location = patch - key_dir * 6
    look_at(sun, patch)

    # Gobo: a window wall upstream of the stage, seen only by shadow rays.
    build_gobo(col, patch, key_dir)

    # Soft companion from the same side so the shadowed areas still read as lit by the window.
    area_d = bpy.data.lights.new("key_soft", "AREA")
    area_d.shape = "RECTANGLE"
    area_d.size, area_d.size_y = 3.0, 3.0
    area_d.energy = 900
    area_d.color = warm
    area = link(bpy.data.objects.new("key_soft", area_d), col)
    area.location = patch - key_dir * 7.5
    look_at(area, patch)

    # Fill: dim, broad, cool, from front left.
    fill_d = bpy.data.lights.new("fill", "AREA")
    fill_d.shape = "RECTANGLE"
    fill_d.size, fill_d.size_y = 4.0, 3.0
    fill_d.energy = 560
    fill_d.color = kelvin_rgb(6500)
    fill = link(bpy.data.objects.new("fill", fill_d), col)
    fill.location = L((-4.0, 2.4, 5.0))
    look_at(fill, L((0, 1.1, -1.5)))

    # Ambient: uniform world colour.
    w = bpy.data.worlds.new("world")
    w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = hex_rgba("#ddd8d0")    # bright, airy ambient (high-key look)
    bg.inputs["Strength"].default_value = 0.9
    bpy.context.scene.world = w


def build_gobo(col, patch: Vector, key_dir: Vector):
    """Window: wall with a 3×4-pane opening (mullions) and a few leafy sprigs, tilted for diagonal streaks."""
    dist = 3.6
    centre = patch - key_dir * dist
    zc = key_dir                                            # plane normal along the light
    up = Vector((0, 0, 1))
    xa = up.cross(zc).normalized()
    ya = zc.cross(xa).normalized()
    tilt = math.radians(14)
    xr = xa * math.cos(tilt) + ya * math.sin(tilt)
    yr = -xa * math.sin(tilt) + ya * math.cos(tilt)
    OW, OH = 1.1, 1.3                                       # opening
    bar = 0.075
    rects = []                                              # (x0, y0, x1, y1) in window-plane coords
    big = 12
    rects += [(-big, OH / 2, big, big), (-big, -big, big, -OH / 2), (-big, -OH / 2, -OW / 2, OH / 2), (OW / 2, -OH / 2, big, OH / 2)]
    for k in (1,):
        x = -OW / 2 + OW * k / 2
        rects.append((x - bar / 2, -OH / 2, x + bar / 2, OH / 2))
    for k in (1, 2):
        y = -OH / 2 + OH * k / 3
        rects.append((-OW / 2, y - bar / 2, OW / 2, y + bar / 2))
    verts, faces = [], []

    def to3(px, py):
        return tuple(centre + xr * px + yr * py)

    for x0, y0, x1, y1 in rects:
        b = len(verts)
        verts += [to3(x0, y0), to3(x1, y0), to3(x1, y1), to3(x0, y1)]
        faces.append((b, b + 1, b + 2, b + 3))
    # Leafy sprigs creeping in at the top corner of the window.
    rs = np.random.default_rng(4)
    for s in range(3):
        sx, sy = -OW / 2 + 0.05 + s * 0.2, OH / 2 - 0.03
        ang = -1.1 - s * 0.25
        for k in range(9):
            t = k / 8
            px = sx + math.cos(ang) * t * 0.6
            py = sy + math.sin(ang) * t * 0.6
            for side in (-1, 1):
                la = ang + side * 0.9 + rs.normal(0, 0.15)
                ln, wd = 0.1 * (1 - 0.4 * t), 0.04 * (1 - 0.4 * t)
                b = len(verts)
                tip = (px + math.cos(la) * ln, py + math.sin(la) * ln)
                mid = (px + math.cos(la) * ln * 0.5, py + math.sin(la) * ln * 0.5)
                perp = (-math.sin(la) * wd / 2, math.cos(la) * wd / 2)
                verts += [to3(px, py), to3(mid[0] + perp[0], mid[1] + perp[1]), to3(*tip), to3(mid[0] - perp[0], mid[1] - perp[1])]
                faces.append((b, b + 1, b + 2, b + 3))
    ob = mesh_object("gobo_window", verts, faces, col, smooth=False)
    ray_visibility(ob, camera=False, diffuse=False, glossy=False, transmission=False, shadow=True, scatter=False)
    return ob


# ----------------------------------------------------------------------------- cameras
def shot_cameras(lay, col, aspect=1.6):
    S = lay["shots"]
    A = lay["anchors"]
    cams = {}

    def make(name, pos, target, vfov, focus_pt, fstop):
        cd = bpy.data.cameras.new(name)
        cd.sensor_fit = "VERTICAL"
        cd.sensor_height = 24
        cd.angle_y = math.radians(vfov)
        cd.clip_start = 0.02
        cd.clip_end = 60
        cd.dof.use_dof = True
        cd.dof.focus_distance = (pos - focus_pt).length
        cd.dof.aperture_fstop = fstop
        ob = link(bpy.data.objects.new(name, cd), col)
        ob.location = pos
        look_at(ob, target)
        cams[name] = ob
        return ob

    couple = L(A["couple"])
    card = L(A["card"])
    make("CAM_S2", L(S["S2"]["pos"]), L(S["S2"]["target"]), S["S2"]["vfov"], couple, 4.0)
    make("CAM_S3", L(S["S3"]["pos"]), L(S["S3"]["target"]), S["S3"]["vfov"], card, 1.6)
    # S4: same framing maths as the runtime (card fills ~75% of the frame height).
    v4 = S["S4"]["vfov"]
    hv = math.radians(v4) / 2
    hh = math.atan(math.tan(hv) * aspect)
    dH = (lay["card"]["height"] / 2 / S["S4"]["fill"]) / math.tan(hv)
    dW = (lay["card"]["width"] / 2 / S["S4"]["fillWidth"]) / math.tan(hh)
    d = max(dH, dW)
    n = L_dir(A["cardNormal"])
    make("CAM_S4", card + n * d, card + Vector((0, 0, -0.004)), v4, card, 1.2)
    # Phone framing of the stage (portrait), for a sanity still.
    make("CAM_S2_phone", L(S["S2"]["pos"]), L(S["S2"]["target"]), 68.5, couple, 4.0)
    return cams


# ----------------------------------------------------------------------------- render settings
def render_settings():
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    cy = sc.cycles
    cy.device = "CPU"
    cy.samples = 96 if PREVIEW else 256
    cy.use_adaptive_sampling = True
    cy.adaptive_threshold = 0.02
    cy.use_denoising = True
    cy.denoiser = "OPENIMAGEDENOISE"
    cy.max_bounces = 8
    cy.diffuse_bounces = 3
    cy.glossy_bounces = 3
    cy.transmission_bounces = 6
    cy.transparent_max_bounces = 16
    cy.caustics_reflective = False
    cy.caustics_refractive = False
    cy.blur_glossy = 1.0
    cy.sample_clamp_indirect = 6
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Base Contrast"
    sc.view_settings.exposure = 0.0
    sc.render.film_transparent = False
    sc.render.resolution_x = 1280
    sc.render.resolution_y = 800


def main():
    t0 = time.time()
    lay = load_layout()
    ensure_swags(lay)          # simulates in its own scene, so run it before building
    reset_scene()
    col = collection("stage")
    lights = collection("lights")
    cams = collection("cameras")
    print("room…"); build_room(lay, col)
    print("backdrop…"); build_backdrop(lay, col)
    print("swags…"); build_swags(lay, col)
    print("valance…"); build_valance(lay, col)
    print("rug…"); build_rug(lay, col)
    print("flowers…"); protos = build_flowers(lay, col)
    print("nightstand…"); surface = build_nightstand(lay, col, protos)
    print("card…"); build_card(lay, col, surface)
    print("couple (look-dev)…"); build_couple_lookdev(lay, col)
    print("lights…"); build_lights(lay, lights)
    shot_cameras(lay, cams)
    render_settings()
    bpy.context.scene["inputs_hash"] = scene_inputs_hash()
    bpy.context.scene["preview"] = PREVIEW
    out = OUT / ("scene_preview.blend" if PREVIEW else "scene.blend")
    bpy.ops.wm.save_as_mainfile(filepath=str(out), compress=True)
    print(f"saved {out.relative_to(ROOT)} in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
