import {
  Color, DoubleSide, Group, LineBasicMaterial, LineSegments, Mesh, MeshBasicMaterial, Points,
  ShaderMaterial, TextureLoader, Vector3, type Material, type Object3D, type Texture,
} from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { MeshoptDecoder } from "three/examples/jsm/libs/meshopt_decoder.module.js";
import type { Tier } from "../post/tiers";
import { RugShells } from "./rug";

/** Which baked task replaces which graybox stand-ins (layout object names). */
export const TASK_OF: Record<string, string> = {
  floor: "room", ceiling: "room", wallL: "room", wallR: "room",
  rug: "rug", backdrop: "backdrop", swagA: "drapes", swagB: "drapes", valance: "drapes",
  standFL_vase: "urns", standFR_vase: "urns", rearL_vase: "urns", rearR_vase: "urns",
  standFL_flw: "flowers_FL", standFR_flw: "flowers_FR", rearL_flw: "flowers_rearL", rearR_flw: "flowers_rearR",
  nightstand: "nightstand", ns_legs: "nightstand", ns_vase: "nightstand", ns_books: "nightstand", ns_gyp: "flowers_ns",
};

export interface BakedStage {
  group: Group;
  tasks: Set<string>;
  rug: RugShells | null;
  /** The baked card (relief lighting) with the runtime text layered on it, if the card bake exists. */
  card: Mesh | null;
}

/** Linear colour of the card paper in the bake (materials.py card_paper #f8f4ea). */
const PAPER = new Color("#f8f4ea");

/**
 * Loads the baked room (stage.glb). Every material is unlit: the bake holds all
 * the light. Colours are stored as sRGB(L / s) and `extras.scale` = s restores
 * the HDR range for bloom and the grade.
 */
export async function loadBakedStage(url: string, cardText: Texture, tier: Tier, onProgress?: () => void): Promise<BakedStage | null> {
  const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder);
  let gltf;
  try {
    gltf = await loader.loadAsync(url);
  } catch {
    return null; // not exported yet → graybox
  }
  onProgress?.();
  const group = new Group();
  group.name = "baked";
  const tasks = new Set<string>();
  let rug: RugShells | null = null;
  let card: Mesh | null = null;
  const nodes: Object3D[] = [...gltf.scene.children];
  for (const node of nodes) {
    const task = (node.userData as { bake?: string }).bake;
    if (!task) continue;
    tasks.add(task);
    group.add(node);
    node.traverse((o) => {
      const m = (o as Mesh).material as Material | undefined;
      if (!m) return;
      const ud = m.userData as { scale?: number; points?: boolean; lines?: boolean; pampas?: boolean };
      const s = ud.scale ?? 1;
      if (o instanceof Points) {
        o.material = floretMaterial(s, tier);
      } else if (o instanceof LineSegments) {
        // Stems are sub-pixel at stage distance: draw them faint so they read as fine haze, not scribbles.
        const lm = new LineBasicMaterial({ vertexColors: true, transparent: true, opacity: 0.55, depthWrite: false });
        lm.color.setScalar(s);
        o.material = lm;
      } else if (o instanceof Mesh) {
        const bm = m as MeshBasicMaterial;
        bm.color.setScalar(s);
        if (bm.map) bm.map.anisotropy = 4;
        if (ud.pampas) { bm.alphaTest = 0.35; bm.side = DoubleSide; bm.transparent = false; }
        if (task === "card") {
          o.material = cardMaterial(bm, cardText, s);
          card = o;
        }
      }
    });
    if (task === "rug") {
      const rugMesh = node as Mesh;
      const ex = (rugMesh.userData as { rug: { size: [number, number]; centre: [number, number] } }).rug;
      const nUrl = new URL("tex/rug_normal.webp", new URL(url, location.href)).href;
      const normal = await new TextureLoader().loadAsync(nUrl).catch(() => null);
      const bm = rugMesh.material as MeshBasicMaterial;
      rug = new RugShells(bm.map!, normal, bm.color.r, ex.size, ex.centre, tier.rugShells);
      group.add(rug.group);
    }
  }
  return { group, tasks, rug, card };
}

/**
 * Card: baked paper + relief light, with the runtime text "printed" on it — the
 * ink takes the same light as the paper under it.
 */
function cardMaterial(base: MeshBasicMaterial, text: Texture, scale: number): ShaderMaterial {
  text.flipY = false; // glTF UVs: v = 0 at the top edge
  text.needsUpdate = true;
  return new ShaderMaterial({
    uniforms: {
      baked: { value: base.map },
      text: { value: text },
      scale: { value: scale },
      paper: { value: new Vector3(PAPER.r, PAPER.g, PAPER.b) },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
    fragmentShader: /* glsl */ `
      uniform sampler2D baked, text; uniform float scale; uniform vec3 paper;
      varying vec2 vUv;
      void main() {
        vec3 light = texture2D(baked, vUv).rgb * scale;     // paper albedo × light (linear)
        vec4 ink = texture2D(text, vUv);                     // runtime text, transparent paper
        vec3 col = mix(light, light * ink.rgb / paper, ink.a);
        gl_FragColor = vec4(col, 1.0);
      }`,
  });
}

/** Gypsophila florets: round, soft-edged points sized in world units (≈ 2–3 mm). */
function floretMaterial(scale: number, tier: Tier): ShaderMaterial {
  return new ShaderMaterial({
    uniforms: { scale: { value: scale }, pxPerUnit: { value: 800 }, minPx: { value: tier.name === "low" ? 1.0 : 1.4 } },
    vertexShader: /* glsl */ `
      attribute float _radius; attribute vec4 color;
      uniform float pxPerUnit, minPx;
      varying vec3 vCol; varying float vFade;
      void main() {
        vec4 mv = modelViewMatrix * vec4(position, 1.0);
        gl_Position = projectionMatrix * mv;
        float px = 2.0 * _radius * 1.6 * pxPerUnit / -mv.z;
        gl_PointSize = max(px, minPx);
        vFade = clamp(px / minPx, 0.25, 1.0);              // sub-pixel florets fade instead of shimmering
        vCol = color.rgb;
      }`,
    fragmentShader: /* glsl */ `
      uniform float scale; varying vec3 vCol; varying float vFade;
      void main() {
        vec2 d = gl_PointCoord * 2.0 - 1.0;
        float r = dot(d, d);
        if (r > 1.0) discard;
        // Lit dome: slightly brighter centre, darker rim.
        vec3 col = vCol * scale * mix(1.12, 0.7, r);
        gl_FragColor = vec4(col, 1.0);
        if (vFade < 1.0 && fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453) > vFade) discard;
      }`,
  });
}

/** Keep floret size right as the viewport changes: pixels per world unit at distance 1. */
export function updateFloretScale(root: Object3D, viewportHeightPx: number, vfovDeg: number) {
  const k = viewportHeightPx / (2 * Math.tan((vfovDeg * Math.PI) / 360));
  root.traverse((o) => {
    if (o instanceof Points && o.material instanceof ShaderMaterial) o.material.uniforms.pxPerUnit.value = k;
  });
}

/** Hide graybox stand-ins that a baked task now covers. */
export function hideBakedGraybox(graybox: Group, tasks: Set<string>) {
  for (const o of graybox.children) {
    const t = TASK_OF[o.name];
    if (t && tasks.has(t)) o.visible = false;
  }
}
