export type EaseName = "linear" | "easeInOutCubic" | "easeInOutQuart" | "easeOutCubic" | "easeInOutSine";

export const easings: Record<EaseName, (t: number) => number> = {
  linear: (t) => t,
  easeInOutCubic: (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2),
  easeInOutQuart: (t) => (t < 0.5 ? 8 * t * t * t * t : 1 - Math.pow(-2 * t + 2, 4) / 2),
  easeOutCubic: (t) => 1 - Math.pow(1 - t, 3),
  easeInOutSine: (t) => -(Math.cos(Math.PI * t) - 1) / 2,
};

export const ease = (name: string | undefined, t: number): number =>
  (easings[(name ?? "easeInOutCubic") as EaseName] ?? easings.easeInOutCubic)(Math.min(1, Math.max(0, t)));

/**
 * Critically damped spring toward a target (Unity-style SmoothDamp). Used as a
 * final filter on the camera so interrupted moves never show a velocity snap.
 */
export function smoothDamp(
  current: number, target: number, vel: { v: number }, smoothTime: number, dt: number,
): number {
  const st = Math.max(1e-4, smoothTime);
  const omega = 2 / st;
  const x = omega * dt;
  const exp = 1 / (1 + x + 0.48 * x * x + 0.235 * x * x * x);
  const change = current - target;
  const temp = (vel.v + omega * change) * dt;
  vel.v = (vel.v - omega * temp) * exp;
  return target + (change + temp) * exp;
}
