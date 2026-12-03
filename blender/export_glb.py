"""Baked scene → web: glTF 2.0 + textures + grade LUT (SPEC 2, 3.2).

    python blender/export_glb.py      → web/public/scene/stage.glb, tex/*.webp, grade.cube, stage.json

Reads only what bake.py produced (assets/baked/: manifest, textures, vertex
colours and the bake-target meshes) plus scene.blend for the gypsophila stem
polylines. Every material is unlit: the bake already holds all the lighting.

HDR in 8 bits: a texture or colour set is stored as sRGB(L / s) with a
per-asset scale s (≈ its 99.9th percentile, ≥ 1) recorded in the material's
`extras.scale`; the runtime multiplies it back before bloom and tone mapping.

Coordinates: Blender (x, y, z) → glTF (x, z, −y).
"""
from __future__ import annotations

import json
import math
import re
import struct
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from common import OUT, ROOT, load_layout  # noqa: E402

BAKED = ROOT / "assets" / "baked"
WEB = ROOT / "web" / "public" / "scene"
TEX = WEB / "tex"

# Grade LUT: log2 shaper around mid grey, matching what Blender's AgX sees.
SHAPER_MIN, SHAPER_MAX = -10.0, 6.5
LUT_SIZE = 33


# ----------------------------------------------------------------------------- helpers
def to_gltf(v: np.ndarray) -> np.ndarray:
    return np.stack([v[:, 0], v[:, 2], -v[:, 1]], 1).astype(np.float32)


def srgb_encode(x: np.ndarray) -> np.ndarray:
    x = np.clip(x, 0, 1)
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(x, 1 / 2.4) - 0.055)


def hdr_scale(a: np.ndarray) -> float:
    return float(max(1.0, np.percentile(a, 99.9)))


def read_exr(path: Path) -> np.ndarray:
    img = bpy.data.images.load(str(path))
    w, h = img.size
    a = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(a)
    bpy.data.images.remove(img)
    return a.reshape(h, w, 4)[::-1, :, :3].copy()      # top row first (image order)


def write_webp(path: Path, rgb01: np.ndarray, quality=90, alpha: np.ndarray | None = None):
    from PIL import Image
    a = (np.clip(rgb01, 0, 1) * 255 + 0.5).astype(np.uint8)
    if alpha is not None:
        a = np.dstack([a, (np.clip(alpha, 0, 1) * 255 + 0.5).astype(np.uint8)])
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(a).save(path, "WEBP", quality=quality, method=6, **({"alpha_quality": 100} if alpha is not None else {}))
    return path.stat().st_size


def load_target(task: str):
    p = BAKED / "targets" / f"{task}.blend"
    with bpy.data.libraries.load(str(p)) as (src, dst):
        dst.objects = [f"BK_{task}"]
    return dst.objects[0]


def tri_loops(me) -> np.ndarray:
    me.calc_loop_triangles()
    t = np.empty(len(me.loop_triangles) * 3, np.int32)
    me.loop_triangles.foreach_get("loops", t)
    return t.reshape(-1, 3)


def tri_material(me) -> np.ndarray:
    m = np.empty(len(me.loop_triangles), np.int32)
    me.loop_triangles.foreach_get("material_index", m)
    return m


def verts(me) -> np.ndarray:
    v = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", v)
    return v.reshape(-1, 3)


def loop_verts(me) -> np.ndarray:
    lv = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", lv)
    return lv


# ----------------------------------------------------------------------------- glTF writer
class GLB:
    def __init__(self):
        self.bin = bytearray()
        self.j = {"asset": {"version": "2.0", "generator": "wedding-invitation export_glb.py"},
                  "scene": 0, "scenes": [{"nodes": []}], "nodes": [], "meshes": [], "materials": [],
                  "accessors": [], "bufferViews": [], "buffers": [], "textures": [], "images": [], "samplers": [
                      {"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071}],
                  "extensionsUsed": ["KHR_materials_unlit", "EXT_texture_webp"]}

    def _view(self, data: bytes, target: int | None) -> int:
        while len(self.bin) % 4:
            self.bin.append(0)
        bv = {"buffer": 0, "byteOffset": len(self.bin), "byteLength": len(data)}
        if target:
            bv["target"] = target
        self.bin += data
        self.j["bufferViews"].append(bv)
        return len(self.j["bufferViews"]) - 1

    def accessor(self, a: np.ndarray, kind: str, normalized=False, target=34962, minmax=False) -> int:
        ctype = {np.dtype(np.float32): 5126, np.dtype(np.uint16): 5123, np.dtype(np.uint32): 5125,
                 np.dtype(np.uint8): 5121}[a.dtype]
        acc = {"bufferView": self._view(np.ascontiguousarray(a).tobytes(), target), "componentType": ctype,
               "count": int(a.shape[0]), "type": kind}
        if normalized:
            acc["normalized"] = True
        if minmax:
            acc["min"] = [float(x) for x in a.min(0)]
            acc["max"] = [float(x) for x in a.max(0)]
        self.j["accessors"].append(acc)
        return len(self.j["accessors"]) - 1

    def texture(self, uri: str) -> int:
        self.j["images"].append({"uri": uri, "mimeType": "image/webp"})
        self.j["textures"].append({"sampler": 0, "extensions": {"EXT_texture_webp": {"source": len(self.j["images"]) - 1}}})
        return len(self.j["textures"]) - 1

    def material(self, name: str, tex: int | None = None, extras: dict | None = None, alpha: str | None = None,
                 double=False) -> int:
        m = {"name": name, "pbrMetallicRoughness": {"baseColorFactor": [1, 1, 1, 1], "metallicFactor": 0,
                                                     "roughnessFactor": 1},
             "extensions": {"KHR_materials_unlit": {}}, "extras": extras or {}}
        if tex is not None:
            m["pbrMetallicRoughness"]["baseColorTexture"] = {"index": tex}
        if alpha:
            m["alphaMode"] = alpha
            if alpha == "MASK":
                m["alphaCutoff"] = 0.35
        if double:
            m["doubleSided"] = True
        self.j["materials"].append(m)
        return len(self.j["materials"]) - 1

    def mesh(self, name: str, prims: list[dict], extras: dict | None = None):
        self.j["meshes"].append({"name": name, "primitives": prims})
        self.j["nodes"].append({"name": name, "mesh": len(self.j["meshes"]) - 1, "extras": extras or {}})
        self.j["scenes"][0]["nodes"].append(len(self.j["nodes"]) - 1)

    def prim(self, pos, mat, idx=None, uv=None, col=None, mode=4, extra_attrs=None) -> dict:
        attrs = {"POSITION": self.accessor(pos.astype(np.float32), "VEC3", minmax=True)}
        if uv is not None:
            attrs["TEXCOORD_0"] = self.accessor(uv.astype(np.float32), "VEC2")
        if col is not None:
            c = np.clip(col, 0, 1)
            c4 = np.concatenate([c, np.ones((len(c), 1))], 1)
            attrs["COLOR_0"] = self.accessor((c4 * 65535 + 0.5).astype(np.uint16), "VEC4", normalized=True)
        for k, (a, kind) in (extra_attrs or {}).items():
            attrs[k] = self.accessor(a.astype(np.float32), kind)
        p = {"attributes": attrs, "material": mat, "mode": mode}
        if idx is not None:
            idx = idx.astype(np.uint32 if idx.max() > 65535 else np.uint16).ravel()
            p["indices"] = self.accessor(idx, "SCALAR", target=34963)
        return p

    def write(self, path: Path):
        while len(self.bin) % 4:
            self.bin.append(0)
        self.j["buffers"] = [{"byteLength": len(self.bin)}]
        js = json.dumps(self.j, separators=(",", ":")).encode()
        js += b" " * ((4 - len(js) % 4) % 4)
        total = 12 + 8 + len(js) + 8 + len(self.bin)
        with open(path, "wb") as f:
            f.write(struct.pack("<III", 0x46546C67, 2, total))
            f.write(struct.pack("<II", len(js), 0x4E4F534A) + js)
            f.write(struct.pack("<II", len(self.bin), 0x004E4942) + bytes(self.bin))


# ----------------------------------------------------------------------------- per task
def indexed_by(keys: np.ndarray):
    """Unique rows → (unique index per row, first occurrence per unique)."""
    _, first, inv = np.unique(keys, axis=0, return_index=True, return_inverse=True)
    return inv.ravel(), first


def export_tex(g: GLB, task: str, info: dict, stats: dict):
    ob = load_target(task)
    me = ob.data
    tl = tri_loops(me)
    lv = loop_verts(me)
    uv = np.empty(len(me.loops) * 2, np.float32)
    me.uv_layers["bake"].data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    v = verts(me)
    # Vertex = (position, bake uv): split only where UV seams need it.
    loops = tl.ravel()
    key = np.concatenate([lv[loops][:, None].astype(np.float64), np.round(uv[loops] * 65536)], 1)
    inv, first = indexed_by(key)
    src_loop = loops[first]
    pos = to_gltf(v[lv[src_loop]])
    uvs = uv[src_loop].copy()
    uvs[:, 1] = 1 - uvs[:, 1]
    rgb = read_exr(BAKED / info["file"])
    s = hdr_scale(rgb)
    size = write_webp(TEX / f"{task}.webp", srgb_encode(rgb / s), quality=90)
    t = g.texture(f"tex/{task}.webp")
    m = g.material(task, t, {"scale": s}, double=task in ("drapes", "backdrop"))
    g.mesh(task, [g.prim(pos, m, inv.reshape(-1, 3), uv=uvs)], {"bake": task})
    stats[task] = {"tris": len(tl), "verts": len(pos), "tex": [rgb.shape[1], rgb.shape[0]], "webp": size, "scale": round(s, 3)}


def export_rug(g: GLB, info: dict, stats: dict):
    r = load_layout()["objects"]["rug"]
    sx, _, sz = r["size"]
    cx, _, cz = r["pos"]
    # Plane in glTF/layout space, 1 cm above the floor (the base mesh height), UV from the ortho framing.
    nx, nz = 30, 27
    xs, zs = np.meshgrid(np.linspace(-sx / 2, sx / 2, nx + 1), np.linspace(-sz / 2, sz / 2, nz + 1))
    pos = np.stack([xs.ravel() + cx, np.full(xs.size, 0.013), zs.ravel() + cz], 1).astype(np.float32)
    # Image top row = Blender +Y = layout −z (the back): v = 0 there.
    uv = np.stack([(xs.ravel() + sx / 2) / sx, (zs.ravel() + sz / 2) / sz], 1).astype(np.float32)
    w = nx + 1
    idx = np.array([(j * w + i, (j + 1) * w + i, j * w + i + 1, j * w + i + 1, (j + 1) * w + i, (j + 1) * w + i + 1)
                    for j in range(nz) for i in range(nx)], np.uint32).reshape(-1, 3)
    rgb = read_exr(BAKED / info["file"])
    s = hdr_scale(rgb)
    size = write_webp(TEX / "rug.webp", srgb_encode(rgb / s), quality=90)
    # World normals (Blender) → layout space, packed 0–1 (object-space normal map for the shells).
    n = read_exr(BAKED / "rug_normal.exr")
    nl = np.stack([n[..., 0], n[..., 2], -n[..., 1]], -1)
    nl /= np.maximum(1e-6, np.linalg.norm(nl, axis=-1, keepdims=True))
    nsize = write_webp(TEX / "rug_normal.webp", nl * 0.5 + 0.5, quality=88)
    t = g.texture("tex/rug.webp")
    m = g.material("rug", t, {"scale": s, "normalMap": "tex/rug_normal.webp"})
    g.mesh("rug", [g.prim(pos, m, idx, uv=uv)], {"bake": "rug", "rug": {"size": [sx, sz], "centre": [cx, cz]}})
    stats["rug"] = {"tex": [rgb.shape[1], rgb.shape[0]], "webp": size, "normal_webp": nsize, "scale": round(s, 3)}


GYP_STEM_TINT = np.array([0.85, 0.82, 0.62])   # pale green-beige, close to the floret light


def export_flowers(g: GLB, task: str, info: dict, stats: dict, plume_tex: int | None):
    ob = load_target(task)
    me = ob.data
    v = verts(me)
    lv = loop_verts(me)
    col = np.load(BAKED / info["file"])["corner_rgb"].astype(np.float32)
    # Library loads rename clashing materials ("gyp" → "gyp.001"): compare base names.
    names = [re.sub(r"\.\d{3}$", "", m.name) if m else "" for m in me.materials]
    tl = tri_loops(me)
    tm = tri_material(me)
    tname = np.array([names[i] for i in tm], object)
    # Per-vertex colour: mean of its corners (smooth petals; flat cards and florets are separate below).
    vsum = np.zeros((len(v), 3), np.float64)
    vcnt = np.zeros(len(v))
    np.add.at(vsum, lv, col)
    np.add.at(vcnt, lv, 1)
    vcol = (vsum / np.maximum(1, vcnt)[:, None]).astype(np.float32)
    s = hdr_scale(vcol)
    prims = []
    # (a) solid blooms, foliage, stems.
    solid = ~np.isin(tname, ["gyp", "pampas"])
    if solid.any():
        tv = lv[tl[solid]]
        used, inv = np.unique(tv, return_inverse=True)
        m = g.material(f"{task}_solid", None, {"scale": s, "vertexColors": True}, double=True)
        prims.append(g.prim(to_gltf(v[used]), m, inv.reshape(-1, 3), col=vcol[used] / s))
    # (b) pampas cards: 2 cards × (3+1)×(10+1) vertices per plume, built in order (flower_export._plume_card).
    pam = tname == "pampas"
    if pam.any():
        tv = lv[tl[pam]]
        used, inv = np.unique(tv, return_inverse=True)
        k = np.arange(len(used)) % 44
        uv = np.stack([(k % 4) / 3, 1 - (k // 4) / 10], 1)
        m = g.material(f"{task}_pampas", plume_tex, {"scale": s, "vertexColors": True, "pampas": True},
                       alpha="MASK", double=True)
        prims.append(g.prim(to_gltf(v[used]), m, inv.reshape(-1, 3), uv=uv, col=vcol[used] / s))
    # (c) gypsophila florets → points (4 consecutive tetra vertices each).
    gy = tname == "gyp"
    npts = 0
    if gy.any():
        gv = np.unique(lv[tl[gy]])
        gv = gv[: len(gv) // 4 * 4].reshape(-1, 4)
        cen = v[gv].mean(1)
        rad = np.linalg.norm(v[gv[:, 0]] - cen, axis=1)
        fc = vcol[gv].mean(1)
        npts = len(cen)
        m = g.material(f"{task}_florets", None, {"scale": s, "vertexColors": True, "points": True})
        prims.append(g.prim(to_gltf(cen), m, None, col=fc / s, mode=0, extra_attrs={"_RADIUS": (rad, "SCALAR")}))
        stem = gyp_stems(task)
        if stem is not None:
            sc = np.clip(fc.mean(0) * GYP_STEM_TINT, 0, None)
            ms = g.material(f"{task}_stems", None, {"scale": s, "vertexColors": True, "lines": True})
            prims.append(g.prim(to_gltf(stem), ms, None, col=np.tile(sc / s, (len(stem), 1)), mode=1))
    g.mesh(task, prims, {"bake": task})
    stats[task] = {"solid_tris": int(solid.sum()), "pampas_tris": int(pam.sum()), "florets": npts, "scale": round(s, 3)}


_STEM_CACHE: dict[str, np.ndarray] = {}


def gyp_stems(task: str) -> np.ndarray | None:
    """Line segments (pairs of points) along every gypsophila stem tube of an arrangement, world space."""
    import flower_export as F
    arr = {"flowers_FL": "standFL_flw", "flowers_FR": "standFR_flw", "flowers_rearL": "rearL_flw",
           "flowers_rearR": "rearR_flw", "flowers_ns": "ns_gyp"}[task]
    segs = []
    for ob in F.instances(F.ARRANGEMENTS[arr]):
        if not ob.name.split("_")[0] in ("gyp", "nsgyp"):
            continue
        key = ob.data.name
        if key not in _STEM_CACHE:
            me = ob.data
            names = [m.name for m in me.materials]
            fm = np.empty(len(me.polygons), np.int32)
            me.polygons.foreach_get("material_index", fm)
            stem_mi = [i for i, n in enumerate(names) if n == "gyp_stem"]
            vi = sorted({vv for p, mi in zip(me.polygons, fm) if mi in stem_mi for vv in p.vertices})
            vv = verts(me)[vi]
            vv = vv[: len(vv) // 12 * 12].reshape(-1, 3, 4, 3).mean(2)       # tubes × 3 rings × centre
            _STEM_CACHE[key] = np.concatenate([vv[:, [0, 1]], vv[:, [1, 2]]], 1).reshape(-1, 3)
        m = np.array(ob.matrix_world, np.float32)
        segs.append(_STEM_CACHE[key] @ m[:3, :3].T + m[:3, 3])
    return np.concatenate(segs) if segs else None


def plume_sprite() -> int | None:
    """Soft-lit RGBA render of a pampas plume (side view) for the crossed cards."""
    out = TEX / "pampas.webp"
    src = bpy.data.objects.get("proto_pampas_plume_21")
    if src is None:
        return None
    sc = bpy.data.scenes.new("plume")
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 64
    sc.cycles.device = "CPU"
    sc.render.film_transparent = True
    sc.render.resolution_x, sc.render.resolution_y = 192, 512
    sc.view_settings.view_transform = "Standard"
    w = bpy.data.worlds.new("plume_w")
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs["Strength"].default_value = 1.0
    sc.world = w
    ob = bpy.data.objects.new("plume", src.data)
    sc.collection.objects.link(ob)
    pos = np.empty(len(src.data.points) * 3, np.float32)
    src.data.points.foreach_get("position", pos)
    pos = pos.reshape(-1, 3)
    lo, hi = pos.min(0), pos.max(0)
    cam = bpy.data.objects.new("pc", bpy.data.cameras.new("pc"))
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = float(hi[2] - lo[2])
    cam.location = ((lo[0] + hi[0]) / 2, -2, (lo[2] + hi[2]) / 2)
    cam.rotation_euler = (math.pi / 2, 0, 0)
    sc.collection.objects.link(cam)
    sc.camera = cam
    st = sc.render.image_settings
    st.file_format = "PNG"
    st.color_mode = "RGBA"
    p = OUT / "_plume.png"
    sc.render.filepath = str(p)
    bpy.ops.render.render(write_still=True, scene=sc.name)
    from PIL import Image
    im = np.asarray(Image.open(p).convert("RGBA"), np.float32) / 255
    lum = im[..., :3].mean(-1, keepdims=True)
    # Lighting comes from the vertex bake: keep only gentle texture variation around 1.
    # Grey shading only: the colour (albedo × light) is already in the cards' baked vertex colours.
    rgb = np.repeat(np.clip(lum / max(1e-3, np.percentile(lum[im[..., 3] > 0.5], 70)), 0, 1), 3, -1)
    write_webp(out, rgb, 90, alpha=im[..., 3])
    return 0


# ----------------------------------------------------------------------------- grade LUT
def export_lut():
    """Blender's exact view transform (AgX + the look used for the stills) as a 3D LUT on a log2 shaper."""
    src = bpy.context.scene            # the opened scene.blend (helper scenes never become active)
    n = LUT_SIZE
    g = np.linspace(0, 1, n)
    b_, g_, r_ = np.meshgrid(g, g, g, indexing="ij")               # .cube order: red fastest
    t = np.stack([r_.ravel(), g_.ravel(), b_.ravel()], 1)
    lin = 0.18 * np.exp2(SHAPER_MIN + t * (SHAPER_MAX - SHAPER_MIN))
    lin[t == 0] = 0
    w = n * n
    h = n
    img = bpy.data.images.new("lut_in", w, h, float_buffer=True, alpha=False)
    img.pixels.foreach_set(np.concatenate([lin, np.ones((len(lin), 1))], 1).astype(np.float32).ravel())
    sc = bpy.data.scenes.new("lut")
    sc.view_settings.view_transform = src.view_settings.view_transform
    sc.view_settings.look = src.view_settings.look
    sc.view_settings.exposure = src.view_settings.exposure
    sc.view_settings.gamma = src.view_settings.gamma
    sc.display_settings.display_device = src.display_settings.display_device
    st = sc.render.image_settings
    st.file_format = "PNG"
    st.color_depth = "16"
    st.color_mode = "RGB"
    p = OUT / "_lut.png"
    img.save_render(str(p), scene=sc)
    out = bpy.data.images.load(str(p))
    out.colorspace_settings.name = "Non-Color"
    a = np.empty(w * h * 4, np.float32)
    out.pixels.foreach_get(a)
    disp = a.reshape(-1, 4)[:, :3]
    lines = [f'TITLE "wedding-invitation grade: {src.view_settings.view_transform} / {src.view_settings.look}"',
             f"# Input: t = (log2(max(x, 0) / 0.18) - ({SHAPER_MIN})) / {SHAPER_MAX - SHAPER_MIN}, clamped to [0, 1]",
             "# Output: display-referred sRGB", f"LUT_3D_SIZE {n}"]
    lines += [f"{r:.6f} {gg:.6f} {bb:.6f}" for r, gg, bb in disp]
    (WEB / "grade.cube").write_text("\n".join(lines) + "\n")
    # Compact copy for the runtime: (n·n) × n RGB PNG, pixel (x = blue·n + red, y = green); see web/src/post/grade.ts.
    from PIL import Image
    px = (np.clip(disp, 0, 1) * 255 + 0.5).astype(np.uint8).reshape(n, n, n, 3)      # [b][g][r]
    Image.fromarray(px.transpose(1, 0, 2, 3).reshape(n, n * n, 3)).save(WEB / "grade.png", optimize=True)
    return {"size": n, "shaperMin": SHAPER_MIN, "shaperMax": SHAPER_MAX,
            "view": src.view_settings.view_transform, "look": src.view_settings.look}


def compress(src: Path, dst: Path):
    """Quantize + meshopt-compress with gltf-transform (web devDependency); fall back to the raw file."""
    import shutil
    import subprocess
    cmd = ["npx", "--no-install", "gltf-transform", "meshopt", str(src), str(dst), "--level", "medium"]
    try:
        subprocess.run(cmd, cwd=ROOT / "web", check=True, capture_output=True, text=True)
        print(f"  meshopt: {src.stat().st_size / 1e6:.2f} MB → {dst.stat().st_size / 1e6:.2f} MB")
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        print("  meshopt failed, writing uncompressed:", getattr(e, "stderr", "") or getattr(e, "stdout", "") or e)
        shutil.copy2(src, dst)


# ----------------------------------------------------------------------------- main
def main():
    man = json.loads((BAKED / "manifest.json").read_text())
    bpy.ops.wm.open_mainfile(filepath=str(OUT / "scene.blend"))
    WEB.mkdir(parents=True, exist_ok=True)
    TEX.mkdir(parents=True, exist_ok=True)
    g = GLB()
    stats: dict = {}
    plume = plume_sprite()
    plume_tex = g.texture("tex/pampas.webp") if plume is not None else None
    for task, info in sorted(man.items()):
        if info["kind"] == "tex" or info["kind"] == "s2a":
            export_tex(g, task, info, stats)
        elif info["kind"] == "ortho":
            export_rug(g, info, stats)
        elif info["kind"] == "vcol":
            export_flowers(g, task, info, stats, plume_tex)
        print(f"  {task}: {stats.get(task)}")
    raw = WEB / "_stage_raw.glb"          # next to tex/ so the texture URIs resolve
    g.write(raw)
    compress(raw, WEB / "stage.glb")
    raw.unlink()
    grade = export_lut()
    meta = {"version": 1, "tasks": {k: {"spp": v["spp"], "hash": v["hash"]} for k, v in man.items()},
            "grade": grade, "stats": stats}
    (WEB / "stage.json").write_text(json.dumps(meta, indent=1) + "\n")
    print(f"wrote web/public/scene/stage.glb ({(WEB / 'stage.glb').stat().st_size / 1e6:.2f} MB), grade.cube, stage.json")


if __name__ == "__main__":
    main()
