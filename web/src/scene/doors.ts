import {
  CanvasTexture, Color, CylinderGeometry, Group, MathUtils, Mesh, MeshPhysicalMaterial, MeshStandardMaterial,
  NoColorSpace, PerspectiveCamera, PlaneGeometry, PointLight, RepeatWrapping, SRGBColorSpace, Vector3,
} from "three";
import type { CoupleConfig } from "../config/schema";
import { DOOR_DIST } from "../camera/shots";
import { ease } from "../camera/easing";
import { makeSealTextures } from "./textures";

/** Procedural fibre normal map for velvet (fine vertical pile + soft mottling). */
function velvetNormal(): CanvasTexture {
  const S = 256;
  const c = document.createElement("canvas");
  c.width = c.height = S;
  const ctx = c.getContext("2d")!;
  const img = ctx.createImageData(S, S);
  const h = new Float32Array(S * S);
  for (let y = 0; y < S; y++) for (let x = 0; x < S; x++) {
    h[y * S + x] = Math.random() * 0.6 + 0.4 * Math.sin((x / S) * Math.PI * 2 * 3 + Math.sin(y / 23) * 2) * 0.5;
  }
  for (let y = 0; y < S; y++) for (let x = 0; x < S; x++) {
    const hx = h[y * S + ((x + 1) % S)] - h[y * S + ((x + S - 1) % S)];
    const hy = h[((y + 1) % S) * S + x] - h[((y + S - 1) % S) * S + x];
    const i = (y * S + x) * 4;
    img.data[i] = 128 - hx * 40; img.data[i + 1] = 128 + hy * 40; img.data[i + 2] = 255; img.data[i + 3] = 255;
  }
  ctx.putImageData(img, 0, 0);
  const t = new CanvasTexture(c);
  t.wrapS = t.wrapT = RepeatWrapping;
  t.colorSpace = NoColorSpace;
  t.repeat.set(6, 10);
  return t;
}

/** Folded velvet panel: real geometry folds so the key light rakes across them. */
function doorGeometry(side: -1 | 1): PlaneGeometry {
  const g = new PlaneGeometry(1, 1, 96, 8);
  const p = g.attributes.position;
  for (let i = 0; i < p.count; i++) {
    const x = p.getX(i) + 0.5; // 0..1 across the panel
    const y = p.getY(i) + 0.5;
    const edge = side === -1 ? x : 1 - x; // 1 at the meeting seam
    const folds = Math.sin(x * Math.PI * 7 + y * 0.6) * 0.5 + Math.sin(x * Math.PI * 13.3) * 0.2;
    p.setZ(i, folds * 0.012 * (1 - 0.7 * edge) - (1 - edge) * 0.004);
  }
  g.computeVertexNormals();
  return g;
}

/**
 * Velvet doors + gold ribbon + wax seal. They hang from the camera just in
 * front of the lens, so they always cover the viewport and get the same
 * post-processing (grade, grain) as the room behind them.
 */
export class Doors {
  readonly group = new Group();
  private left = new Group();
  private right = new Group();
  readonly seal: Mesh;
  private sealMat: MeshStandardMaterial;
  private light = new PointLight(0xffe2c0, 0.0, 2.2, 2);
  private halfW = 1;
  private halfH = 1;
  private hover = 0;
  private hoverTarget = 0;
  private pulse = 0;
  /** 0 = closed, 1 = fully open. */
  openT = 0;
  opening = false;
  private sealLift = 0;
  private openDuration = 1.4;

  constructor(cfg: CoupleConfig) {
    const velvet = new Color(cfg.theme.doorVelvet);
    const mat = new MeshPhysicalMaterial({
      color: velvet, roughness: 0.82, metalness: 0,
      sheen: 1, sheenColor: new Color(velvet).lerp(new Color("#ff9db8"), 0.35), sheenRoughness: 0.35,
      normalMap: velvetNormal(),
    });
    const gold = new Color(cfg.theme.gold);
    const ribbonMat = new MeshPhysicalMaterial({ color: gold, metalness: 0.75, roughness: 0.32, sheen: 0.4, sheenColor: gold });
    for (const [grp, side] of [[this.left, -1], [this.right, 1]] as const) {
      const panel = new Mesh(doorGeometry(side), mat);
      panel.name = side < 0 ? "doorL" : "doorR";
      grp.add(panel);
      const ribbon = new Mesh(new PlaneGeometry(1, 1), ribbonMat);
      ribbon.name = "ribbon";
      grp.add(ribbon);
      this.group.add(grp);
    }
    const tex = makeSealTextures(cfg);
    tex.color.colorSpace = SRGBColorSpace;
    this.sealMat = new MeshStandardMaterial({
      map: tex.color, normalMap: tex.normal, metalness: 0.85, roughness: 0.38,
      emissive: new Color(cfg.theme.gold), emissiveIntensity: 0,
    });
    const rimMat = new MeshStandardMaterial({ color: gold.clone().multiplyScalar(0.8), metalness: 0.85, roughness: 0.45 });
    const geo = new CylinderGeometry(1, 1.04, 0.22, 72, 1);
    geo.rotateX(Math.PI / 2);
    this.seal = new Mesh(geo, [rimMat, this.sealMat, rimMat]);
    this.seal.name = "seal";
    this.group.add(this.seal);
    this.light.position.set(-0.12, 0.18, 0.1);
    this.group.add(this.light);
    this.light.intensity = 0.25;
  }

  /** Fit the doors to the camera frustum at DOOR_DIST. Call on resize. */
  fit(cam: PerspectiveCamera) {
    const halfH = DOOR_DIST * Math.tan(MathUtils.degToRad(cam.fov) / 2) * 1.12;
    const halfW = halfH * cam.aspect * 1.02;
    this.halfW = halfW; this.halfH = halfH;
    this.group.position.set(0, 0, -DOOR_DIST);
    const ribbonW = Math.min(halfW, halfH) * 0.09;
    for (const [grp, side] of [[this.left, -1], [this.right, 1]] as const) {
      const panel = grp.getObjectByName(side < 0 ? "doorL" : "doorR")!;
      panel.scale.set(halfW * 1.04, halfH * 2, 1);
      panel.position.set((side * halfW) / 2, 0, 0);
      const ribbon = grp.getObjectByName("ribbon")!;
      ribbon.scale.set(ribbonW / 2, halfH * 2, 1);
      ribbon.position.set((side * ribbonW) / 4, 0, 0.0015);
    }
    const r = Math.min(halfW, halfH) * 0.16;
    this.seal.scale.setScalar(r);
    this.sealRadius = r;
  }
  sealRadius = 0.02;

  setHover(on: boolean) { this.hoverTarget = on ? 1 : 0; }
  /** Seal pulses while the scene is still preparing. */
  setPulsing(on: boolean) { this.pulse = on ? Math.max(this.pulse, 0.0001) : 0; }

  /** Begin opening. Resolves when the doors are fully apart. */
  open(reducedMotion: boolean): Promise<void> {
    this.opening = true;
    this.openDuration = reducedMotion ? 0.3 : 1.4;
    return new Promise((res) => { this.onOpened = res; });
  }
  private onOpened: (() => void) | null = null;
  private openClock = 0;

  /** Seconds since the doors started sliding (the seal lift happens first). */
  get slideTime(): number { return Math.max(0, this.openClock - 0.25); }

  update(dt: number, t: number) {
    this.hover += (this.hoverTarget - this.hover) * (1 - Math.exp(-dt * 10));
    let pulse = 0;
    if (this.pulse > 0) { this.pulse += dt; pulse = 0.5 + 0.5 * Math.sin(this.pulse * 6); }
    this.sealMat.emissiveIntensity = 0.06 + this.hover * 0.22 + pulse * 0.18;

    if (this.opening) {
      this.openClock += dt;
      this.sealLift = Math.min(1, this.openClock / 0.25);
      this.openT = Math.min(1, this.slideTime / this.openDuration);
      if (this.openT >= 1 && this.onOpened) { this.onOpened(); this.onOpened = null; this.group.visible = false; }
    }
    const e = ease("easeInOutCubic", this.openT);
    const lift = ease("easeOutCubic", this.sealLift);
    const off = e * this.halfW * 1.25;
    this.left.position.x = -off;
    this.right.position.x = off;
    this.left.rotation.y = e * 0.25;
    this.right.rotation.y = -e * 0.25;
    const breathe = 1 + Math.sin(t * 2.2) * 0.004 + pulse * 0.04 + this.hover * 0.03;
    const sealScale = this.sealRadius * breathe * (1 + lift * 0.12) * (1 - ease("easeInOutCubic", Math.min(1, this.openT * 2.2)));
    this.seal.scale.setScalar(Math.max(1e-5, sealScale));
    this.seal.position.set(0, 0, 0.006 + lift * 0.02);
    this.light.intensity = 0.25 * (1 - e);
  }

  /** Seal centre in camera space (for the HTML hit target). */
  sealWorld(out = new Vector3()) { return this.seal.getWorldPosition(out); }
  get halfWidth() { return this.halfW; }
  get halfHeight() { return this.halfH; }
}
