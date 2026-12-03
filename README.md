# 3D Wedding Invitation

A photoreal, per-couple wedding invitation for the web: velvet doors with a wax
seal open onto a softly lit stage (the couple, flowers, draped curtains), with a
drifting camera, depth of field and in-page sheets for info, RSVP, gifts and
gallery. The full spec is in [`SPEC.md`](SPEC.md).

**Status: M2 look-dev (awaiting approval).** The runtime still shows the M1
graybox; the Blender scene now has real materials, the window-gobo key light and
procedural flowers, rug and cloth swags. Cycles stills for approval are in
[`review/m2/`](review/m2/); final bakes start once they are signed off.
M1 sheets are in [`review/m1/`](review/m1/).

## Layout

| Path | What |
|---|---|
| `blender/layout.json` | Single source of truth: object placement, anchors, every camera shot |
| `blender/build_scene.py` | Builds the whole stage from the layout (room, pleated backdrop, swags, rug, urns + arrangements, nightstand, card, lights, shot cameras) |
| `blender/materials.py` | Procedural Principled materials (satin, shag, waxy anthurium, paper, wood…) |
| `blender/flowers.py` | Procedural anthurium, rose, pampas, fern, gypsophila + arrangement placement |
| `blender/cloth_sim.py` | Cached cloth sims for the ceiling swags (`blender/cache/`) |
| `blender/relief.py` | Card border heightmap → `assets/generated/card_relief.png` |
| `blender/render_stills.py` | One Cycles look-dev still per shot (PNG + light JPEG) |
| `blender/export.py` | Writes `web/public/scene/paths.json` (and, from M3, the baked glTF) |
| `web/src/camera/` | Shot definitions, interruptible eased moves, spring filter, pointer parallax |
| `web/src/scene/` | Graybox, couple billboard + shadows, doors/seal, butterfly, runtime textures |
| `web/src/post/` | DOF → bloom → AgX → (LUT) → fringe → vignette → grain → SMAA; quality tiers |
| `web/src/ui/` | Loader, sheets (info, RSVP, gifts, gallery), icons, styles |
| `web/public/couples/<slug>/` | Per-couple `config.json`, `couple.webp` cut-out, gallery, optional music |
| `qa/shots.ts` | Playwright: every state at 1440×900 and 390×844 + checks → contact sheets |

## Commands

```bash
make setup     # Python 3.13 venv with bpy 5.3.0 + Pillow, npm ci
make web       # export paths + production build (web/dist)
make dev       # local dev server
make paths     # offline check of every camera move (couple angle, speed)
make qa        # screenshots + continuity/drift/parallax checks → qa/out/
make scene-preview  # Blender scene at reduced density (~2 s)
make lookdev   # full scene + Cycles stills S2/S3/S4/phone + review/m2/lookdev.jpg (~40 min on 4 CPU cores)
```

URL options: `?couple=<slug>` (or `/<slug>`), `?to=Name` ("Dear Name,"),
`?tier=high|medium|low`, `?motion=reduced`. QA-only: `?qa=1` (manual clock,
`window.__wi`), `?slow=ms`, `?hold=loader`.

## Adding a couple

1. Copy `web/public/couples/adaeze-tobenna/` to `web/public/couples/<slug>/`.
2. Edit `config.json` (schema: `web/src/config/schema.ts`). It's validated at
   startup; mistakes are listed on the loading screen.
3. Make the cut-out from a full-length photo (runs locally, nothing is uploaded):
   `python tools/cutout.py photo.jpg web/public/couples/<slug>/couple.webp`.
   It mattes, cleans the edges and crops so the **feet touch the bottom edge**.
   Set `couple.image`, `couple.heightM` (top of the head to the soles) and tune
   `exposure` / `temperature` / `saturation` so the photo matches the room.
4. Share `https://<site>/<slug>?to=Guest%20Name`.

Nothing is re-baked per couple: names, dates, card text, monogram, colours and
the photo are all generated at runtime.
