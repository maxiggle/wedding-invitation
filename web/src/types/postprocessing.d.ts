// postprocessing@6.39.6 is published without its type declarations; this
// covers the subset we use.
declare module "postprocessing" {
  import type { Camera, PerspectiveCamera, Scene, Texture, Vector2, WebGLRenderer, TextureDataType, Uniform } from "three";

  export const BlendFunction: { SCREEN: number; NORMAL: number; ADD: number; MULTIPLY: number; OVERLAY: number; SOFT_LIGHT: number };
  export const ToneMappingMode: { AGX: number; ACES_FILMIC: number; NEUTRAL: number };

  export class BlendMode { opacity: Uniform<number>; blendFunction: number }
  export class Effect {
    constructor(name: string, fragmentShader: string, options?: {
      uniforms?: Map<string, import("three").Uniform>; defines?: Map<string, string>; blendFunction?: number;
    });
    blendMode: BlendMode;
    uniforms: Map<string, import("three").Uniform>;
    dispose(): void;
  }
  export class Pass { enabled: boolean; dispose(): void }

  export class EffectComposer {
    constructor(renderer: WebGLRenderer, options?: { frameBufferType?: TextureDataType; multisampling?: number; depthBuffer?: boolean; stencilBuffer?: boolean });
    addPass(pass: Pass, index?: number): void;
    removePass(pass: Pass): void;
    setSize(w: number, h: number, updateStyle?: boolean): void;
    render(dt?: number): void;
    dispose(): void;
  }
  export class RenderPass extends Pass { constructor(scene: Scene, camera: Camera) }
  export class EffectPass extends Pass { constructor(camera: Camera, ...effects: Effect[]) }

  export class DepthOfFieldEffect extends Effect {
    constructor(camera: PerspectiveCamera, options?: { focusDistance?: number; focusRange?: number; bokehScale?: number; resolutionScale?: number });
    cocMaterial: { focusDistance: number; focusRange: number };
    bokehScale: number;
    resolution: { scale: number };
  }
  export class BloomEffect extends Effect {
    constructor(options?: { luminanceThreshold?: number; luminanceSmoothing?: number; intensity?: number; mipmapBlur?: boolean; radius?: number });
    intensity: number;
  }
  export class ToneMappingEffect extends Effect { constructor(options?: { mode?: number }) }
  export class LUT3DEffect extends Effect { constructor(lut: Texture, options?: { blendFunction?: number }) }
  export class LUTCubeLoader { loadAsync(url: string): Promise<Texture> }
  export class ChromaticAberrationEffect extends Effect {
    constructor(options?: { offset?: Vector2; radialModulation?: boolean; modulationOffset?: number });
  }
  export class VignetteEffect extends Effect { constructor(options?: { offset?: number; darkness?: number }) }
  export class NoiseEffect extends Effect { constructor(options?: { premultiply?: boolean; blendFunction?: number }) }
  export class SMAAEffect extends Effect { constructor(options?: object) }
}
