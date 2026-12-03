"""Procedural materials (Principled BSDF, Blender 5.x socket names)."""
from __future__ import annotations

import bpy

from common import hex_rgba

_cache: dict[str, bpy.types.Material] = {}


def _principled(name: str, color: str, **inputs) -> tuple[bpy.types.Material, bpy.types.Node, bpy.types.NodeTree]:
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = hex_rgba(color)
    for k, v in inputs.items():
        key = k.replace("_", " ")
        if isinstance(v, str) and v.startswith("#"):
            v = hex_rgba(v)
        bsdf.inputs[key].default_value = v
    return m, bsdf, nt


def _noise_bump(nt, bsdf, scale=200.0, strength=0.15, distance=0.001, detail=8.0):
    tex = nt.nodes.new("ShaderNodeTexNoise")
    tex.inputs["Scale"].default_value = scale
    tex.inputs["Detail"].default_value = detail
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = strength
    bump.inputs["Distance"].default_value = distance
    nt.links.new(tex.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return tex, bump


def _tint_variation(nt, bsdf, color: str, amount=0.06, scale=3.0):
    """Subtle low-frequency colour variation so large surfaces don't look CG-flat."""
    tex = nt.nodes.new("ShaderNodeTexNoise")
    tex.inputs["Scale"].default_value = scale
    ramp = nt.nodes.new("ShaderNodeMix")
    ramp.data_type = "RGBA"
    base = hex_rgba(color)
    ramp.inputs[6].default_value = tuple(c * (1 - amount) for c in base[:3]) + (1,)
    ramp.inputs[7].default_value = tuple(min(1, c * (1 + amount)) for c in base[:3]) + (1,)
    nt.links.new(tex.outputs["Fac"], ramp.inputs["Factor"])
    nt.links.new(ramp.outputs[2], bsdf.inputs["Base Color"])


def _translucent(nt, bsdf, color: str, amount: float):
    """Thin single-sided surfaces (petals, spathes, fronds): light passing through, without SSS."""
    out = nt.nodes.get("Material Output")
    tr = nt.nodes.new("ShaderNodeBsdfTranslucent")
    tr.inputs["Color"].default_value = hex_rgba(color)
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.inputs["Fac"].default_value = amount
    nt.links.new(bsdf.outputs["BSDF"], mix.inputs[1])
    nt.links.new(tr.outputs["BSDF"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])


def get(name: str) -> bpy.types.Material:
    if name in _cache:
        return _cache[name]
    m = globals()[f"_mk_{name}"]()
    m.name = name
    _cache[name] = m
    return m


# --- room ------------------------------------------------------------------
def _mk_floor():
    m, b, nt = _principled("floor", "#d6cbbb", Roughness=0.42)
    _tint_variation(nt, b, "#d6cbbb", 0.05, 1.5)
    _noise_bump(nt, b, 60, 0.05)
    return m


def _mk_wall():
    m, b, nt = _principled("wall", "#d6d0c6", Roughness=0.9)
    return m


def _mk_ceiling():
    return _principled("ceiling", "#cdc6bb", Roughness=0.95)[0]


def _mk_curtain():
    # Sheer ivory satin: soft sheen + a little light passing through the folds.
    m, b, nt = _principled("curtain", "#f6f3ee", Roughness=0.34, Sheen_Weight=0.7, Sheen_Roughness=0.28,
                           Specular_IOR_Level=0.35, Subsurface_Weight=0.08)
    b.inputs["Sheen Tint"].default_value = (1, 0.97, 0.92, 1)
    _tint_variation(nt, b, "#f6f3ee", 0.03, 0.6)
    _noise_bump(nt, b, 900, 0.04, 0.0005)  # weave
    return m


def _mk_swag():
    m, b, nt = _principled("swag", "#f8f5f0", Roughness=0.45, Sheen_Weight=0.9, Sheen_Roughness=0.35,
                           Specular_IOR_Level=0.3, Subsurface_Weight=0.12)
    b.inputs["Sheen Tint"].default_value = (1, 0.97, 0.93, 1)
    _noise_bump(nt, b, 1200, 0.04, 0.0004)
    return m


def _mk_rug_base():
    m, b, nt = _principled("rug_base", "#eeeae4", Roughness=0.9, Sheen_Weight=0.6)
    _noise_bump(nt, b, 400, 0.3, 0.002)
    return m


def _mk_rug_fibre():
    m, b, nt = _principled("rug_fibre", "#f8f6f2", Roughness=0.62, Sheen_Weight=0.8, Sheen_Roughness=0.4,
                           Specular_IOR_Level=0.3)
    _tint_variation(nt, b, "#f8f6f2", 0.05, 25)
    return m


# --- vases / furniture -------------------------------------------------------
def _mk_urn():
    m, b, nt = _principled("urn", "#efe8dc", Roughness=0.32, Coat_Weight=0.25, Coat_Roughness=0.2)
    _tint_variation(nt, b, "#efe8dc", 0.04, 4)
    _noise_bump(nt, b, 120, 0.04)
    return m


def _mk_ceramic_matte():
    m, b, nt = _principled("ceramic_matte", "#ebe2d3", Roughness=0.72)
    _noise_bump(nt, b, 300, 0.12, 0.0006)
    return m


def _mk_paint():
    m, b, nt = _principled("paint", "#ece3d2", Roughness=0.38, Coat_Weight=0.15, Coat_Roughness=0.3)
    _noise_bump(nt, b, 500, 0.03, 0.0004)
    return m


def _mk_wood():
    m, b, nt = _principled("wood", "#9a724b", Roughness=0.42, Coat_Weight=0.2, Coat_Roughness=0.25)
    coord = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (1.0, 1.0, 18.0)
    nt.links.new(coord.outputs["Object"], mapping.inputs["Vector"])
    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.wave_type = "RINGS"
    wave.inputs["Scale"].default_value = 28
    wave.inputs["Distortion"].default_value = 6
    wave.inputs["Detail"].default_value = 4
    nt.links.new(mapping.outputs["Vector"], wave.inputs["Vector"])
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs[6].default_value = hex_rgba("#7a5434")
    mix.inputs[7].default_value = hex_rgba("#b48d62")
    nt.links.new(wave.outputs["Fac"], mix.inputs["Factor"])
    nt.links.new(mix.outputs[2], b.inputs["Base Color"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.08
    bump.inputs["Distance"].default_value = 0.0005
    nt.links.new(wave.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    return m


def _mk_book_a():
    m, b, nt = _principled("book_a", "#b49f7f", Roughness=0.7, Sheen_Weight=0.3)
    _noise_bump(nt, b, 700, 0.2, 0.0004)
    return m


def _mk_book_b():
    m, b, nt = _principled("book_b", "#d9cdb8", Roughness=0.75, Sheen_Weight=0.3)
    _noise_bump(nt, b, 700, 0.2, 0.0004)
    return m


def _mk_pages():
    m, b, nt = _principled("pages", "#f2eadb", Roughness=0.85)
    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.bands_direction = "Z"
    wave.inputs["Scale"].default_value = 900
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.25
    nt.links.new(wave.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    return m


def _mk_brass():
    return _principled("brass", "#b8955a", Metallic=1.0, Roughness=0.32)[0]


# --- flowers -------------------------------------------------------------------
def _mk_anthurium():
    # Waxy, glossy white spathe with a little light passing through.
    m, b, nt = _principled("anthurium", "#f7f5ef", Roughness=0.16, Coat_Weight=0.5, Coat_Roughness=0.08)
    _noise_bump(nt, b, 90, 0.08, 0.0006, 3)
    _translucent(nt, b, "#f3eedc", 0.18)
    return m


def _mk_spadix():
    m, b, nt = _principled("spadix", "#ede0b2", Roughness=0.6, Subsurface_Weight=0.2, Subsurface_Scale=0.003)
    _noise_bump(nt, b, 2500, 0.6, 0.0004, 2)
    return m


def _mk_rose():
    m, b, nt = _principled("rose", "#f8f3ea", Roughness=0.42, Sheen_Weight=0.35, Sheen_Roughness=0.4)
    _tint_variation(nt, b, "#f8f3ea", 0.04, 30)
    _noise_bump(nt, b, 400, 0.05, 0.0003, 4)
    _translucent(nt, b, "#f6ead6", 0.3)
    return m


def _mk_stem():
    return _principled("stem", "#5f7344", Roughness=0.5, Subsurface_Weight=0.1)[0]


def _mk_fern():
    m, b, nt = _principled("fern", "#4d6a37", Roughness=0.48, Sheen_Weight=0.15)
    _tint_variation(nt, b, "#4d6a37", 0.12, 12)
    _translucent(nt, b, "#7f9a3c", 0.22)
    return m


def _mk_foliage_core():
    # Deep, shadowed foliage glimpsed between blooms (never a flat green ball).
    m, b, nt = _principled("foliage_core", "#434a33", Roughness=0.8)
    _tint_variation(nt, b, "#434a33", 0.25, 18)
    _noise_bump(nt, b, 40, 0.6, 0.01, 4)
    return m


def _mk_leaf():
    # Glossy deep-green blades (palm / ruscus-like) that spill over the vase rim.
    m, b, nt = _principled("leaf", "#3d5631", Roughness=0.34, Coat_Weight=0.2, Coat_Roughness=0.25)
    _tint_variation(nt, b, "#3d5631", 0.14, 9)
    _translucent(nt, b, "#6f8f3a", 0.15)
    return m


def _mk_pampas():
    m, b, nt = _principled("pampas", "#dbc6a2", Roughness=0.7, Sheen_Weight=0.6, Sheen_Roughness=0.5)
    _tint_variation(nt, b, "#dbc6a2", 0.08, 40)
    return m


def _mk_pampas_stem():
    return _principled("pampas_stem", "#bfa47c", Roughness=0.55)[0]


def _mk_gyp():
    m, b, nt = _principled("gyp", "#f6f3ea", Roughness=0.7, Subsurface_Weight=0.2, Subsurface_Scale=0.002)
    _tint_variation(nt, b, "#f6f3ea", 0.05, 200)
    return m


def _mk_gyp_stem():
    return _principled("gyp_stem", "#9a8d68", Roughness=0.6)[0]


# --- card ----------------------------------------------------------------------
def _mk_card_paper():
    m, b, nt = _principled("card_paper", "#f8f4ea", Roughness=0.82, Sheen_Weight=0.2, Subsurface_Weight=0.05)
    _noise_bump(nt, b, 2500, 0.08, 0.0002, 6)  # cotton tooth
    return m
