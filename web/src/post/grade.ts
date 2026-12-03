import { Effect } from "postprocessing";
import { Data3DTexture, LinearFilter, RGBAFormat, UnsignedByteType, Uniform, ClampToEdgeWrapping } from "three";

/**
 * Blender's view transform (AgX + the look used for the approved stills),
 * exported by blender/export_glb.py as a 3D LUT on a log2 shaper. This replaces
 * the generic tone mapper, so the web image is graded exactly like the stills.
 * Input: linear scene-referred HDR (after bloom). Output: linear, display-ready.
 */
export interface GradeMeta { size: number; shaperMin: number; shaperMax: number }

export async function loadGradeLUT(url: string, meta: GradeMeta): Promise<Data3DTexture> {
  const img = new Image();
  img.src = url;
  await img.decode();
  const n = meta.size;
  const c = document.createElement("canvas");
  c.width = img.width;
  c.height = img.height;
  const ctx = c.getContext("2d", { willReadFrequently: true })!;
  ctx.drawImage(img, 0, 0);
  const px = ctx.getImageData(0, 0, c.width, c.height).data;
  // PNG pixel (x = b·n + r, y = g) → 3D texel [b][g][r] (r fastest).
  const data = new Uint8Array(n * n * n * 4);
  for (let b = 0; b < n; b++) for (let g = 0; g < n; g++) for (let r = 0; r < n; r++) {
    const s = (g * c.width + b * n + r) * 4;
    const d = ((b * n + g) * n + r) * 4;
    data[d] = px[s]; data[d + 1] = px[s + 1]; data[d + 2] = px[s + 2]; data[d + 3] = 255;
  }
  const tex = new Data3DTexture(data, n, n, n);
  tex.format = RGBAFormat;
  tex.type = UnsignedByteType;
  tex.minFilter = tex.magFilter = LinearFilter;
  tex.wrapS = tex.wrapT = tex.wrapR = ClampToEdgeWrapping;
  tex.unpackAlignment = 1;
  tex.needsUpdate = true;
  return tex;
}

export class GradeEffect extends Effect {
  constructor(lut: Data3DTexture, meta: GradeMeta) {
    super("GradeEffect", /* glsl */ `
      uniform highp sampler3D lut;
      uniform float shaperMin, shaperRange, lutSize;
      vec3 srgbToLinear3(vec3 c) {
        return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c));
      }
      void mainImage(const in vec4 inputColor, const in vec2 uv, out vec4 outputColor) {
        vec3 x = max(inputColor.rgb, vec3(0.0));
        vec3 t = clamp((log2(max(x, vec3(1e-10)) / 0.18) - shaperMin) / shaperRange, 0.0, 1.0);
        // Sample texel centres so 0 and 1 hit the first and last LUT entries.
        vec3 coord = t * ((lutSize - 1.0) / lutSize) + 0.5 / lutSize;
        vec3 display = texture(lut, coord).rgb;
        outputColor = vec4(srgbToLinear3(display), inputColor.a);
      }`, {
      uniforms: new Map<string, Uniform>([
        ["lut", new Uniform(lut)],
        ["shaperMin", new Uniform(meta.shaperMin)],
        ["shaperRange", new Uniform(meta.shaperMax - meta.shaperMin)],
        ["lutSize", new Uniform(meta.size)],
      ]),
    });
  }
}
