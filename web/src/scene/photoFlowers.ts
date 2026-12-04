import {
  BufferAttribute, BufferGeometry, Group, Mesh, MeshBasicMaterial, SRGBColorSpace, TextureLoader, Vector3,
  type Texture,
} from "three";

/** Same as build_scene.PHOTO_FLOWER_EXPOSURE: the cut-out is emissive at this strength in the stills. */
const EXPOSURE = 0.9;

interface PhotoFlowersDef {
  kind: "photoFlowers";
  pos: [number, number, number];   // the vase mouth
  width: number;                   // metres
  image: string;                   // under /scene/
  mouthV: number;                  // the photo's vase mouth: v from the top …
  centreU: number;                 // … and u from the left
  flip?: boolean;
}

interface Stand {
  group: Group;
  mouth: Vector3;
  forward: number;                 // how far in front of the vase axis the card stands
}

/**
 * The flower stands: real arrangements (cut-out photos, tools/flower_cutout.py)
 * on cards standing in the baked vases, each turned about the vertical toward
 * the camera so it always reads front-on — the same card build_scene.py puts
 * in the Blender stills, there turned toward the stage camera.
 */
export class PhotoFlowers {
  readonly group = new Group();
  private stands: Stand[] = [];
  private tmp = new Vector3();

  static async load(defs: Record<string, Record<string, unknown>>): Promise<PhotoFlowers> {
    const pf = new PhotoFlowers();
    pf.group.name = "photoFlowers";
    const tex = new Map<string, Promise<Texture>>();
    for (const [name, raw] of Object.entries(defs)) {
      if (raw.kind !== "photoFlowers") continue;
      const d = raw as unknown as PhotoFlowersDef;
      if (!tex.has(d.image)) {
        tex.set(d.image, new TextureLoader().loadAsync(`/scene/${d.image}`).then((t) => {
          t.colorSpace = SRGBColorSpace;
          t.anisotropy = 4;
          return t;
        }));
      }
      const t = await tex.get(d.image)!;
      const vase = defs[name.replace(/_flw$/, "_vase")] as { radius?: number } | undefined;
      pf.add(name, d, t, (vase?.radius ?? 0.15) * 0.6);
    }
    return pf;
  }

  private add(name: string, d: PhotoFlowersDef, tex: Texture, forward: number) {
    const img = tex.image as { width: number; height: number };
    const W = d.width, H = (W * img.height) / img.width;
    const u0 = d.flip ? 1 - d.centreU : d.centreU, v0 = d.mouthV;
    // Card in its own frame (x right, y up, facing +z), the photo's vase mouth at the origin.
    const x0 = -u0 * W, x1 = (1 - u0) * W, y0 = -(1 - v0) * H, y1 = v0 * H;
    const g = new BufferGeometry();
    g.setAttribute("position", new BufferAttribute(new Float32Array([x0, y0, 0, x1, y0, 0, x1, y1, 0, x0, y1, 0]), 3));
    const uv = d.flip ? [1, 0, 0, 0, 0, 1, 1, 1] : [0, 0, 1, 0, 1, 1, 0, 1];
    g.setAttribute("uv", new BufferAttribute(new Float32Array(uv), 2));
    g.setIndex([0, 1, 2, 0, 2, 3]);
    const m = new MeshBasicMaterial({ map: tex, alphaTest: 0.4, transparent: false });
    m.color.setScalar(EXPOSURE);
    const mesh = new Mesh(g, m);
    mesh.name = name;
    const group = new Group();
    group.add(mesh);
    const mouth = new Vector3(...d.pos);
    group.position.copy(mouth);
    this.group.add(group);
    this.stands.push({ group, mouth, forward });
  }

  /** Turn every card toward the camera about the vertical (cylindrical billboard). */
  update(camPos: Vector3) {
    for (const s of this.stands) {
      const dx = camPos.x - s.mouth.x, dz = camPos.z - s.mouth.z;
      const len = Math.hypot(dx, dz) || 1;
      s.group.rotation.y = Math.atan2(dx, dz);
      s.group.position.copy(this.tmp.set(s.mouth.x + (dx / len) * s.forward, s.mouth.y, s.mouth.z + (dz / len) * s.forward));
    }
  }
}
