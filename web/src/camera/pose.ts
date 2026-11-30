import { MathUtils, Vector3 } from "three";

/** Everything the lens needs for one frame. */
export class Pose {
  pos = new Vector3();
  target = new Vector3();
  /** Vertical field of view in degrees (already fitted to the viewport aspect). */
  fov = 40;
  /** Distance from the lens to the plane of focus, metres. */
  focus = 5;
  /** Depth of field strength (bokeh scale). */
  bokeh = 1;
  /** Range around the focus plane that stays sharp, metres. */
  focusRange = 2;

  copy(o: Pose): this {
    this.pos.copy(o.pos); this.target.copy(o.target);
    this.fov = o.fov; this.focus = o.focus; this.bokeh = o.bokeh; this.focusRange = o.focusRange;
    return this;
  }
  clone(): Pose { return new Pose().copy(this); }
}

/**
 * Widen the vertical FOV on narrow (portrait) screens so that at least
 * `minHalfWidth` metres either side of the subject stays in frame at `dist`.
 */
export function fitFov(baseVfov: number, aspect: number, minHalfWidth: number | undefined, dist: number, maxVfov = 72): number {
  if (!minHalfWidth) return baseVfov;
  const needH = 2 * Math.atan(minHalfWidth / dist);
  const needV = MathUtils.radToDeg(2 * Math.atan(Math.tan(needH / 2) / aspect));
  return Math.min(maxVfov, Math.max(baseVfov, needV));
}
