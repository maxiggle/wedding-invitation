import {
  BlendFunction, BloomEffect, type Effect, ChromaticAberrationEffect, DepthOfFieldEffect, EffectComposer, EffectPass,
  LUT3DEffect, NoiseEffect, RenderPass, SMAAEffect, ToneMappingEffect, ToneMappingMode, VignetteEffect,
} from "postprocessing";
import { HalfFloatType, Vector2, type PerspectiveCamera, type Scene, type Texture, type WebGLRenderer } from "three";
import type { Pose } from "../camera/pose";
import type { Tier } from "./tiers";

/**
 * Final image treatment, in spec order:
 * DOF → bloom (whites only) → tone map (AgX) → LUT → colour fringe → vignette → grain → SMAA.
 */
export class Post {
  readonly composer: EffectComposer;
  readonly dof: DepthOfFieldEffect;
  private bloom: BloomEffect;
  private lut: LUT3DEffect | null = null;
  private gradePass: EffectPass;
  private noise: NoiseEffect;

  constructor(private renderer: WebGLRenderer, private scene: Scene, private camera: PerspectiveCamera, tier: Tier) {
    this.composer = new EffectComposer(renderer, { frameBufferType: HalfFloatType });
    this.composer.addPass(new RenderPass(scene, camera));

    this.dof = new DepthOfFieldEffect(camera, { focusDistance: 5, focusRange: 2, bokehScale: 2, resolutionScale: tier.dofResolution });
    this.composer.addPass(new EffectPass(camera, this.dof));

    this.bloom = new BloomEffect({ luminanceThreshold: 0.82, luminanceSmoothing: 0.12, intensity: 0.28, mipmapBlur: true, radius: 0.62 });
    this.bloom.blendMode.opacity.value = tier.bloom ? 1 : 0;
    const tone = new ToneMappingEffect({ mode: ToneMappingMode.AGX });
    this.gradePass = new EffectPass(camera, this.bloom, tone);
    this.composer.addPass(this.gradePass);

    const fringe = new ChromaticAberrationEffect({
      offset: new Vector2(0.0011, 0.0007), radialModulation: true, modulationOffset: 0.42,
    });
    const vignette = new VignetteEffect({ offset: 0.32, darkness: 0.42 });
    this.noise = new NoiseEffect({ premultiply: true, blendFunction: BlendFunction.SCREEN });
    this.noise.blendMode.opacity.value = 0.05;
    this.composer.addPass(new EffectPass(camera, fringe, vignette, this.noise));
    this.composer.addPass(new EffectPass(camera, new SMAAEffect()));
  }

  /**
   * Install Blender's exact view transform (exported 3D LUT on a log shaper) in
   * place of the generic AgX tone mapper, so the web matches the approved stills.
   */
  setGrade(grade: Effect) {
    this.gradePass.dispose();
    this.composer.removePass(this.gradePass);
    this.gradePass = new EffectPass(this.camera, this.bloom, grade);
    this.composer.addPass(this.gradePass, 2);
  }

  /** Install an extra creative grade (.cube → 3D texture) after tone mapping. */
  setLUT(tex: Texture) {
    this.lut = new LUT3DEffect(tex as never);
    this.gradePass.dispose();
    this.composer.removePass(this.gradePass);
    const tone = new ToneMappingEffect({ mode: ToneMappingMode.AGX });
    this.gradePass = new EffectPass(this.camera, this.bloom, tone, this.lut);
    this.composer.addPass(this.gradePass, 2);
  }

  setTier(t: Tier) {
    this.dof.resolution.scale = t.dofResolution;
    this.bloom.blendMode.opacity.value = t.bloom ? 1 : 0;
  }

  applyLens(p: Pose) {
    const coc = this.dof.cocMaterial;
    coc.focusDistance = p.focus;
    coc.focusRange = p.focusRange;
    this.dof.bokehScale = p.bokeh;
  }

  setSize(w: number, h: number) { this.composer.setSize(w, h, false); }
  render(dt: number) { this.composer.render(dt); }
  get scene_() { return this.scene; }
  get renderer_() { return this.renderer; }
}
