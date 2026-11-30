import { MathUtils, Vector3 } from "three";
import { Pose, fitFov } from "./pose";

export type V3 = [number, number, number];

export interface ShotDefs {
  S0: { pos: V3; target: V3; vfov: number; bokeh: number; breath: number };
  S1: { duration: number; ease: string; via: V3[]; viaTarget: V3[]; lookLead?: number; focusFrom: string; focusTo: string };
  S2: {
    pos: V3; target: V3; vfov: number; minHalfWidth?: number; lateral: number; height: number; yawDeg: number;
    period: number; focus: string; bokeh: number; focusRange: number;
  };
  S3: {
    duration: number; ease: string; via: V3[]; viaTarget: V3[]; lookLead?: number; pos: V3; target: V3; vfov: number; minHalfWidth?: number;
    drift: number; yawDeg: number; period: number; focus: string; bokeh: number; focusRange: number;
  };
  S4: {
    in: number; out: number; ease: string; fill: number; fillWidth: number; vfov: number; focus: string;
    bokeh: number; focusRange: number; drift: number;
  };
  S5: { duration: number; ease: string; via: V3[]; viaTarget: V3[]; lookLead?: number };
  pointerParallaxDeg: number;
}

export interface SceneData {
  version: number;
  anchors: Record<string, number[]>;
  card: { width: number; height: number; tiltDeg: number };
  couple: { pos: V3 };
  shots: ShotDefs;
  graybox: Record<string, Record<string, unknown>>;
}

/** A shot the camera can rest in. `pose()` is evaluated every frame (live target). */
export interface IdleShot {
  name: string;
  /** 0 disables the drift (reduced motion). */
  pose(time: number, aspect: number, motion: number, out: Pose): Pose;
  /** Whether pointer parallax applies while resting here. */
  parallax: boolean;
}

const v = (a: number[]) => new Vector3(a[0], a[1], a[2]);
const UP = new Vector3(0, 1, 0);
const tmp = new Vector3();

/** Distance from the lens to the doors plane (they hang just in front of the camera). */
export const DOOR_DIST = 0.32;

export function buildShots(data: SceneData) {
  const S = data.shots;
  const A = data.anchors;
  const anchor = (name: string) => v(A[name] ?? A.couple);

  const s0: IdleShot = {
    name: "S0", parallax: false,
    pose(t, _aspect, motion, out) {
      const b = S.S0.breath * motion;
      out.pos.set(S.S0.pos[0] + Math.sin(t * 1.21) * b, S.S0.pos[1] + Math.sin(t * 0.83 + 1) * b, S.S0.pos[2]);
      out.target.set(...S.S0.target);
      out.fov = S.S0.vfov; out.focus = DOOR_DIST; out.bokeh = S.S0.bokeh; out.focusRange = 0.12;
      return out;
    },
  };

  const s2Pos = v(S.S2.pos), s2Tgt = v(S.S2.target), s2Couple = anchor(S.S2.focus);
  const s2Dir = s2Tgt.clone().sub(s2Pos);
  const s2Dist = s2Dir.length();
  s2Dir.normalize();
  const s2Right = new Vector3().crossVectors(s2Dir, UP).normalize();
  const s2: IdleShot = {
    name: "S2", parallax: true,
    pose(t, aspect, motion, out) {
      const ph = (t / S.S2.period) * Math.PI * 2;
      // Closed loop: side-to-side, with a figure-eight lift so it never feels mechanical.
      const lat = Math.sin(ph) * S.S2.lateral * motion;
      const hgt = Math.sin(ph * 2 + 0.6) * S.S2.height * motion;
      const yaw = MathUtils.degToRad(S.S2.yawDeg) * Math.sin(ph) * motion;
      out.pos.copy(s2Pos).addScaledVector(s2Right, lat).addScaledVector(UP, hgt);
      tmp.copy(s2Dir).applyAxisAngle(UP, yaw);
      out.target.copy(out.pos).addScaledVector(tmp, s2Dist);
      const focusDist = out.pos.distanceTo(s2Couple);
      out.fov = fitFov(S.S2.vfov, aspect, S.S2.minHalfWidth, focusDist);
      out.focus = focusDist; out.bokeh = S.S2.bokeh; out.focusRange = S.S2.focusRange;
      return out;
    },
  };

  const s3Pos = v(S.S3.pos), s3Tgt = v(S.S3.target), card = anchor("card");
  const s3Dir = s3Tgt.clone().sub(s3Pos);
  const s3Dist = s3Dir.length();
  s3Dir.normalize();
  const s3Right = new Vector3().crossVectors(s3Dir, UP).normalize();
  const s3: IdleShot = {
    name: "S3", parallax: true,
    pose(t, aspect, motion, out) {
      const ph = (t / S.S3.period) * Math.PI * 2;
      const d = S.S3.drift * motion;
      out.pos.copy(s3Pos)
        .addScaledVector(s3Right, Math.sin(ph) * d)
        .addScaledVector(UP, Math.sin(ph * 2 + 1.3) * d * 0.5)
        .addScaledVector(s3Dir, Math.sin(ph + 2.1) * d * 0.5);
      tmp.copy(s3Dir).applyAxisAngle(UP, MathUtils.degToRad(S.S3.yawDeg) * Math.sin(ph + 0.4) * motion);
      out.target.copy(out.pos).addScaledVector(tmp, s3Dist);
      const fd = out.pos.distanceTo(card);
      out.fov = fitFov(S.S3.vfov, aspect, S.S3.minHalfWidth, fd);
      out.focus = fd; out.bokeh = S.S3.bokeh; out.focusRange = S.S3.focusRange;
      return out;
    },
  };

  const cardN = anchor("cardNormal").normalize();
  const cardRight = new Vector3().crossVectors(UP, cardN).normalize();
  const s4: IdleShot = {
    name: "S4", parallax: true,
    pose(t, aspect, motion, out) {
      const vfov = S.S4.vfov;
      const halfV = MathUtils.degToRad(vfov) / 2;
      const halfH = Math.atan(Math.tan(halfV) * aspect);
      const dH = (data.card.height / 2 / S.S4.fill) / Math.tan(halfV);
      const dW = (data.card.width / 2 / S.S4.fillWidth) / Math.tan(halfH);
      const d = Math.max(dH, dW);
      const drift = S.S4.drift * motion;
      out.pos.copy(card).addScaledVector(cardN, d)
        .addScaledVector(cardRight, Math.sin(t * 0.55) * drift)
        .addScaledVector(UP, Math.sin(t * 0.8 + 1) * drift * 0.6);
      // Keep the card centred: look at the card itself (slightly below for headroom on the hint).
      out.target.copy(card).addScaledVector(UP, -0.004);
      out.fov = vfov; out.focus = d; out.bokeh = S.S4.bokeh; out.focusRange = S.S4.focusRange;
      return out;
    },
  };

  return { s0, s2, s3, s4, anchor, defs: S };
}

export type Shots = ReturnType<typeof buildShots>;

export const toVecs = (pts: number[][] | undefined) => (pts ?? []).map(v);

/** Go-options for a scripted move from paths.json. */
export const moveOpts = (m: { duration: number; ease: string; via?: V3[]; viaTarget?: V3[]; lookLead?: number }) => ({
  duration: m.duration, ease: m.ease, via: toVecs(m.via), viaTarget: toVecs(m.viaTarget), lookLead: m.lookLead ?? 0,
});
