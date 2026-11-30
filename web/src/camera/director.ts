import { CatmullRomCurve3, MathUtils, PerspectiveCamera, Vector3 } from "three";
import { ease, smoothDamp } from "./easing";
import { Pose } from "./pose";
import type { IdleShot } from "./shots";

interface Transition {
  from: Pose;
  to: IdleShot;
  t: number;
  duration: number;
  ease: string;
  via: Vector3[];
  viaTarget: Vector3[];
  lookLead: number;
  resolve?: () => void;
}

export interface GoOptions {
  duration: number;
  ease?: string;
  via?: Vector3[];
  viaTarget?: Vector3[];
  /**
   * >0: the view turns ahead of the move (e.g. 0.7 → look finishes at 1/1.7 of the move).
   * <0: the view lags behind the move (−0.4 → look starts at 40%). Keeps the
   * couple cut-out out of frame while the camera is off to its side.
   */
  lookLead?: number;
}

const UP = new Vector3(0, 1, 0);
const SPRING_TIME = 0.09; // s — final camera filter; hides velocity snaps on interruption

/**
 * Plays camera shots. Every move starts from where the camera *is* (never jumps),
 * every idle shot keeps drifting, and the final pose is spring-filtered so an
 * interrupted move eases into the new one instead of snapping.
 */
export class Director {
  time = 0;
  /** 1 = full idle drift, 0 = reduced motion. */
  motion = 1;
  aspect = 1;
  pointer = { x: 0, y: 0 };
  parallaxDeg = 1.5;

  current: IdleShot;
  transition: Transition | null = null;

  /** Unfiltered, choreographed pose. */
  readonly raw = new Pose();
  /** What the lens actually uses this frame. */
  readonly out = new Pose();

  private springs = new Map<string, { v: number }>();
  private parallax = { x: 0, y: 0, w: 0 };
  private curve = new CatmullRomCurve3([], false, "centripetal");
  private curveT = new CatmullRomCurve3([], false, "centripetal");
  private tgtPose = new Pose();
  private initialized = false;

  constructor(start: IdleShot) { this.current = start; }

  get busy(): boolean { return this.transition !== null; }
  get shotName(): string { return this.transition ? `→${this.transition.to.name}` : this.current.name; }
  /** 0..1 progress of the running move (1 when resting). */
  get progress(): number { return this.transition ? Math.min(1, this.transition.t / this.transition.duration) : 1; }

  /** Fly to `shot`, starting from the current lens pose. Interrupts any running move. */
  go(shot: IdleShot, o: GoOptions): Promise<void> {
    this.transition?.resolve?.();
    return new Promise((resolve) => {
      this.transition = {
        from: this.out.clone(),
        to: shot, t: 0, duration: Math.max(0.001, o.duration), ease: o.ease ?? "easeInOutCubic",
        via: o.via ?? [], viaTarget: o.viaTarget ?? [], lookLead: o.lookLead ?? 0, resolve,
      };
    });
  }

  /** Jump straight to `shot` (reduced motion — the caller cross-fades the frame). */
  cut(shot: IdleShot): void {
    this.transition?.resolve?.();
    this.transition = null;
    this.current = shot;
    this.initialized = false;
  }

  update(dt: number): Pose {
    this.time += dt;
    const raw = this.raw;
    const tr = this.transition;
    if (tr) {
      tr.t += dt;
      const u = Math.min(1, tr.t / tr.duration);
      const e = ease(tr.ease, u);
      const to = tr.to.pose(this.time, this.aspect, this.motion, this.tgtPose);
      if (tr.via.length) {
        this.curve.points = [tr.from.pos, ...tr.via, to.pos];
        this.curve.updateArcLengths();
        this.curve.getPointAt(e, raw.pos);
      } else raw.pos.lerpVectors(tr.from.pos, to.pos, e);
      const L = tr.lookLead;
      const uLook = L >= 0 ? Math.min(1, u * (1 + L)) : Math.max(0, (u + L) / (1 + L));
      const eLook = ease(tr.ease, uLook);
      if (tr.viaTarget.length) {
        this.curveT.points = [tr.from.target, ...tr.viaTarget, to.target];
        this.curveT.updateArcLengths();
        this.curveT.getPointAt(eLook, raw.target);
      } else raw.target.lerpVectors(tr.from.target, to.target, eLook);
      raw.fov = MathUtils.lerp(tr.from.fov, to.fov, e);
      // Focus pulls a touch ahead of the move, like a focus puller anticipating the landing.
      const ef = ease("easeInOutCubic", Math.min(1, u * 1.15));
      raw.focus = Math.exp(MathUtils.lerp(Math.log(tr.from.focus), Math.log(to.focus), ef));
      raw.bokeh = MathUtils.lerp(tr.from.bokeh, to.bokeh, ef);
      raw.focusRange = Math.exp(MathUtils.lerp(Math.log(tr.from.focusRange), Math.log(to.focusRange), ef));
      if (u >= 1) {
        this.current = tr.to;
        this.transition = null;
        tr.resolve?.();
      }
    } else {
      this.current.pose(this.time, this.aspect, this.motion, raw);
    }

    // Pointer parallax: orbit ≤ parallaxDeg around the focus point, only while resting.
    const wantW = !this.transition && this.current.parallax && this.motion > 0 ? 1 : 0;
    const k = 1 - Math.exp(-dt * 3);
    this.parallax.w += (wantW - this.parallax.w) * (1 - Math.exp(-dt * 1.5));
    this.parallax.x += (this.pointer.x - this.parallax.x) * k;
    this.parallax.y += (this.pointer.y - this.parallax.y) * k;

    if (!this.initialized) {
      this.out.copy(raw);
      this.springs.clear();
      this.initialized = true;
    }
    const o = this.out;
    o.pos.set(this.damp("px", o.pos.x, raw.pos.x, dt), this.damp("py", o.pos.y, raw.pos.y, dt), this.damp("pz", o.pos.z, raw.pos.z, dt));
    o.target.set(this.damp("tx", o.target.x, raw.target.x, dt), this.damp("ty", o.target.y, raw.target.y, dt), this.damp("tz", o.target.z, raw.target.z, dt));
    o.fov = this.damp("fov", o.fov, raw.fov, dt);
    o.focus = this.damp("f", o.focus, raw.focus, dt);
    o.bokeh = this.damp("b", o.bokeh, raw.bokeh, dt);
    o.focusRange = this.damp("fr", o.focusRange, raw.focusRange, dt);
    return o;
  }

  /** Applies `out` + pointer parallax to a three.js camera. */
  apply(cam: PerspectiveCamera): void {
    const o = this.out;
    const w = this.parallax.w;
    const yaw = MathUtils.degToRad(this.parallaxDeg) * this.parallax.x * w;
    const pitch = MathUtils.degToRad(this.parallaxDeg) * this.parallax.y * w * 0.6;
    const dir = _d.copy(o.pos).sub(o.target);
    const dist = dir.length();
    // Orbit around the plane of focus (not the look-at point) so near layers slide.
    const pivot = _p.copy(o.target).sub(o.pos).setLength(Math.min(o.focus, dist)).add(o.pos);
    const off = _o.copy(o.pos).sub(pivot).applyAxisAngle(UP, -yaw);
    const right = _r.crossVectors(off, UP).normalize();
    off.applyAxisAngle(right, pitch);
    cam.position.copy(pivot).add(off);
    const tgtOff = _t.copy(o.target).sub(pivot).applyAxisAngle(UP, -yaw).applyAxisAngle(right, pitch);
    cam.lookAt(tgtOff.add(pivot));
    if (Math.abs(cam.fov - o.fov) > 1e-4) { cam.fov = o.fov; cam.updateProjectionMatrix(); }
  }

  private damp(key: string, cur: number, target: number, dt: number): number {
    let s = this.springs.get(key);
    if (!s) { s = { v: 0 }; this.springs.set(key, s); }
    return smoothDamp(cur, target, s, SPRING_TIME, dt);
  }
}

const _d = new Vector3(), _p = new Vector3(), _o = new Vector3(), _r = new Vector3(), _t = new Vector3();
