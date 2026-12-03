# Wedding invitation build. Blender work runs headless in a Python 3.13 venv
# with bpy==5.3.0 (Cycles on CPU). Create it once with `make setup`.
BLENDER_PY ?= .venv/bin/python
PREVIEW_PORT ?= 4173

.PHONY: setup relief card-face scene scene-preview lookdev bake glb compare export paths web dev qa placeholders clean

setup:            ## Python 3.13 venv with Blender (bpy) + Pillow, and web deps
	uv venv -p 3.13 .venv
	VIRTUAL_ENV=.venv uv pip install bpy==5.3.0 pillow
	cd web && npm ci

relief:           ## procedural heightmap for the card's raised border
	$(BLENDER_PY) blender/relief.py

card-face:        ## runtime card text as a PNG, for look-dev stills only (needs the preview server)
	node tools/card_face.mjs

scene:            ## generate the Blender scene from blender/layout.json -> blender/out/scene.blend
	$(BLENDER_PY) blender/build_scene.py

scene-preview:    ## same at reduced rug/flower density, for quick look-dev iterations
	$(BLENDER_PY) blender/build_scene.py --preview

LOOKDEV_SHOTS ?= S2 S3 S4
lookdev: scene    ## Cycles look-dev stills + the review sheet (review/m2/lookdev.jpg)
	for s in $(LOOKDEV_SHOTS); do $(BLENDER_PY) blender/render_stills.py --shot $$s --samples 128 --width 1280 --out blender/out/stills; done
	$(BLENDER_PY) blender/render_stills.py --shot S2_phone --samples 128 --width 1200 --out blender/out/stills
	mkdir -p review/m2
	cp blender/out/stills/*.jpg review/m2/
	$(BLENDER_PY) qa/m2_sheet.py blender/out/stills review/m2/lookdev.jpg

bake:             ## chunked, resumable Cycles bakes → assets/baked/ (re-run to resume; `bake.py --status`)
	while true; do $(BLENDER_PY) blender/bake.py --next; rc=$$?; [ $$rc -eq 0 ] || break; done; [ $$rc -eq 3 ]

export:           ## layout + camera paths -> web/public/scene/paths.json
	python3 blender/export.py --paths-only

glb:              ## baked results -> web/public/scene/stage.glb, tex/*.webp, grade.cube/png (run after bakes)
	$(BLENDER_PY) blender/export_glb.py

compare: web      ## M3: web vs Blender stills, shot for shot -> review/m3/compare.jpg
	mkdir -p qa/out
	cd web && npx vite preview --port $(PREVIEW_PORT) --strictPort > ../qa/out/preview.log 2>&1 & echo $$! > qa/out/.preview.pid; \
	  sleep 2; QA_URL=http://localhost:$(PREVIEW_PORT) QA_PYTHON=$(BLENDER_PY) node qa/compare.ts; status=$$?; \
	  kill `cat qa/out/.preview.pid` 2>/dev/null; exit $$status

paths: export     ## offline check of every camera move (couple angle, speed)
	cd web && npm run -s paths

web: export       ## production build -> web/dist
	cd web && npm run build

dev:
	cd web && npx vite

qa: web           ## screenshot every state at desktop + phone, build contact sheets in qa/out
	mkdir -p qa/out
	cd web && npx vite preview --port $(PREVIEW_PORT) --strictPort > ../qa/out/preview.log 2>&1 & echo $$! > qa/out/.preview.pid; \
	  sleep 2; \
	  QA_URL=http://localhost:$(PREVIEW_PORT) QA_PYTHON=$(BLENDER_PY) node qa/shots.ts; status=$$?; \
	  kill `cat qa/out/.preview.pid` 2>/dev/null; exit $$status

placeholders:     ## regenerate the placeholder couple silhouette + sample gallery
	node tools/placeholders.mjs

clean:
	rm -rf web/dist qa/out
