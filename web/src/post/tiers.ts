export type TierName = "high" | "medium" | "low";

export interface Tier {
  name: TierName;
  pixelRatioCap: number;
  dofResolution: number; // DOF internal resolution scale
  rugShells: number;
  bloom: boolean;
  shadowMap: number; // graybox only
}

export const TIERS: Record<TierName, Tier> = {
  high: { name: "high", pixelRatioCap: 2.0, dofResolution: 1.0, rugShells: 24, bloom: true, shadowMap: 2048 },
  medium: { name: "medium", pixelRatioCap: 1.5, dofResolution: 0.5, rugShells: 12, bloom: true, shadowMap: 1024 },
  low: { name: "low", pixelRatioCap: 1.0, dofResolution: 0.25, rugShells: 6, bloom: false, shadowMap: 512 },
};

const ORDER: TierName[] = ["high", "medium", "low"];

/** Startup guess from the GPU string + screen; refined by the frame-time monitor. */
export function initialTier(gl: WebGLRenderingContext | WebGL2RenderingContext, override?: string | null): Tier {
  if (override && override in TIERS) return TIERS[override as TierName];
  let renderer = "";
  try {
    const ext = gl.getExtension("WEBGL_debug_renderer_info");
    renderer = String(ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER)).toLowerCase();
  } catch { /* ignore */ }
  if (/swiftshader|llvmpipe|software|basic render/.test(renderer)) return TIERS.low;
  const mobile = matchMedia("(pointer: coarse)").matches;
  if (/mali-g(5|7)\d|adreno \(tm\) (5|6[0-3])|powervr|apple gpu/.test(renderer) && mobile) return TIERS.medium;
  if (mobile && (navigator.hardwareConcurrency ?? 8) <= 4) return TIERS.low;
  return mobile ? TIERS.medium : TIERS.high;
}

/**
 * Watches frame times; if they stay above 22 ms for ~2 s, steps the tier down
 * (at most once every 4 s, never below Low).
 */
export class FrameMonitor {
  private acc = 0;
  private n = 0;
  private cooldown = 3; // ignore the first seconds (shader compiles, uploads)
  constructor(public tier: Tier, private onChange: (t: Tier) => void) {}

  sample(dt: number) {
    if (this.cooldown > 0) { this.cooldown -= dt; return; }
    this.acc += dt; this.n++;
    if (this.acc >= 2) {
      const avgMs = (this.acc / this.n) * 1000;
      this.acc = 0; this.n = 0;
      if (avgMs > 22) {
        const i = ORDER.indexOf(this.tier.name);
        if (i < ORDER.length - 1) {
          this.tier = TIERS[ORDER[i + 1]];
          this.cooldown = 4;
          this.onChange(this.tier);
        }
      }
    }
  }
}
