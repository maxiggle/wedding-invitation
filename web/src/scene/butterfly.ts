import { CanvasTexture, DoubleSide, Group, Mesh, MeshBasicMaterial, PlaneGeometry, SRGBColorSpace, Vector3 } from "three";

function wingTexture(): CanvasTexture {
  const W = 128, H = 128;
  const c = document.createElement("canvas");
  c.width = W; c.height = H;
  const x = c.getContext("2d")!;
  // Forewing + hindwing silhouette, warm amber with dark margin and pale spots.
  const shape = () => {
    x.beginPath();
    x.moveTo(4, 64);
    x.bezierCurveTo(30, 0, 110, 2, 124, 30);
    x.bezierCurveTo(118, 56, 80, 62, 70, 64);
    x.bezierCurveTo(100, 76, 104, 112, 78, 124);
    x.bezierCurveTo(50, 126, 18, 96, 4, 64);
    x.closePath();
  };
  shape();
  const g = x.createLinearGradient(0, 64, 128, 64);
  g.addColorStop(0, "#7a3a12"); g.addColorStop(0.35, "#e08a2c"); g.addColorStop(1, "#f2b35a");
  x.fillStyle = g; x.fill();
  x.lineWidth = 7; x.strokeStyle = "#3a1d0e"; x.stroke();
  x.fillStyle = "#fff1d6";
  for (const [px, py, r] of [[112, 28, 4], [102, 20, 3], [96, 34, 2.5], [84, 108, 3]]) { x.beginPath(); x.arc(px, py, r, 0, 7); x.fill(); }
  x.strokeStyle = "rgba(58,29,14,0.55)"; x.lineWidth = 1.5;
  for (const [ex, ey] of [[120, 30], [100, 50], [90, 110], [60, 118]]) { x.beginPath(); x.moveTo(6, 64); x.quadraticCurveTo(50, 60, ex, ey); x.stroke(); }
  const t = new CanvasTexture(c);
  t.colorSpace = SRGBColorSpace;
  return t;
}

/** A small warm-toned butterfly wandering in a box above the couple. */
export class Butterfly {
  readonly group = new Group();
  private wingL: Group;
  private wingR: Group;
  private center: Vector3;
  private ext: Vector3;
  private prev = new Vector3();

  constructor(box: number[], span = 0.085) {
    this.center = new Vector3(box[0], box[1], box[2]);
    this.ext = new Vector3(box[3], box[4], box[5]);
    const mat = new MeshBasicMaterial({ map: wingTexture(), transparent: true, side: DoubleSide, alphaTest: 0.3, depthWrite: true });
    const half = span / 2;
    const make = (side: -1 | 1) => {
      const pivot = new Group();
      const m = new Mesh(new PlaneGeometry(half, half), mat);
      m.position.x = (side * half) / 2;
      if (side < 0) m.scale.x = -1;
      m.rotation.x = -Math.PI / 2;
      pivot.add(m);
      this.group.add(pivot);
      return pivot;
    };
    this.wingL = make(-1);
    this.wingR = make(1);
    const body = new Mesh(new PlaneGeometry(0.006, half * 0.9), new MeshBasicMaterial({ color: 0x2a160b, side: DoubleSide }));
    body.rotation.x = -Math.PI / 2;
    this.group.add(body);
    this.update(0);
  }

  private at(t: number, out: Vector3) {
    const c = this.center, e = this.ext;
    return out.set(
      c.x + e.x * (0.6 * Math.sin(t * 0.21) + 0.4 * Math.sin(t * 0.53 + 1.3)),
      c.y + e.y * (0.6 * Math.sin(t * 0.37 + 0.5) + 0.4 * Math.sin(t * 1.1)),
      c.z + e.z * (0.7 * Math.sin(t * 0.17 + 2.0) + 0.3 * Math.sin(t * 0.61)),
    );
  }

  update(t: number) {
    const p = this.at(t, this.group.position);
    const ahead = this.at(t + 0.05, this.prev);
    this.group.lookAt(ahead);
    this.group.position.copy(p);
    // Flap bursts with short glides.
    const glide = 0.5 + 0.5 * Math.sin(t * 0.9);
    const flapAmp = glide > 0.85 ? 0.25 : 1.0;
    const a = 0.15 + flapAmp * 1.05 * Math.abs(Math.sin(t * 9.5));
    this.wingL.rotation.z = a;
    this.wingR.rotation.z = -a;
  }
}
