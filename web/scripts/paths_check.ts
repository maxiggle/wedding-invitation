// Offline check of every camera move (no browser): runs the real Director over
// each transition at desktop + phone aspect and reports, per move, the worst
// couple-plane viewing angle while any part of the couple is in frame, plus
// peak speed. Run: npm run paths (from web/)
import { readFileSync } from "node:fs";
import { Box3, Frustum, Matrix4, PerspectiveCamera, Vector3 } from "three";
import { Director } from "../src/camera/director";
import { buildShots, moveOpts, type IdleShot, type SceneData } from "../src/camera/shots";

const data: SceneData = JSON.parse(readFileSync(new URL("../public/scene/paths.json", import.meta.url), "utf8"));
const S = data.shots;
const shots = buildShots(data);
const coupleBox = new Box3(new Vector3(-0.48, 0, -1.21), new Vector3(0.48, 1.75, -1.19));
const dt = 1 / 60;

function angle(cam: Vector3) {
  const d = cam.clone().sub(new Vector3(0, 0.9, -1.2)).setY(0).normalize();
  return (Math.acos(Math.min(1, Math.abs(d.z))) * 180) / Math.PI;
}

function measure(aspect: number, from: IdleShot, fromT: number, run: (d: Director) => Promise<void>, dur: number) {
  const d = new Director(from);
  d.aspect = aspect;
  d.time = fromT;
  const cam = new PerspectiveCamera(40, aspect, 0.03, 60);
  d.update(dt); d.apply(cam);
  void run(d);
  let worst = 0, peak = 0, prev = cam.position.clone(), worstAt = 0;
  const fr = new Frustum();
  for (let t = 0; t < dur + 0.6; t += dt) {
    d.update(dt); d.apply(cam);
    cam.updateMatrixWorld(); cam.updateProjectionMatrix();
    fr.setFromProjectionMatrix(new Matrix4().multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse));
    if (fr.intersectsBox(coupleBox)) { const a = angle(cam.position); if (a > worst) { worst = a; worstAt = t; } }
    peak = Math.max(peak, cam.position.distanceTo(prev) / dt);
    prev.copy(cam.position);
  }
  return { worstAngle: +worst.toFixed(1), at: +worstAt.toFixed(2), peakSpeed: +peak.toFixed(2) };
}

const rows: Record<string, unknown>[] = [];
for (const [vp, aspect] of [["desktop", 1.6], ["phone", 390 / 844]] as const) {
  rows.push({ vp, move: "S1 fly-back", ...measure(aspect, shots.s0, 0, (d) => d.go(shots.s2, moveOpts(S.S1)), S.S1.duration) });
  for (const ph of [0, 6, 12, 18]) {
    rows.push({ vp, move: `S3 to invite (S2 t=${ph})`, ...measure(aspect, shots.s2, ph, (d) => d.go(shots.s3, moveOpts(S.S3)), S.S3.duration) });
  }
  rows.push({ vp, move: "S5 close", ...measure(aspect, shots.s3, 0, (d) => d.go(shots.s2, moveOpts(S.S5)), S.S5.duration) });
  rows.push({ vp, move: "S2 idle loop", ...measure(aspect, shots.s2, 0, async () => {}, S.S2.period) });
  rows.push({ vp, move: "S4 hold in", ...measure(aspect, shots.s3, 0, (d) => d.go(shots.s4, { duration: S.S4.in, ease: S.S4.ease }), S.S4.in) });
}
console.table(rows);
