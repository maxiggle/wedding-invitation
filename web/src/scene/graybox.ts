import {
  BoxGeometry, CatmullRomCurve3, Color, CylinderGeometry, DirectionalLight, Group, HemisphereLight, IcosahedronGeometry,
  InstancedMesh, LatheGeometry, Mesh, MeshStandardMaterial, Object3D, PlaneGeometry, TubeGeometry, Vector2, Vector3,
  type Material,
} from "three";

type Obj = Record<string, any>;

/** Deterministic PRNG so the graybox looks the same on every load. */
function rng(seed: number) {
  return () => ((seed = (seed * 1664525 + 1013904223) >>> 0) / 4294967296);
}

const mats = new Map<string, MeshStandardMaterial>();
function mat(color: string, rough = 0.92): Material {
  const k = color + rough;
  if (!mats.has(k)) mats.set(k, new MeshStandardMaterial({ color: new Color(color), roughness: rough, metalness: 0 }));
  return mats.get(k)!;
}

function curtain(o: Obj): Mesh {
  const [w, h] = o.size as number[];
  const pleats = o.pleats ?? 40;
  const g = new PlaneGeometry(w, h, pleats * 10, 12);
  const p = g.attributes.position;
  for (let i = 0; i < p.count; i++) {
    const x = p.getX(i), y = p.getY(i);
    const k = (x / w + 0.5) * pleats * Math.PI * 2;
    // Pleats deepen toward the floor where the fabric pools a little.
    const depth = 0.045 * (1 + 0.25 * (0.5 - y / h)) * (1 + 0.15 * Math.sin(x * 1.7));
    p.setZ(i, Math.sin(k) * depth + Math.sin(k * 0.5 + 1) * depth * 0.3);
  }
  g.computeVertexNormals();
  return new Mesh(g, mat(o.color, 0.7));
}

function swag(o: Obj): Mesh {
  const [x, y, z] = o.pos as number[];
  const span = o.span as number, sag = o.sag as number;
  const pts: Vector3[] = [];
  for (let i = 0; i <= 24; i++) {
    const u = i / 24;
    const px = x - span / 2 + span * u;
    const dip = sag * (1 - Math.pow(2 * u - 1, 2));
    pts.push(new Vector3(px, y - dip, z + 0.18 * Math.sin(u * Math.PI)));
  }
  const g = new TubeGeometry(new CatmullRomCurve3(pts), 96, (o.thickness as number) / 2, 14, false);
  const m = new Mesh(g, mat(o.color, 0.65));
  m.scale.set(1, 1, 0.55); // flatten the tube into a draped band
  m.position.z = z * (1 - 0.55);
  return m;
}

function urn(o: Obj): Mesh {
  const H = o.height as number, R = o.radius as number;
  const prof = [
    [0, 0], [R * 0.75, 0], [R * 0.75, H * 0.04], [R * 0.4, H * 0.08], [R * 0.32, H * 0.35],
    [R * 0.55, H * 0.55], [R * 0.95, H * 0.78], [R, H * 0.92], [R * 1.12, H], [R * 0.9, H],
  ].map(([a, b]) => new Vector2(a, b));
  return new Mesh(new LatheGeometry(prof, 40), mat(o.color, 0.55));
}

function flowers(o: Obj, seed: number): InstancedMesh {
  const R = o.radius as number;
  const count = Math.round(140 * R * 2);
  const g = new IcosahedronGeometry(1, 1);
  const im = new InstancedMesh(g, mat(o.color, 0.8), count);
  const r = rng(seed);
  const d = new Object3D();
  for (let i = 0; i < count; i++) {
    // Dome of blooms, denser near the top/front.
    const th = r() * Math.PI * 2, ph = Math.acos(1 - r() * 1.4);
    const rad = R * (0.55 + 0.45 * Math.cbrt(r()));
    d.position.set(Math.sin(ph) * Math.cos(th) * rad, Math.cos(ph) * rad * 0.9 - R * 0.15, Math.sin(ph) * Math.sin(th) * rad);
    d.scale.setScalar(R * (0.08 + r() * 0.1));
    d.rotation.set(r() * 6, r() * 6, 0);
    d.updateMatrix();
    im.setMatrixAt(i, d.matrix);
  }
  return im;
}

/** Grey-box stand-ins for every element (M1); replaced by the baked glTF in M3. */
export function buildGraybox(defs: Record<string, Obj>): Group {
  const root = new Group();
  root.name = "graybox";
  let seed = 7;
  for (const [name, o] of Object.entries(defs)) {
    let m: Mesh | InstancedMesh;
    switch (o.kind) {
      case "box":
      case "valance": m = new Mesh(new BoxGeometry(...(o.size as [number, number, number])), mat(o.color)); break;
      case "cyl": m = new Mesh(new CylinderGeometry(o.size[0], o.size[0] * 0.8, o.size[1], 32), mat(o.color, 0.6)); break;
      case "curtain": m = curtain(o); break;
      case "swag": m = swag(o); m.name = name; root.add(m); m.castShadow = true; continue;
      case "urn": m = urn(o); break;
      case "flowers": m = flowers(o, seed++); break;
      default: continue;
    }
    m.name = name;
    m.position.set(...(o.pos as [number, number, number]));
    m.castShadow = !["floor", "ceiling", "wallL", "wallR"].includes(name);
    m.receiveShadow = true;
    root.add(m);
  }
  return root;
}

/**
 * Graybox stand-in for the baked lighting: warm key from upper right with
 * soft shadows, cool fill from front left, low ambient.
 */
export function buildGrayboxLights(keyDir: Vector3): Group {
  const g = new Group();
  g.add(new HemisphereLight(0xf2ece4, 0x9a8f84, 0.9));
  const key = new DirectionalLight(0xffe0b8, 2.6);
  key.position.copy(keyDir).multiplyScalar(-9);
  key.target.position.set(0, 0, -1);
  key.castShadow = true;
  key.shadow.mapSize.set(2048, 2048);
  const sc = key.shadow.camera;
  sc.left = -6; sc.right = 6; sc.top = 6; sc.bottom = -6; sc.near = 1; sc.far = 25;
  key.shadow.bias = -0.0004;
  key.shadow.normalBias = 0.02;
  key.shadow.radius = 6;
  g.add(key, key.target);
  const fill = new DirectionalLight(0xcfdcff, 0.45);
  fill.position.set(-4, 3, 6);
  g.add(fill);
  return g;
}
