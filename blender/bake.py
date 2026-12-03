"""Cycles lighting bakes: chunked, resumable, hash-checked (SPEC 2.2, 3.2).

Every static group is baked to a linear HDR texture of its *combined* shading
(direct + indirect light, albedo, AO and the sheen the materials have), as seen
from the full-detail scene in blender/out/scene.blend. Each invocation does ONE
batch of samples for ONE task (a few minutes), adds it to an on-disk
accumulator, and exits, so a killed process loses at most one batch. Batches
use different seeds, so they average into a clean result; at each stage
boundary (128 then 512 samples by default) the average is denoised with OIDN
(albedo + normal guides) and written to assets/baked/.

    python blender/bake.py --status
    python blender/bake.py --next            # one batch of the most-behind task; exit 3 when all done
    python blender/bake.py --task backdrop   # one batch of a given task
    python blender/bake.py --finish backdrop # denoise + write output now
    python blender/bake.py --reset backdrop

A task is reset automatically when its inputs change (scene sources, layout
objects, task definition). Task kinds:

- tex:   objects are copied with modifiers applied (minus the ones listed in
         `strip`), joined into one export mesh with its own UV atlas, and baked.
- s2a:   high-detail source baked onto a low-poly export mesh (the card relief).
- ortho: top-down orthographic render (the shag rug: hair can't be baked onto
         a mesh), colour plus world-space normals for the runtime normal map.

Targets (export meshes + their bake UVs) are saved once per task in
blender/cache/bake/<task>/target.blend so every batch, and export.py later,
use identical geometry.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).parent))
from common import CACHE, OUT, ROOT, L, L_dir, load_layout, params_hash, scene_inputs_hash  # noqa: E402

BAKE_VERSION = 1
BAKED = ROOT / "assets" / "baked"
WORK = CACHE / "bake"
STAGES = (128, 512)
SCENE = OUT / "scene.blend"

NS_OBJECTS = ["ns_body", "ns_top", "ns_drawer0", "ns_drawer1", "ns_knob0", "ns_knob1",
              "ns_leg-1-1", "ns_leg-11", "ns_leg1-1", "ns_leg11", "ns_vase",
              "book0", "book0_pages", "book1", "book1_pages", "card_stand"]

TASKS: dict[str, dict] = {
    # Hero surfaces (2048, KTX2 UASTC at runtime).
    "backdrop": dict(kind="tex", objects=["backdrop"], size=(2048, 1024), strip=["SOLIDIFY", "SUBSURF"], uv="grid"),
    "drapes": dict(kind="tex", objects=["swagA", "swagB", "swagA_gather_L", "swagA_gather_R", "swagB_gather_L",
                                         "swagB_gather_R", "valance", "valance_hem"],
                   size=(2048, 2048), strip=["SOLIDIFY", "SUBSURF"], face="S2"),
    # Seen from 25° above the front (like the stage camera), not from straight above: from overhead the
    # gaps between fibres dominate and the rug reads 2–3× darker than in the stills.
    "rug": dict(kind="ortho", objects=["rug"], width=2048, elev=25),
    "card": dict(kind="s2a", source="card", size=(1024, 1440)),
    # Supporting surfaces (≤ 1024, ETC1S).
    "urns": dict(kind="tex", cull=True, objects=["standFL_vase", "standFR_vase", "rearL_vase", "rearR_vase"],
                 size=(1024, 1024), subsurf=1),
    "nightstand": dict(kind="tex", cull=True, objects=NS_OBJECTS, size=(1024, 1024), subsurf=1),
    "room": dict(kind="tex", cull=True, objects=["floor", "wallL", "wallR", "ceiling"], size=(512, 512)),
    # Flower arrangements: web-weight meshes with lighting in per-corner vertex colours.
    "flowers_FL": dict(kind="vcol", arrangement="standFL_flw"),
    "flowers_FR": dict(kind="vcol", arrangement="standFR_flw"),
    "flowers_rearL": dict(kind="vcol", arrangement="rearL_flw"),
    "flowers_rearR": dict(kind="vcol", arrangement="rearR_flw"),
    "flowers_ns": dict(kind="vcol", arrangement="ns_gyp"),
}


# ----------------------------------------------------------------------------- bookkeeping
def task_hash(name: str) -> str:
    extra = (Path(__file__).parent / "flower_export.py").read_bytes() if TASKS[name]["kind"] == "vcol" else b""
    return params_hash(scene_inputs_hash(), TASKS[name], BAKE_VERSION, extra)


def state_path(name: str) -> Path:
    return WORK / name / "state.json"


def load_state(name: str) -> dict:
    p = state_path(name)
    st = json.loads(p.read_text()) if p.exists() else {}
    h = task_hash(name)
    if st.get("hash") != h:
        if st:
            print(f"[{name}] inputs changed: resetting")
        for f in (WORK / name).glob("*"):
            f.unlink()
        st = {"hash": h, "spp": 0, "batches": [], "finished": 0}
    return st


def save_state(name: str, st: dict):
    (WORK / name).mkdir(parents=True, exist_ok=True)
    tmp = state_path(name).with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=1))
    tmp.replace(state_path(name))


def size_of(name: str) -> tuple[int, int]:
    t = TASKS[name]
    if t["kind"] == "vcol":
        return 0, 0
    if t["kind"] == "ortho":
        r = load_layout()["objects"]["rug"]["size"]
        k = math.sin(math.radians(t.get("elev", 90)))
        return t["width"], round(t["width"] * r[2] * k / r[0])
    return t["size"]


def batch_spp(name: str) -> int:
    """About 4 minutes per batch on 4 cores (~0.3 M samples/s): fewer samples for bigger textures."""
    if TASKS[name]["kind"] == "vcol":
        return 64                     # ~0.3–0.7 M corners: 1–3 minutes
    w, h = size_of(name)
    spp = 16 * (2048 * 2048) / (w * h)
    return int(max(8, min(128, 2 ** round(math.log2(spp)))))


def status():
    print(f"{'task':12s} {'size':>11s} {'spp':>5s} {'batch':>5s} {'done':>6s}  hash-ok")
    for n in TASKS:
        st = load_state(n)
        w, h = size_of(n)
        print(f"{n:12s} {w:5d}x{h:<5d} {st['spp']:5d} {batch_spp(n):5d} {st['finished']:6d}  "
              f"{'yes' if st['hash'] == task_hash(n) else 'no'}")


# ----------------------------------------------------------------------------- scene
def ensure_scene():
    """scene.blend must be the full-density build of the current sources."""
    need = scene_inputs_hash()
    ok = False
    if SCENE.exists():
        bpy.ops.wm.open_mainfile(filepath=str(SCENE))
        sc = bpy.context.scene
        ok = sc.get("inputs_hash") == need and not sc.get("preview", False)
    if not ok:
        import subprocess
        print("scene.blend is stale: rebuilding")
        subprocess.run([sys.executable, str(ROOT / "blender/build_scene.py")], check=True)
        bpy.ops.wm.open_mainfile(filepath=str(SCENE))


def prepare_env():
    """Bake environment: the look-dev couple is camera-only and goes; the card loses its look-dev text."""
    for n in ("couple_lookdev",):
        if n in bpy.data.objects:
            bpy.data.objects.remove(bpy.data.objects[n])
    if "card" in bpy.data.objects:
        # Plain paper: drop the look-dev text image (the runtime draws the text over the bake).
        for slot in bpy.data.objects["card"].material_slots:
            nt = slot.material.node_tree
            bsdf = nt.nodes.get("Principled BSDF")
            for n in [n for n in nt.nodes if n.type == "TEX_IMAGE"]:
                nt.nodes.remove(n)
            for lk in [lk for lk in nt.links if lk.to_socket == bsdf.inputs["Base Color"]]:
                nt.links.remove(lk)
            bsdf.inputs["Base Color"].default_value = (0.939, 0.905, 0.823, 1)   # #f8f4ea, linear
    sc = bpy.context.scene
    cy = sc.cycles
    cy.device = "CPU"
    cy.use_denoising = False
    cy.use_adaptive_sampling = False
    sc.render.bake.margin_type = "EXTEND"


def eval_copy(src, strip=(), subsurf=None):
    """Mesh copy of an object with its modifiers applied (except `strip`)."""
    saved = []
    for m in src.modifiers:
        if m.type in strip:
            saved.append((m, m.show_viewport))
            m.show_viewport = False
        elif m.type == "SUBSURF":
            saved.append((m, m.show_viewport, m.levels))
            m.levels = subsurf if subsurf is not None else m.render_levels
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(src.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
    for s in saved:
        s[0].show_viewport = s[1]
        if len(s) == 3:
            s[0].levels = s[2]
    me.transform(src.matrix_world)
    return me


def viewpoints() -> np.ndarray:
    """Every place the camera can be (Blender coords): shot poses, S2 drift extremes, flight paths."""
    lay = load_layout()
    S, A = lay["shots"], lay["anchors"]
    pts = [S["S0"]["pos"], *S["S1"]["via"], *S["S3"]["via"], S["S3"]["pos"]]
    x, y, z = S["S2"]["pos"]
    pts += [[x + dx, y + dy, z] for dx in (-0.5, 0, 0.5) for dy in (-0.1, 0.1)]
    c, n = np.array(A["card"]), np.array(A["cardNormal"]) / np.linalg.norm(A["cardNormal"])
    pts += [list(c + n * d) for d in (0.3, 0.5)]
    pts = np.array(pts, float)
    # Sample the straight segments between consecutive path points too.
    chain = [S["S0"]["pos"], *S["S1"]["via"], S["S2"]["pos"], *S["S3"]["via"], S["S3"]["pos"]]
    seg = [np.array(a) + (np.array(b) - np.array(a)) * t for a, b in zip(chain, chain[1:]) for t in np.linspace(0, 1, 6)]
    pts = np.vstack([pts, seg])
    return np.stack([pts[:, 0], -pts[:, 2], pts[:, 1]], 1)    # layout Y-up → Blender Z-up


def cull_unseen(me, tol=0.05) -> int:
    """Delete faces that point away from every camera viewpoint (backs, bottoms, outer wall faces)."""
    import bmesh
    vp = viewpoints()
    bm = bmesh.new()
    bm.from_mesh(me)
    dead = []
    for f in bm.faces:
        c = np.array(f.calc_center_median())
        d = vp - c
        d /= np.linalg.norm(d, axis=1, keepdims=True)
        if (d @ np.array(f.normal)).max() < -tol:
            dead.append(f)
    bmesh.ops.delete(bm, geom=dead, context="FACES")
    bm.to_mesh(me)
    bm.free()
    return len(dead)


def face_toward(me, shot: str) -> int:
    """Single-sided cloth: wind every face so its normal (the side the bake lights) points at the camera."""
    import bmesh
    p = load_layout()["shots"][shot]["pos"]
    cam = np.array([p[0], -p[2], p[1]])
    bm = bmesh.new()
    bm.from_mesh(me)
    flip = [f for f in bm.faces if np.dot(np.array(f.normal), cam - np.array(f.calc_center_median())) < 0]
    bmesh.ops.reverse_faces(bm, faces=flip)
    bm.to_mesh(me)
    bm.free()
    return len(flip)


def build_tex_target(name: str):
    t = TASKS[name]
    sc = bpy.context.scene
    objs = []
    for n in t["objects"]:
        src = bpy.data.objects[n]
        me = eval_copy(src, t.get("strip", ()), t.get("subsurf"))
        o = bpy.data.objects.new(f"BK_{n}", me)
        sc.collection.objects.link(o)
        objs.append(o)
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    if len(objs) > 1:
        bpy.ops.object.join()
    tgt = bpy.context.view_layer.objects.active
    tgt.name = f"BK_{name}"
    me = tgt.data
    me.name = f"BK_{name}"
    if t.get("cull"):
        print(f"[{name}] culled {cull_unseen(me)} faces no camera can see")
    if t.get("face"):
        print(f"[{name}] turned {face_toward(me, t['face'])} faces toward {t['face']}")
    uv = me.uv_layers.new(name="bake")
    me.uv_layers.active = uv
    w, h = t["size"]
    if t.get("uv") == "grid":
        # The source grid UVs are (u·W/2, t·H/2): rescale to 0–1 with a small border.
        src_uv = me.uv_layers[0].data
        a = np.empty(len(src_uv) * 2, np.float32)
        src_uv.foreach_get("uv", a)
        a = a.reshape(-1, 2)
        a = (a - a.min(0)) / (a.max(0) - a.min(0))
        pad = np.array([4 / w, 4 / h])
        a = pad + a * (1 - 2 * pad)
        uv.data.foreach_set("uv", a.ravel())
    else:
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.003, area_weight=0.0, scale_to_bounds=False)
        bpy.ops.uv.pack_islands(margin=6 / w, rotate=True, shape_method="CONCAVE")
        bpy.ops.object.mode_set(mode="OBJECT")
    return tgt


def build_s2a_target(name: str):
    """Flat export card at the displaced card's base plane (front face only)."""
    lay = load_layout()
    card = lay["card"]
    src = bpy.data.objects[TASKS[name]["source"]]
    cw, ch = card["width"], card["height"]
    nx, ny = 8, 11
    verts, faces, uvs = [], [], []
    for j in range(ny + 1):
        for i in range(nx + 1):
            verts.append(((i / nx - 0.5) * cw, (j / ny - 0.5) * ch, 0.0003))
    for j in range(ny):
        for i in range(nx):
            a = j * (nx + 1) + i
            faces.append((a, a + 1, a + nx + 2, a + nx + 1))
    me = bpy.data.meshes.new(f"BK_{name}")
    me.from_pydata(verts, [], faces)
    uv = me.uv_layers.new(name="bake")
    loops = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", loops)
    v = np.array(verts)[loops]
    uv.data.foreach_set("uv", np.stack([v[:, 0] / cw + 0.5, v[:, 1] / ch + 0.5], 1).ravel().astype(np.float32))
    me.transform(src.matrix_world)
    o = bpy.data.objects.new(f"BK_{name}", me)
    bpy.context.scene.collection.objects.link(o)
    return o


def save_target(name: str, tgt):
    p = WORK / name / "target.blend"
    p.parent.mkdir(parents=True, exist_ok=True)
    tgt["bake_task"] = name
    tgt["bake_hash"] = task_hash(name)
    bpy.data.libraries.write(str(p), {tgt}, fake_user=True, compress=True)


def load_target(name: str):
    p = WORK / name / "target.blend"
    if p.exists():
        with bpy.data.libraries.load(str(p)) as (src, dst):
            dst.objects = [f"BK_{name}"]
        tgt = dst.objects[0]
        if tgt.get("bake_hash") == task_hash(name):
            bpy.context.scene.collection.objects.link(tgt)
            return tgt
        bpy.data.objects.remove(tgt)
    t0 = time.time()
    kind = TASKS[name]["kind"]
    if kind == "vcol":
        import flower_export
        tgt, _ = flower_export.build_target(TASKS[name]["arrangement"], f"BK_{name}")
    else:
        tgt = build_s2a_target(name) if kind == "s2a" else build_tex_target(name)
    save_target(name, tgt)
    print(f"[{name}] target built in {time.time() - t0:.0f}s: {sum(len(p.vertices) - 2 for p in tgt.data.polygons):,} tris")
    return tgt


# ----------------------------------------------------------------------------- image helpers
def new_image(name, w, h):
    img = bpy.data.images.new(name, w, h, float_buffer=True, alpha=False)
    img.colorspace_settings.name = "Non-Color"
    return img


def pixels(img) -> np.ndarray:
    w, h = img.size
    a = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(a)
    return a.reshape(h, w, 4)[..., :3].copy()


def write_exr(path: Path, rgb: np.ndarray, half=True, codec="ZIP"):
    h, w, _ = rgb.shape
    img = bpy.data.images.new(path.stem, w, h, float_buffer=True, alpha=False)
    img.pixels.foreach_set(np.dstack([rgb, np.ones((h, w), np.float32)]).ravel())
    sc = bpy.context.scene
    st = sc.render.image_settings
    st.file_format = "OPEN_EXR"
    st.color_depth = "16" if half else "32"
    st.exr_codec = codec
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save_render(str(path), scene=sc)
    bpy.data.images.remove(img)


def read_exr(path: Path) -> np.ndarray:
    img = bpy.data.images.load(str(path))
    a = pixels(img)
    bpy.data.images.remove(img)
    return a


def attach_bake_image(tgt, img):
    for slot in tgt.material_slots:
        m = slot.material
        if m is None:
            continue
        nt = m.node_tree
        n = nt.nodes.get("BAKE_TARGET") or nt.nodes.new("ShaderNodeTexImage")
        n.name = "BAKE_TARGET"
        n.image = img
        nt.nodes.active = n


# ----------------------------------------------------------------------------- one batch
def bake_tex(name: str, st: dict, spp: int, seed: int) -> np.ndarray:
    t = TASKS[name]
    sc = bpy.context.scene
    tgt = load_target(name)
    w, h = size_of(name)
    if t["kind"] == "s2a":
        src = bpy.data.objects[t["source"]]
        # The flat target must not shadow or occlude the relief it is baked from.
        for a in ("visible_camera", "visible_diffuse", "visible_glossy", "visible_transmission",
                  "visible_shadow", "visible_volume_scatter"):
            setattr(tgt, a, False)
        m = bpy.data.materials.new(f"BK_{name}")
        m.use_nodes = True
        tgt.data.materials.append(m)
    else:
        for n in t["objects"]:
            bpy.data.objects[n].hide_render = True
    img = new_image(f"bake_{name}", w, h)
    attach_bake_image(tgt, img)
    bpy.ops.object.select_all(action="DESELECT")
    if t["kind"] == "s2a":
        src.select_set(True)
    tgt.select_set(True)
    bpy.context.view_layer.objects.active = tgt
    bk = sc.render.bake
    bk.margin = 8 if w >= 2048 else 4
    s2a = dict(use_selected_to_active=True, cage_extrusion=0.003, max_ray_distance=0.008) if t["kind"] == "s2a" else {}

    def run(kind, samples, **kw):
        sc.cycles.samples = samples
        bpy.ops.object.bake(type=kind, use_clear=True, target="IMAGE_TEXTURES", **s2a, **kw)
        return pixels(img)

    gdir = WORK / name
    if not (gdir / "albedo.exr").exists():
        bk.use_pass_direct, bk.use_pass_indirect, bk.use_pass_color = False, False, True
        write_exr(gdir / "albedo.exr", run("DIFFUSE", 4), half=True)
        bk.normal_space = "OBJECT"
        nrm = run("NORMAL", 4)
        write_exr(gdir / "normal.exr", nrm * 2 - 1, half=True)
    sc.cycles.seed = seed
    # The pass filter is shared with the DIFFUSE guide bake: set it explicitly for the beauty bake.
    bk.use_pass_direct = bk.use_pass_indirect = True
    bk.use_pass_diffuse = bk.use_pass_glossy = bk.use_pass_transmission = bk.use_pass_emit = True
    out = run("COMBINED", spp)
    if not np.isfinite(out).all() or out.max() <= 0:
        raise RuntimeError(f"[{name}] combined bake came back empty")
    return out


def ortho_camera(name: str):
    sc = bpy.context.scene
    r = load_layout()["objects"]["rug"]
    sx, _, sz = r["size"]
    c = L(r["pos"])
    cam_d = bpy.data.cameras.new("BK_rug_cam")
    cam_d.type = "ORTHO"
    e = math.radians(TASKS[name].get("elev", 90))
    cam_d.ortho_scale = sx                   # width spans the rug; height = depth · sin(elev)
    cam_d.sensor_fit = "HORIZONTAL"
    cam_d.clip_start = 0.1
    cam_d.clip_end = 10
    cam = bpy.data.objects.new("BK_rug_cam", cam_d)
    sc.collection.objects.link(cam)
    # Forward (0, cos e, −sin e): looking toward the back of the stage, tilted down by e. The image's
    # vertical axis is then linear in Blender Y, so the export UV (v = 0 at the back edge) is unchanged.
    fwd = Vector((0, math.cos(e), -math.sin(e)))
    cam.location = Vector((c.x, c.y, 0.013)) - fwd * 6.0
    cam.rotation_euler = (math.pi / 2 - e, 0, 0)
    sc.camera = cam
    w, h = size_of(name)
    sc.render.resolution_x, sc.render.resolution_y = w, h
    sc.render.resolution_percentage = 100
    sc.render.use_border = False
    sc.render.film_transparent = False
    # Only the rug is seen from above; everything else still casts shadows and bounces light.
    keep = {"rug", "rug_fibres"}
    for o in sc.objects:
        if o.type in ("MESH", "CURVES") and o.name not in keep:
            o.visible_camera = False
    return cam


def render_pass(path: Path, pass_name: str | None, samples: int, seed: int) -> np.ndarray:
    """Render the ortho view; `pass_name` routes a Render Layers pass through the compositor."""
    sc = bpy.context.scene
    vl = sc.view_layers[0]
    vl.use_pass_diffuse_color = True
    vl.use_pass_normal = True
    sc.cycles.samples = samples
    sc.cycles.seed = seed
    sc.render.use_compositing = pass_name is not None
    sc.render.compositor_device = "CPU"
    if pass_name:
        ng = bpy.data.node_groups.new(f"pass_{pass_name}", "CompositorNodeTree")
        ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
        rl = ng.nodes.new("CompositorNodeRLayers")
        out = ng.nodes.new("NodeGroupOutput")
        ng.links.new(rl.outputs[pass_name], out.inputs[0])
        sc.compositing_node_group = ng
    else:
        sc.compositing_node_group = None
    st = sc.render.image_settings
    st.file_format = "OPEN_EXR"
    st.color_depth = "32"
    st.exr_codec = "ZIP"
    sc.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    a = read_exr(path)
    path.unlink()
    return a


def bake_ortho(name: str, st: dict, spp: int, seed: int) -> np.ndarray:
    ortho_camera(name)
    gdir = WORK / name
    gdir.mkdir(parents=True, exist_ok=True)
    if not (gdir / "albedo.exr").exists():
        write_exr(gdir / "albedo.exr", render_pass(gdir / "_a.exr", "Diffuse Color", 8, 1), half=True)
        write_exr(gdir / "normal.exr", render_pass(gdir / "_n.exr", "Normal", 8, 1), half=True)
    return render_pass(gdir / "_c.exr", None, spp, seed)


def bake_vcol(name: str, st: dict, spp: int, seed: int) -> np.ndarray:
    import flower_export
    sc = bpy.context.scene
    tgt = load_target(name)
    for o in flower_export.instances(flower_export.ARRANGEMENTS[TASKS[name]["arrangement"]]):
        o.hide_render = True
    me = tgt.data
    ca = me.color_attributes.get("bake") or me.color_attributes.new("bake", "FLOAT_COLOR", "CORNER")
    me.color_attributes.active_color = ca
    bpy.ops.object.select_all(action="DESELECT")
    tgt.select_set(True)
    bpy.context.view_layer.objects.active = tgt
    bk = sc.render.bake
    bk.use_pass_direct = bk.use_pass_indirect = True
    bk.use_pass_diffuse = bk.use_pass_glossy = bk.use_pass_transmission = bk.use_pass_emit = True
    sc.cycles.samples = spp
    sc.cycles.seed = seed
    bpy.ops.object.bake(type="COMBINED", target="VERTEX_COLORS")
    a = np.empty(len(me.loops) * 4, np.float32)
    ca.data.foreach_get("color", a)
    out = a.reshape(-1, 4)[:, :3].copy()
    if not np.isfinite(out).all() or out.max() <= 0:
        raise RuntimeError(f"[{name}] vertex bake came back empty")
    return out


def run_batch(name: str) -> dict:
    st = load_state(name)
    spp = batch_spp(name)
    seed = 1000 + len(st["batches"])
    t0 = time.time()
    ensure_scene()
    prepare_env()
    kind = TASKS[name]["kind"]
    bake_fn = {"ortho": bake_ortho, "vcol": bake_vcol}.get(kind, bake_tex)
    img = bake_fn(name, st, spp, seed)
    acc_p = WORK / name / "acc.npy"
    acc = np.load(acc_p) if acc_p.exists() else np.zeros_like(img, np.float64)
    acc += img.astype(np.float64) * spp
    tmp = acc_p.with_suffix(".tmp.npy")
    np.save(tmp, acc)
    tmp.replace(acc_p)
    st["spp"] += spp
    st["batches"].append({"seed": seed, "spp": spp, "sec": round(time.time() - t0)})
    save_state(name, st)
    print(f"[{name}] batch seed {seed}: +{spp} spp → {st['spp']} in {time.time() - t0:.0f}s")
    for s in STAGES:
        if st["spp"] >= s > st["finished"]:
            finish(name)
            break
    return st


# ----------------------------------------------------------------------------- denoise + output
def denoise(rgb: np.ndarray, albedo: np.ndarray, normal: np.ndarray) -> np.ndarray:
    h, w, _ = rgb.shape
    ds = bpy.data.scenes.new("denoise")
    ds.render.engine = "CYCLES"
    ds.cycles.samples = 1
    ds.render.resolution_x, ds.render.resolution_y, ds.render.resolution_percentage = w, h, 100
    ds.render.compositor_device = "CPU"
    ds.render.use_compositing = True
    ds.view_settings.view_transform = "Standard"
    cam = bpy.data.objects.new("dn_cam", bpy.data.cameras.new("dn_cam"))
    ds.collection.objects.link(cam)
    ds.camera = cam
    ims = {}
    for k, a in (("noisy", rgb), ("albedo", albedo), ("normal", normal)):
        im = bpy.data.images.new(f"dn_{k}", w, h, float_buffer=True, alpha=False)
        im.colorspace_settings.name = "Non-Color"
        im.pixels.foreach_set(np.dstack([a, np.ones((h, w), np.float32)]).astype(np.float32).ravel())
        ims[k] = im
    ng = bpy.data.node_groups.new("denoise", "CompositorNodeTree")
    ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    dn = ng.nodes.new("CompositorNodeDenoise")
    for k, sock in (("noisy", "Image"), ("albedo", "Albedo"), ("normal", "Normal")):
        n = ng.nodes.new("CompositorNodeImage")
        n.image = ims[k]
        ng.links.new(n.outputs["Image"], dn.inputs[sock])
    out = ng.nodes.new("NodeGroupOutput")
    ng.links.new(dn.outputs["Image"], out.inputs[0])
    ds.compositing_node_group = ng
    st = ds.render.image_settings
    st.file_format = "OPEN_EXR"
    st.color_depth = "32"
    p = WORK / "_denoised.exr"
    ds.render.filepath = str(p)
    bpy.ops.render.render(write_still=True, scene=ds.name)
    res = read_exr(p)
    p.unlink()
    return res


def preview_jpg(path: Path, rgb: np.ndarray):
    """Quick look only (simple filmic-ish curve), ≤ 1024 px."""
    from PIL import Image
    x = np.clip(rgb, 0, None)
    x = x / (1 + x) * 1.6
    s = np.where(x <= 0.0031308, x * 12.92, 1.055 * np.clip(x, 1e-8, None) ** (1 / 2.4) - 0.055)
    im = Image.fromarray((np.clip(s, 0, 1) * 255).astype(np.uint8)[::-1])
    im.thumbnail((1024, 1024))
    im.save(path, quality=82)


def finish_vcol(name: str, st: dict, col: np.ndarray):
    """Vertex colours need no denoiser at these sample counts: write them with the target mesh."""
    BAKED.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(BAKED / f"{name}.npz", corner_rgb=col.astype(np.float16))
    return {"kind": "vcol", "corners": int(len(col)), "max": float(np.percentile(col, 99.9)), "file": f"{name}.npz"}


def finish(name: str):
    st = load_state(name)
    acc = np.load(WORK / name / "acc.npy") / max(1, st["spp"])
    if TASKS[name]["kind"] == "vcol":
        entry = finish_vcol(name, st, acc.astype(np.float32))
        _record(name, st, entry)
        return
    albedo = read_exr(WORK / name / "albedo.exr")
    normal = read_exr(WORK / name / "normal.exr")
    t0 = time.time()
    out = denoise(acc.astype(np.float32), albedo, normal)
    BAKED.mkdir(parents=True, exist_ok=True)
    write_exr(BAKED / f"{name}.exr", out, half=True, codec="DWAA")
    if TASKS[name]["kind"] == "ortho":
        write_exr(BAKED / f"{name}_normal.exr", normal, half=True, codec="ZIP")
    preview_jpg(BAKED / f"{name}.jpg", out)
    w, h = size_of(name)
    print(f"[{name}] denoised in {time.time() - t0:.0f}s")
    _record(name, st, {"kind": TASKS[name]["kind"], "size": [w, h], "max": float(np.percentile(out, 99.9)),
                       "file": f"{name}.exr"})


def _record(name: str, st: dict, entry: dict):
    """Mark the stage done, keep a durable copy of the target mesh, update the manifest."""
    import shutil
    st["finished"] = st["spp"]
    save_state(name, st)
    tb = WORK / name / "target.blend"
    if tb.exists():
        (BAKED / "targets").mkdir(parents=True, exist_ok=True)
        shutil.copy2(tb, BAKED / "targets" / f"{name}.blend")
    man_p = BAKED / "manifest.json"
    man = json.loads(man_p.read_text()) if man_p.exists() else {}
    man[name] = {**entry, "spp": st["spp"], "hash": st["hash"]}
    man_p.write_text(json.dumps(man, indent=1, sort_keys=True) + "\n")
    print(f"[{name}] finished at {st['spp']} spp → assets/baked/{entry['file']}")


# ----------------------------------------------------------------------------- CLI
def pick_next(until: int | None = None) -> str | None:
    states = {n: load_state(n) for n in TASKS}
    for stage in STAGES:
        if until is not None and stage > until:
            break
        behind = [n for n in TASKS if states[n]["spp"] < stage]
        if behind:
            return min(behind, key=lambda n: (states[n]["spp"] / stage, list(TASKS).index(n)))
    return None


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--status", action="store_true")
    g.add_argument("--next", action="store_true")
    g.add_argument("--task")
    g.add_argument("--finish")
    g.add_argument("--reset")
    ap.add_argument("--until", type=int, help="with --next: stop once every task has this many samples")
    ap.add_argument("--budget", type=float, default=0, help="with --next: keep running batches for this many minutes")
    a = ap.parse_args(argv)
    WORK.mkdir(parents=True, exist_ok=True)
    if a.status:
        status()
    elif a.reset:
        for f in (WORK / a.reset).glob("*"):
            f.unlink()
        print(f"[{a.reset}] reset")
    elif a.finish:
        ensure_scene()
        finish(a.finish)
    else:
        t0 = time.time()
        while True:
            name = a.task or pick_next(a.until)
            if name is None:
                print("all bakes complete" if a.until is None else f"every task has {a.until}+ samples")
                sys.exit(3)
            run_batch(name)
            # Each batch re-reads the scene from disk, so later batches never see this one's edits.
            if a.task or (time.time() - t0) / 60 + 6 > a.budget:
                break


if __name__ == "__main__":
    main()
