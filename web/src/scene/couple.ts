import {
  BufferAttribute, BufferGeometry, Color, DoubleSide, Group, Mesh, MeshBasicMaterial, PlaneGeometry,
  ShaderMaterial, Vector2, Vector3, type Texture,
} from "three";
import type { CoupleConfig } from "../config/schema";
import { makeBlobTexture } from "./textures";

/**
 * The couple: a flat cut-out photo at real-world height, feet at y=0. It sits
 * in the room through (1) a soft blob contact shadow, (2) a silhouette shadow
 * squashed onto the floor away from the key light, (3) colour-matching
 * uniforms and a warm light wrap on the edges facing the key.
 */
export class CoupleBillboard {
  readonly group = new Group();
  readonly plane: Mesh<PlaneGeometry, ShaderMaterial>;
  private shadow: Mesh<BufferGeometry, ShaderMaterial>;
  private blob: Mesh<PlaneGeometry, MeshBasicMaterial>;
  width = 1;
  height: number;

  constructor(tex: Texture, cfg: CoupleConfig, pos: Vector3, keyLightDir: Vector3) {
    this.height = cfg.couple.heightM;
    const img = tex.image as { width: number; height: number };
    const aspect = img.width / img.height;
    this.width = this.height * aspect;
    this.group.position.copy(pos);

    const geo = new PlaneGeometry(this.width, this.height);
    geo.translate(0, this.height / 2, 0);
    this.plane = new Mesh(geo, new ShaderMaterial({
      uniforms: {
        map: { value: tex },
        exposure: { value: cfg.couple.exposure },
        temperature: { value: cfg.couple.temperature },
        saturation: { value: cfg.couple.saturation },
        texel: { value: new Vector2(1 / img.width, 1 / img.height) },
        wrapColor: { value: new Color("#ffd9a8") },
        wrapStrength: { value: 0.55 },
        // Key light direction projected into the photo plane (x right, y up).
        lightUv: { value: new Vector2(-keyLightDir.x, -keyLightDir.y).normalize() },
      },
      vertexShader: /* glsl */ `
        varying vec2 vUv;
        void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
      fragmentShader: /* glsl */ `
        uniform sampler2D map; uniform float exposure, temperature, saturation, wrapStrength;
        uniform vec2 texel, lightUv; uniform vec3 wrapColor;
        varying vec2 vUv;
        void main() {
          vec4 c = texture2D(map, vUv);
          if (c.a < 0.04) discard;
          vec3 col = c.rgb * exp2(exposure);
          col *= vec3(1.0 + 0.12 * temperature, 1.0, 1.0 - 0.12 * temperature);
          float l = dot(col, vec3(0.2126, 0.7152, 0.0722));
          col = mix(vec3(l), col, saturation);
          // Light wrap: alpha falls off toward the key light → this pixel is an edge facing it.
          vec2 o = lightUv * texel * 14.0;
          float edge = clamp(c.a - texture2D(map, vUv + o).a, 0.0, 1.0);
          edge += 0.5 * clamp(c.a - texture2D(map, vUv + o * 2.2).a, 0.0, 1.0);
          col += wrapColor * edge * wrapStrength * (0.35 + l);
          gl_FragColor = vec4(col, c.a);
          #include <colorspace_fragment>
        }`,
      transparent: true,
      depthWrite: true,
    }));
    this.plane.renderOrder = 2;
    this.group.add(this.plane);

    // (1) Contact blob under the feet.
    const blobTex = makeBlobTexture();
    this.blob = new Mesh(
      new PlaneGeometry(this.width * 0.9, 0.42),
      new MeshBasicMaterial({ map: blobTex, color: 0x000000, transparent: true, opacity: 0.55, depthWrite: false, alphaMap: blobTex }),
    );
    this.blob.material.map = null;
    this.blob.rotation.x = -Math.PI / 2;
    this.blob.position.set(0, 0.004, 0.02);
    this.blob.renderOrder = 1;
    this.group.add(this.blob);

    // (2) Silhouette shadow: the alpha squashed onto the floor away from the key light.
    const dir = new Vector2(keyLightDir.x, keyLightDir.z).normalize();
    const len = this.height * 0.62;
    const hw = this.width / 2;
    const far = new Vector2(dir.x * len, dir.y * len);
    const sg = new BufferGeometry();
    sg.setAttribute("position", new BufferAttribute(new Float32Array([
      -hw, 0.003, 0, hw, 0.003, 0, hw + far.x, 0.003, far.y, -hw + far.x, 0.003, far.y,
    ]), 3));
    sg.setAttribute("uv", new BufferAttribute(new Float32Array([0, 0, 1, 0, 1, 1, 0, 1]), 2));
    sg.setIndex([0, 1, 2, 0, 2, 3]);
    this.shadow = new Mesh(sg, new ShaderMaterial({
      uniforms: { map: { value: tex }, opacity: { value: 0.38 }, texel: { value: new Vector2(1 / img.width, 1 / img.height) } },
      vertexShader: /* glsl */ `varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }`,
      fragmentShader: /* glsl */ `
        uniform sampler2D map; uniform float opacity; uniform vec2 texel; varying vec2 vUv;
        void main(){
          // Blur grows with distance from the feet (penumbra).
          float r = mix(4.0, 70.0, vUv.y);
          float a = 0.0; float wsum = 0.0;
          for (int i = -3; i <= 3; i++) for (int j = -3; j <= 3; j++) {
            vec2 o = vec2(float(i), float(j)) * texel * r / 3.0;
            float w = 1.0 - length(vec2(i, j)) / 5.0;
            a += texture2D(map, vUv + o).a * w; wsum += w;
          }
          a /= wsum;
          float fade = (1.0 - smoothstep(0.0, 1.0, vUv.y)) * smoothstep(0.0, 0.03, vUv.y + 0.02);
          gl_FragColor = vec4(0.0, 0.0, 0.0, a * opacity * fade);
        }`,
      transparent: true, depthWrite: false, side: DoubleSide,
    }));
    this.shadow.renderOrder = 1;
    this.group.add(this.shadow);
  }

  setTexture(tex: Texture) {
    this.plane.material.uniforms.map.value = tex;
    this.shadow.material.uniforms.map.value = tex;
  }

  /** Angle (deg) between the view direction and the plane normal — QA keeps this ≤ 15°. */
  viewAngle(camPos: Vector3): number {
    const c = this.group.position.clone().setY(this.height * 0.5);
    const d = camPos.clone().sub(c).setY(0).normalize();
    return (Math.acos(Math.min(1, Math.abs(d.z))) * 180) / Math.PI;
  }
}
