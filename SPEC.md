# SPEC — Photoreal 3D Wedding Invitation (web)

Owner: Gef. Implementer: Claude Code.
Status: ready to build. Read this whole file before writing any code.

---

## 0. Read first: constraints that override everything else

1. **Run in a cloud environment (Claude Code on the web), not on Gef's computer.** Gef is on limited mobile data. Blender's Python package alone is a 428 MB download. All installs, renders, bakes and builds happen in the cloud sandbox.
2. **Never ask Gef to install or download anything large.** If you need an outside asset your sandbox can't reach, ask first, name the file, its size and why, and offer a lighter alternative.
3. **Keep previews light.** Review stills are JPEG, ≤ 1600 px wide, ≤ 400 KB each. Batch them into one contact sheet per review round when you can.
4. **Make everything original.** The reference product (WedX, section 1) is for studying the experience only. Do not copy its assets, textures, code, logo, wording or branding, and never call its servers.
5. **Bake everything static once; change per couple at runtime.** Names, dates, card text, the couple photo, the seal monogram and colours are runtime inputs from a config file. Changing couples must never need a re-bake.

---

## 1. What we are reproducing, and why it looks real

Reference: `https://nenubariandnonso.usewedx.com`. It's a Unity WebGL 2 build: a ~6 MB wasm engine and ~14.5 MB of scene data (Brotli), drawn at 2× pixel density. You may open it in a browser to study timing and feel.

### 1.1 Interaction flow (reproduce all of it)

1. **Loader:** rings emblem and progress bar.
2. **Velvet doors:** two deep-burgundy velvet panels meet at a vertical gold ribbon, with a gold wax seal showing the couple's initials. A small "Click to Open Invitation" label sits beside it.
3. **Open:** clicking the seal parts the doors sideways. The 3D room is already rendering live behind them.
4. **Fly-back:** the camera starts close on the front flower stands and eases back to a wide shot of the stage (≈ 3–4 s).
5. **Stage, idle:** the camera **never stops**. It drifts slowly along a path, so the front flower stands slide past the backdrop (parallax). A butterfly flutters around. The couple's names float in the scene. A round "View Invitation" button sits over the scene.
6. **View Invitation:** the camera flies to a nightstand (≈ 2 s), and the focus pulls onto a standing invitation card. The curtain behind blurs. Overlay controls appear: a "Close Invite" X at the top, a "View more wedding information" pill, and round icon buttons for **Gift Registry**, **RSVP** and **Gallery**.
7. **Press and hold the card:** the camera dollies in until the card fills most of the view, and the focus moves to the card while the vase in front blurs. On release it eases back.
8. **Close Invite:** the camera returns to the stage idle drift.

### 1.2 The realism, as a chain (each layer depends on the one above)

- **A renderer that simulates light.** We use offline Blender Cycles bakes plus three.js; the reference uses Unity.
  - **Lighting.** This has the most impact.
    - Soft directional "window" key light from upper right, casting a **patterned shadow (gobo)** of diagonal streaks across the curtain.
    - Darkened creases in the curtain folds, and soft contact shadows under furniture, vases and the couple's feet.
    - All of it baked into textures, so phones pay nothing at runtime.
  - **Materials and models.** Each one must react to that light.
    - Deep **shag rug** with visible fibres, not a flat white floor.
    - **Pleated backdrop curtain with swag drapes**, made from simulated cloth with real thickness and folds.
    - **Dense, photographic flower arrangements**: white anthuriums, roses, pampas grass and fern, in tall cream vases.
    - Invitation card with a **raised floral relief border**, so raking light shows the depth.
  - **Camera and lens.**
    - Constant slow drift, which gives parallax between depth layers.
    - Eased camera moves, like a camera on a slider; no linear moves.
    - **Depth of field** with focus pulls between shots.
  - **Final image treatment.** Warm colour grade, subtle bloom on the whites, a very slight radial colour fringe at the edges, a soft vignette and a whisper of grain.
- **The couple is a flat cut-out photo**, in the reference too. It reads as real because:
  - the feet are planted on the rug, with a contact shadow;
  - the photo's colours are matched to the room;
  - the camera path never shows the plane from the side.

### 1.3 What failed last time (do not repeat)

Our earlier attempt was built from page elements and drawn shapes. It looked worse because:
- the lighting was even, with no direction and no shadows;
- the couple floated, with no contact shadow;
- the flowers were low-detail and flat-shaded, so they read as paper;
- the floor was plain white;
- the camera was static, so nothing revealed depth;
- everything was equally sharp, with no depth of field.

Every acceptance check in section 10 targets one of these.

---

## 2. Architecture

- **Asset pipeline: Blender, headless and scripted.**
  - Install with `pip install bpy==5.3.0`. This needs **Python 3.13**, so create a 3.13 venv if needed.
  - Render with **Cycles on CPU** only. EEVEE needs a GPU and display context, which the sandbox doesn't have.
  - The scene is generated entirely by Python scripts, so it's reproducible and diffable. No hand-edited .blend files are the source of truth.
  - Outputs: glTF 2.0 (`.glb`) with baked lighting textures, camera path data and review stills.
- **Runtime: a web app.**
  - Vite + TypeScript + three.js, with vanilla three.js (no React).
  - `postprocessing` (pmndrs) for depth of field, bloom, LUT, vignette, colour fringe, grain and SMAA.
  - Camera choreography is our own spline + easing module. GSAP is allowed for UI tweens.
  - Meshes compressed with meshopt (`gltf-transform`); textures in KTX2 (Basis), decoded with `KTX2Loader`.
- **UI layer:** plain HTML/CSS over the canvas, for the loader, buttons, sheets and forms. Buttons that belong to 3D objects (View Invitation) follow projected 3D anchor points.
- **Per-couple data:** `couples/<slug>/config.json` plus `couples/<slug>/couple.png`, loaded at startup and selected by path or query.
- **Hosting:** Cloudflare Pages, a static build with a `_headers` file for long-cache immutable assets.

### 2.1 Repository layout

```
/blender
  build_scene.py      # creates every object, material, light, camera path
  cloth_sim.py        # curtain swags + pleats (cached sim → applied mesh)
  bake.py             # Cycles bakes, chunked & resumable (see 2.2)
  export.py           # glTF export + camera paths → JSON
  render_stills.py    # look-dev review stills per shot
/assets
  source/             # third-party sources (CC0 / licensed) + CREDITS.md
  generated/          # procedural textures, heightmaps
/web
  src/
    main.ts
    scene/            # loaders, materials, couple billboard, butterfly, rug shells
    camera/           # spline paths, easing, drift, focus pulls
    post/             # composer + quality tiers
    ui/               # loader, doors/seal, overlays, sheets (info, RSVP, gifts, gallery)
    config/           # schema + validation
  public/
    scene/            # exported .glb, .ktx2, paths.json, lut.cube
    couples/<slug>/   # config.json, couple.png, music.mp3 (optional)
  _headers
/qa
  shots.ts            # Playwright: screenshot every state at desktop + phone
  out/
Makefile              # make scene | make bake | make export | make web | make qa
CREDITS.md
```

### 2.2 Sandbox limits to design around

- Shell commands may time out after about 10 minutes, and background processes may be killed between turns. Make `bake.py` **chunked and resumable**: one object or texture per invocation, skip anything already up to date (compare against a hash of the inputs), and write progress to disk.
- Start bakes at low samples while look-developing (64–128) and do a final pass at 512–1024 with the denoiser on.
- Assume few CPU cores. Keep the scene to one room, and spend texel density where the camera actually goes.

---

## 3. Scene specification

Units are metres. The Y axis is up and the stage centre is at the origin. Positions are starting values; tune them in look-dev.

### 3.1 Layout

| Element | Placement | Notes |
|---|---|---|
| Backdrop curtain | z = −3.0, 8 m wide × 4.5 m tall | Floor-to-ceiling pleats (sheer ivory satin) |
| Swag drapes | In front of the backdrop, z ≈ −2.6 | 2–3 cloth swags crossing in big arcs, gathered at the top corners, from a cloth sim |
| Floor | Whole stage | Ivory shag rug, 6 × 4 m, over a pale floor |
| Couple billboard | (0, 0, −1.2), height ≈ 1.75 m | Feet at y = 0; see 3.4 |
| Front flower stands | (±1.6, 0, 0.6) | Tall cream urn vases, ~1.1 m arrangements; the main parallax layer |
| Rear arrangements | (±0.9, 0, −1.8) | Smaller, behind the couple |
| Nightstand set | (−1.3, 0, −1.4) | Cream two-drawer nightstand, round wooden knob, splayed legs; on top: a round cream vase with dried baby's-breath/gypsophila, two stacked books, the invitation card on a small stand |
| Names | ~(0.3, 2.4, −2.0) | In-scene text plane (runtime texture, 3.5) |
| Butterfly | Wanders in a box above the couple | Two wing quads with a flap animation; small and warm-toned |
| Velvet doors | Two planes just in front of the camera at load | See 3.6 |

### 3.2 Lighting (bake)

- **Key:** a large area light from the upper right outside the stage, warm (~4500 K), with a **gobo**: a window-pane or foliage pattern (procedural or CC0) projected so diagonal streaks fall across the curtain and swags. Must clearly show in the stage and invitation shots.
- **Fill:** a dim, broad cool fill from the front left.
- **Ambient:** a neutral studio HDRI (CC0) at low strength, or a uniform world colour.
- **Colour management:** AgX. Export the final grade as a `.cube` LUT for the runtime.
- **What gets baked:** the combined diffuse lighting (direct + indirect + AO) into each static object's lightmap or atlas texture. Furniture, rug, curtains, vases and flowers all count as static.

### 3.3 Materials and models

- **Curtains:** cloth sim for the swags (cache, then apply). Pleats built with modifiers. Satin sheen in the bake, plus a mild normal map at runtime for close-ups.
- **Shag rug, two layers:**
  1. Bake a Blender hair-particle rug into colour and normal textures for the base.
  2. At runtime, add **shell texturing** (12–24 shells, fewer on low-tier devices) using a fibre noise mask, so the fibres have real depth near the couple's feet and when the camera moves.
- **Flowers:**
  - Preferred: CC0 or properly licensed 3D models (anthurium, rose, pampas, fern), instanced into dense arrangements by script, then baked.
  - If the sandbox can't reach model sources, **ask Gef** before he downloads anything. Give each file's name, size and licence, and keep the total under 60 MB.
  - Fallback that uses almost no data: high-resolution cut-out flower photos on crossed cards. These look flatter, so keep them to the rear arrangements.
- **Invitation card:**
  - Raised floral relief from a procedurally generated heightmap: leaf and petal shapes drawn as SVG, blurred into height, then displaced in Blender.
  - Bake the relief's lighting into the border texture.
  - The card face text is **not baked**; it's a runtime canvas texture layered on the card's flat centre panel.
- **Nightstand, vase and books:** simple modelled forms with real bevels (no hard CG edges), a matte ceramic vase, and fine wood grain on the knob and legs.

### 3.4 Couple billboard (runtime)

- A plane at real-world height (from config, default 1.75 m) with feet exactly at y = 0, using the alpha from `couple.png`.
- **Contact shadow, two parts:**
  - a soft ellipse blob under the feet;
  - a **silhouette shadow**: the alpha mask squashed onto the floor away from the key light and blurred, at low opacity.
- **Colour match:** shader uniforms from config for exposure, colour temperature and saturation, plus a faint warm light wrap at the edges so the cut-out sits in the room's light.
- **Hide the flatness:** the camera paths keep the viewing angle to the plane within ±15°. The billboard does not rotate.
- Shell rug fibres in front of the feet should partly cover the shoes.

### 3.5 Runtime-generated textures (per couple)

- **Names:** rendered to a canvas, then a texture on a plane, so they get depth of field and grade with the scene. Two lines in a light serif (self-hosted Cormorant Garamond or similar, OFL licence) with a large script "&" in the accent colour from config.
- **Card face:** "Kindly join us for the wedding of", names, date | time, ceremony venue, reception venue, and the hint "Hold down on invite for a closer view". Rendered at 2048 px tall, crisp.
- **Seal monogram:** the couple's initials as a normal and height map, applied to a 3D wax-seal mesh with a gold metallic look.

### 3.6 Velvet doors and seal

- These are rendered **in the 3D scene**, so the doors get the same grade and grain as everything else.
- **Doors:** two planes just in front of the camera's start position, with a velvet texture and fibre normal map and a sheen term. The vertical gold ribbon is a strip with a satin highlight.
- **Seal:** the 3D wax seal at the ribbon centre. It gets a hover glow and a pointer cursor.
- **Opening:** clicking the seal makes it lift slightly, then the doors slide apart (≈ 1.4 s, ease-in-out). The fly-back starts about 0.3 s after the doors begin moving.
- **Loading:** show the doors as soon as the core assets are ready, and stream the rest of the scene behind them. If the guest clicks before everything has loaded, the seal pulses and a small "Preparing…" appears until it's ready.

---

## 4. Camera choreography

Each shot is a camera position spline, a look-at spline, a focus distance and an aperture. Author them in `build_scene.py` (or `paths.json`) and play them in `camera/`.

| Shot | Path | Duration / easing | Lens |
|---|---|---|---|
| S0 Doors | Static, slight breathing (±1 cm) | — | Doors sharp |
| S1 Fly-back | Start low and close between the front flower stands, end at the stage wide shot | 3.5 s, easeInOutCubic | Focus moves from the flowers to the couple |
| S2 Stage idle | A closed loop around the wide shot: lateral ±0.45 m, height ±0.08 m, yaw ±4°, period ~24 s | Continuous, smooth | Focus on the couple, gentle depth of field |
| S3 To invitation | From the current point on S2 to the nightstand framing | 2.2 s, easeInOutQuart | Focus pull onto the card; the backdrop goes clearly soft |
| S3 idle | Small drift (±3 cm, ±1°) | Continuous | Card sharp |
| S4 Hold | Dolly in until the card fills ~75% of the frame height | 1.0 s in / 0.8 s out | Focus on the card; the vase in front goes soft |
| S5 Close invite | Back to S2, joining the loop smoothly | 2.2 s | Focus back to the couple |

- **Pointer parallax:** in every idle shot, add a gentle offset that follows the pointer (≤ 1.5°), smoothed. Phone gyroscope is optional, behind a permission tap.
- **Interruptions:** any shot can be interrupted. Always blend from the camera's current position, never jump.
- **Reduced motion:** if `prefers-reduced-motion` is set, replace flights with 300 ms crossfades and turn the drift off.

---

## 5. Post-processing

Order: depth of field → bloom (threshold high, intensity low, whites only) → tone mapping (AgX, or ACES if AgX isn't available) → LUT (the exported `.cube`) → colour fringe (radial, tiny, edges only) → vignette (soft) → grain (very subtle, animated) → SMAA.

**Quality tiers**, chosen at startup by a quick GPU and frame-time probe, with a downgrade if frame times stay above 22 ms:

| Tier | Pixel ratio cap | Depth of field | Rug shells | Bloom |
|---|---|---|---|---|
| High | 2.0 | Full bokeh | 24 | On |
| Medium | 1.5 | Half-resolution | 12 | On |
| Low | 1.0 | Cheap blur fallback | 6 | Off |

---

## 6. UI and features

- **Loader:** rings emblem and thin progress bar, driven by the real loading progress.
- **Doors and seal** as in 3.6. The label reads "Dear {guest}," when the link has `?to=Name`, and "Hi Guest," otherwise.
- **View Invitation button:** a round icon button with a label, anchored to a 3D point in front of the couple.
- **Invitation view controls:** "Close Invite" X at the top, the "View more wedding information" pill, and icon buttons for Gift Registry, RSVP and Gallery. These open **sheets inside the page**, never an outside app:
  - **Info:** live countdown, ceremony and reception venues with Google Maps links, order of the day, dress code with colour swatches, the couple's story, contact people.
  - **RSVP:** name, attending yes/no, number of guests (up to a maximum from config), message. If config has an `endpoint`, POST the reply as JSON. Otherwise open WhatsApp with a pre-filled message to the couple's number.
  - **Gifts:** bank accounts with Copy buttons, plus optional registry links.
  - **Gallery:** a grid of photos from URLs (Cloudflare R2), a lightbox, and an optional "Share your photos" link.
- **Music (optional):** starts only after the seal click, never autoplays, with a mute toggle.
- **Accessibility:** every control is keyboard-reachable with visible focus. Sheets trap focus and close on Esc. The canvas has a text alternative summarising the invitation.

---

## 7. Config schema (`couples/<slug>/config.json`)

```jsonc
{
  "slug": "adaeze-tobenna",
  "partner1": "Adaeze", "partner2": "Tobenna",
  "initials": "AT",
  "date": "2026-12-29T10:00:00+01:00", "timeZone": "Africa/Lagos",
  "ceremony":  { "name": "", "area": "", "time": "10:00 AM", "mapsUrl": "" },
  "reception": { "name": "", "area": "", "mapsUrl": "" },
  "schedule":  [ { "time": "", "item": "" } ],
  "dressCode": { "note": "", "colors": ["#5a2a1f", "#d8c7a0"] },
  "story": "", "contacts": [ { "name": "", "phone": "" } ],
  "theme": { "accent": "#a51d4a", "doorVelvet": "#3b0a17", "gold": "#c9a24a" },
  "couple": { "image": "couple.png", "heightM": 1.75, "exposure": 0, "temperature": 0, "saturation": 1 },
  "rsvp": { "endpoint": "", "whatsapp": "2348000000000", "maxGuests": 4 },
  "gifts": { "note": "", "accounts": [ { "bank": "", "name": "", "number": "" } ], "registries": [] },
  "gallery": [], "uploadUrl": "", "music": ""
}
```

Validate the config at startup. If it's invalid, show a clear message on the loader screen, not a blank page.

---

## 8. Performance budget

| Item | Target | Hard limit |
|---|---|---|
| Data needed before the doors are clickable | ≤ 2.5 MB | 3.5 MB |
| Total first visit | ≤ 6 MB | 8 MB |
| Hero textures (curtain, rug, card) | 2048², KTX2 UASTC | — |
| Other textures | ≤ 1024², KTX2 ETC1S | — |
| Draw calls (stage shot) | < 80 | 120 |
| Frame rate | 60 on a mid-range 2023 Android, 60 on iPhone 12 or newer | Never below 30 on the Low tier |
| GPU memory | < 250 MB | Must not crash iOS Safari |

- Stream the assets in order: doors, then the stage, then the flowers, then the nightstand set and its high-resolution textures.
- Under `_headers`, serve `/scene/*` and `/couples/*` with long-lived immutable cache headers. Put a content hash in every asset filename.

---

## 9. Milestones (deliver and get approval at each)

1. **M1 graybox:** grey boxes for every element, all camera shots, every UI state wired up. Send a Playwright contact sheet of all the states.
2. **M2 look-dev:** the Blender scene with real materials and the baked key light and gobo. Send Cycles stills of S2, S3 and S4 (light JPEGs) for Gef to approve **before** the final bakes.
3. **M3 integration:** baked glTF in three.js, post-processing, couple billboard with its shadows, rug shells. Send a contact sheet comparing the Blender still and the web screenshot for each shot. They should look alike.
4. **M4 features:** sheets, RSVP, gifts, gallery, config, guest name, music, reduced motion.
5. **M5 performance and deploy:** quality tiers, budget checks, Cloudflare Pages deploy, and a short README on adding a new couple.

---

## 10. Acceptance checks (QA must screenshot each one)

- [ ] The key light's **gobo streaks are visible** on the curtain in the stage and invitation shots.
- [ ] The curtain shows **real folds with darker creases**, not a flat texture.
- [ ] The rug reads as **shag with fibre depth**, and fibres partly cover the couple's shoes.
- [ ] The couple **stands on the floor** with a visible contact shadow and a silhouette shadow, and their colours match the room.
- [ ] Flowers read as **dense and photographic**, not low-detail or paper-like.
- [ ] The camera **never fully stops** in idle shots, and the front flower stands move visibly against the backdrop.
- [ ] Every camera move is eased with no snaps, including when interrupted mid-move.
- [ ] **Depth of field:** the backdrop is soft in S3, and the vase is soft and the card sharp in S4.
- [ ] Bloom, LUT, colour fringe, vignette and grain are present but subtle. Nobody should notice them individually.
- [ ] Changing `config.json` (names, date, venues, photo, accent colour) updates everything **without re-baking**.
- [ ] Budgets in section 8 are met, checked by a script that prints the transferred bytes per loading stage.
- [ ] Works at 390×844 and 1440×900 in Chromium and WebKit (Playwright), with the controls usable by touch.
- [ ] No WedX assets, code, branding or network calls anywhere in the repo.

---

## 11. Inputs needed from Gef (ask only when a milestone needs them)

- The couple's details and a transparent cut-out PNG of them (needed by M3; use a placeholder silhouette until then).
- Approval of the look-dev stills at M2.
- Flower models, only if the sandbox can't reach CC0 sources; ask with exact files and sizes (section 3.3).
- The RSVP endpoint (optional), the R2 gallery URLs and the upload page URL from the wedding photo site.
