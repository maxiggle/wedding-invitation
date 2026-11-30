# Wedding invitation build. Blender work runs headless in a Python 3.13 venv
# with bpy==5.3.0 (Cycles on CPU). Create it once with `make setup`.
BLENDER_PY ?= .venv/bin/python
PREVIEW_PORT ?= 4173

.PHONY: setup scene bake export paths web dev qa placeholders clean

setup:            ## Python 3.13 venv with Blender (bpy) + Pillow, and web deps
	uv venv -p 3.13 .venv
	VIRTUAL_ENV=.venv uv pip install bpy==5.3.0 pillow
	cd web && npm ci

scene:            ## (M2) generate the Blender scene from blender/layout.json
	$(BLENDER_PY) blender/build_scene.py

bake:             ## (M2) chunked, resumable Cycles bakes
	$(BLENDER_PY) blender/bake.py

export:           ## layout + camera paths -> web/public/scene/paths.json (glTF export lands in M3)
	python3 blender/export.py --paths-only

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
