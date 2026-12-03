import { Group, Mesh, PlaneGeometry, ShaderMaterial, Vector2, type Texture } from "three";

/**
 * Shag rug depth (SPEC 3.3): N stacked shells above the baked rug, each keeping
 * only the fibres that reach its height (cell noise), leaning the way the baked
 * fibres lean (object-space normal map), darker toward the base. Limited to the
 * area around the couple, where the camera is close enough to see depth.
 */
export class RugShells {
  readonly group = new Group();
  private mats: ShaderMaterial[] = [];

  constructor(
    map: Texture, normal: Texture | null, scale: number,
    size: [number, number], centre: [number, number], count: number,
    region = { x: [-1.7, 1.7], z: [-2.5, 0.6] },
  ) {
    this.group.name = "rug_shells";
    const [sx, sz] = size;
    const [cx, cz] = centre;
    const w = region.x[1] - region.x[0];
    const d = region.z[1] - region.z[0];
    const geo = new PlaneGeometry(w, d, 1, 1);
    geo.rotateX(-Math.PI / 2);
    geo.translate((region.x[0] + region.x[1]) / 2, 0, (region.z[0] + region.z[1]) / 2);
    for (let i = 0; i < count; i++) {
      const h = (i + 1) / count;
      const m = new ShaderMaterial({
        uniforms: {
          map: { value: map },
          nmap: { value: normal },
          useN: { value: normal ? 1 : 0 },
          scale: { value: scale },
          h: { value: h },
          height: { value: 0.042 },
          rugMin: { value: new Vector2(cx - sx / 2, cz - sz / 2) },
          rugSize: { value: new Vector2(sx, sz) },
          regMin: { value: new Vector2(region.x[0], region.z[0]) },
          regSize: { value: new Vector2(w, d) },
        },
        vertexShader: /* glsl */ `
          uniform sampler2D nmap; uniform float useN, h, height; uniform vec2 rugMin, rugSize;
          varying vec2 vRugUv; varying vec2 vWorld;
          void main() {
            vec4 wp = modelMatrix * vec4(position, 1.0);
            vRugUv = (wp.xz - rugMin) / rugSize;
            vWorld = wp.xz;
            gl_Position = projectionMatrix * viewMatrix * wp;
          }`,
        fragmentShader: /* glsl */ `
          uniform sampler2D map, nmap; uniform float useN, scale, h, height;
          uniform vec2 rugSize, regMin, regSize;
          varying vec2 vRugUv; varying vec2 vWorld;
          float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
          void main() {
            // Fibres lean the way the baked fibres do: shift the lookup by the lean × height².
            vec3 n = useN > 0.5 ? texture2D(nmap, vRugUv).xyz * 2.0 - 1.0 : vec3(0.0, 1.0, 0.0);
            vec2 lean = n.xz * h * h * 0.012;
            vec2 p = (vWorld - lean) * 260.0;               // ~3.8 mm yarn clumps
            vec2 cell = floor(p);
            vec2 f = fract(p) - 0.5;
            float r = hash(cell);
            // Each clump has its own length; it thins toward the tip.
            float len = 0.45 + 0.55 * r;
            if (h > len) discard;
            vec2 jitter = vec2(hash(cell + 7.1), hash(cell + 3.7)) - 0.5;
            float rad = mix(0.42, 0.12, h / len);
            if (length(f - jitter * 0.3) > rad) discard;
            // Fade the shells out toward the edge of the region.
            vec2 q = (vWorld - regMin) / regSize;
            float edge = min(min(q.x, 1.0 - q.x), min(q.y, 1.0 - q.y));
            if (hash(cell + 1.3) > smoothstep(0.0, 0.12, edge)) discard;
            vec3 c = texture2D(map, vRugUv - lean / rugSize).rgb * scale;
            c *= mix(0.5, 1.08, h / len);                   // base in the fibres' shade, tips catch light
            gl_FragColor = vec4(c, 1.0);
          }`,
      });
      const mesh = new Mesh(geo, m);
      mesh.position.y = 0.013 + h * 0.042;
      mesh.renderOrder = 0;
      mesh.frustumCulled = false;
      this.mats.push(m);
      this.group.add(mesh);
    }
  }

  /** Quality tiers: keep every k-th layer so about `n` shells draw (heights stay spread over the pile). */
  setCount(n: number) {
    const total = this.group.children.length;
    const stride = Math.max(1, Math.round(total / Math.max(1, n)));
    this.group.children.forEach((c, i) => { c.visible = i % stride === stride - 1; });
  }
}
