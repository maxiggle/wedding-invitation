import "./ui/styles.css";
import { SRGBColorSpace, TextureLoader, type Texture } from "three";
import { App } from "./app";
import type { SceneData } from "./camera/shots";
import { loadConfig, resolveAsset, resolveSlug } from "./config/load";
import { ConfigError } from "./config/schema";
import { FONT_COUNT, loadFonts } from "./scene/fonts";
import { Loader } from "./ui/loader";
import { makeCardTexture } from "./scene/textures";
import type { Pose } from "./camera/pose";

declare global { interface Window { __wi?: unknown } }

async function loadTexture(url: string): Promise<Texture> {
  const t = await new TextureLoader().loadAsync(url);
  t.colorSpace = SRGBColorSpace;
  t.anisotropy = 4;
  return t;
}

async function boot() {
  const loader = new Loader();
  const canvas = document.getElementById("gl") as HTMLCanvasElement;
  const params = new URLSearchParams(location.search);
  const holdLoader = params.get("hold") === "loader";

  try {
    // Core: everything the doors need (config, fonts, couple photo, scene paths).
    loader.add(FONT_COUNT);
    const fonts = loadFonts(() => loader.tick());
    const { config, baseUrl } = await loader.track(loadConfig(resolveSlug()));
    const [data, coupleTex] = await Promise.all([
      loader.track(fetch("/scene/paths.json").then((r) => { if (!r.ok) throw new Error(`scene data missing (${r.status})`); return r.json() as Promise<SceneData>; })),
      loader.track(loadTexture(resolveAsset(baseUrl, config.couple.image)).catch(() => {
        throw new ConfigError([`couple photo "${config.couple.image}" could not be loaded`]);
      })),
      fonts,
    ]);
    if (!document.createElement("canvas").getContext("webgl2")) {
      throw new ConfigError(["This device's browser can't display 3D (WebGL 2 is unavailable). Please try a newer browser."]);
    }
    if (holdLoader) return; // QA: freeze on the loader

    const app = new App(canvas, config, baseUrl, data, coupleTex);
    loader.add(1);
    const stage = app.loadStage(() => loader.tick());
    // Doors are clickable as soon as the core is ready; the stage streams in behind them.
    app.showDoors();

    if (params.has("qa")) {
      // Deterministic screenshots: the 3D runs on a manual clock, so UI transitions are instant too.
      document.body.classList.add("qa");
      const ready = stage.then(() => true);
      window.__wi = {
        app,
        ready,
        info: () => app.info(),
        advance: (sec: number, fps = 30) => {
          const n = Math.max(1, Math.round(sec * fps));
          for (let i = 0; i < n; i++) app.step(1 / fps);
          app.render(1 / fps);
          return app.info();
        },
        render: () => app.render(1 / 30),
        open: () => app.open(),
        viewInvite: () => app.viewInvite(),
        closeInvite: () => app.closeInvite(),
        holdStart: () => app.holdStart(),
        holdEnd: () => app.holdEnd(),
        sheet: (n: "info" | "rsvp" | "gifts" | "gallery") => app.sheets.open(n),
        closeSheet: () => app.sheets.close(),
        lightbox: (i: number) => app.sheets.openLightbox(i),
        trace: app.trace,
        /** Park the camera anywhere (QA close-ups): static pose, no drift or parallax. */
        look: (pos: number[], target: number[], fov = 35, focus?: number, bokeh = 1.5, focusRange = 1.5) => {
          app.director.cut({
            name: "qa-look", parallax: false,
            pose: (_t: number, _a: number, _m: number, out: Pose) => {
              out.pos.set(pos[0], pos[1], pos[2]);
              out.target.set(target[0], target[1], target[2]);
              out.fov = fov;
              out.focus = focus ?? out.pos.distanceTo(out.target);
              out.bokeh = bokeh;
              out.focusRange = focusRange;
              return out;
            },
          });
        },
        /** Runtime card face as PNG data URL (used for Blender look-dev stills only). */
        cardFace: (paper = false) => (makeCardTexture(config, paper).image as HTMLCanvasElement).toDataURL("image/png"),
      };
    }
  } catch (e) {
    console.error(e);
    if (e instanceof ConfigError) loader.showError("This invitation couldn't be opened", e.problems);
    else loader.showError("Something went wrong", [(e as Error).message || String(e)]);
  }
}

void boot();
