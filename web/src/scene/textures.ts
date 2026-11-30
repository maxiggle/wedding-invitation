// Per-couple textures generated at runtime from config (never baked).
import { CanvasTexture, LinearFilter, LinearMipmapLinearFilter, NoColorSpace, SRGBColorSpace, type Texture } from "three";
import type { CoupleConfig } from "../config/schema";
import { SCRIPT, SERIF } from "./fonts";

function canvas(w: number, h: number) {
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  const ctx = c.getContext("2d")!;
  return { c, ctx };
}

function toTexture(c: HTMLCanvasElement, srgb = true, anisotropy = 8): Texture {
  const t = new CanvasTexture(c);
  t.colorSpace = srgb ? SRGBColorSpace : NoColorSpace;
  t.anisotropy = anisotropy;
  t.minFilter = LinearMipmapLinearFilter;
  t.magFilter = LinearFilter;
  t.needsUpdate = true;
  return t;
}

/** Fit a font size so `text` is at most `maxW` wide. */
function fitFont(ctx: CanvasRenderingContext2D, text: string, font: (px: number) => string, px: number, maxW: number) {
  ctx.font = font(px);
  const w = ctx.measureText(text).width;
  if (w > maxW) { px = Math.floor(px * (maxW / w)); ctx.font = font(px); }
  return px;
}

export const NAMES_ASPECT = 2; // canvas 2048×1024

/** Couple's names: two lines in a light serif, with a large script "&" in the accent colour. */
export function makeNamesTexture(cfg: CoupleConfig): Texture {
  const W = 2048, H = 1024;
  const { c, ctx } = canvas(W, H);
  ctx.textAlign = "center";
  ctx.textBaseline = "alphabetic";
  const ink = "#4a2e25";
  // Large script ampersand behind the names.
  ctx.fillStyle = cfg.theme.accent;
  ctx.globalAlpha = 0.9;
  ctx.font = `400 520px ${SCRIPT}`;
  ctx.fillText("&", W * 0.5, H * 0.79);
  ctx.globalAlpha = 1;
  ctx.fillStyle = ink;
  const serif = (px: number) => `400 ${px}px ${SERIF}`;
  fitFont(ctx, cfg.partner1, serif, 230, W * 0.86);
  ctx.fillText(cfg.partner1, W * 0.42, H * 0.37);
  fitFont(ctx, cfg.partner2, serif, 230, W * 0.86);
  ctx.fillText(cfg.partner2, W * 0.58, H * 0.92);
  return toTexture(c);
}

export function formatDate(cfg: CoupleConfig, opts: Intl.DateTimeFormatOptions): string {
  return new Intl.DateTimeFormat("en-GB", { timeZone: cfg.timeZone, ...opts }).format(new Date(cfg.date));
}

function ordinal(n: number) {
  const s = ["th", "st", "nd", "rd"], v = n % 100;
  return n + (s[(v - 20) % 10] || s[v] || s[0]);
}

export function longDate(cfg: CoupleConfig): string {
  const d = new Date(cfg.date);
  const parts = new Intl.DateTimeFormat("en-GB", { timeZone: cfg.timeZone, weekday: "long", day: "numeric", month: "long", year: "numeric" })
    .formatToParts(d);
  const get = (t: string) => parts.find((p) => p.type === t)?.value ?? "";
  return `${get("weekday")}, ${ordinal(Number(get("day")))} ${get("month")} ${get("year")}`;
}

export function timeText(cfg: CoupleConfig): string {
  return cfg.ceremony.time || formatDate(cfg, { hour: "numeric", minute: "2-digit", hour12: true }).toUpperCase();
}

export const CARD_PX = { w: 1463, h: 2048 };

/**
 * The card's face text. `paper` draws the background + a simple border (graybox);
 * otherwise it's transparent, to sit over the baked relief card (M3).
 */
export function makeCardTexture(cfg: CoupleConfig, paper = true): Texture {
  const { w: W, h: H } = CARD_PX;
  const { c, ctx } = canvas(W, H);
  if (paper) {
    ctx.fillStyle = "#fbf7ef";
    ctx.fillRect(0, 0, W, H);
    ctx.strokeStyle = cfg.theme.gold;
    ctx.lineWidth = 6;
    ctx.strokeRect(70, 70, W - 140, H - 140);
    ctx.lineWidth = 2;
    ctx.strokeRect(96, 96, W - 192, H - 192);
  }
  const ink = "#3d2a24";
  const soft = "#6d5a4e";
  ctx.textAlign = "center";
  ctx.textBaseline = "alphabetic";
  const cx = W / 2;
  const maxW = W * 0.7;
  const serif = (wgt: number, italic = false) => (px: number) => `${italic ? "italic " : ""}${wgt} ${px}px ${SERIF}`;

  ctx.fillStyle = soft;
  fitFont(ctx, "Kindly join us for the wedding of", serif(400, true), 64, maxW);
  ctx.fillText("Kindly join us for the wedding of", cx, 430);

  ctx.fillStyle = ink;
  fitFont(ctx, cfg.partner1, serif(500), 190, maxW);
  ctx.fillText(cfg.partner1, cx, 660);
  ctx.fillStyle = cfg.theme.accent;
  ctx.font = `400 200px ${SCRIPT}`;
  ctx.fillText("&", cx, 840);
  ctx.fillStyle = ink;
  fitFont(ctx, cfg.partner2, serif(500), 190, maxW);
  ctx.fillText(cfg.partner2, cx, 1030);

  // Divider
  ctx.strokeStyle = cfg.theme.gold;
  ctx.lineWidth = 3;
  ctx.beginPath(); ctx.moveTo(cx - 180, 1110); ctx.lineTo(cx + 180, 1110); ctx.stroke();

  ctx.fillStyle = ink;
  const dateLine = `${longDate(cfg)}  |  ${timeText(cfg)}`;
  fitFont(ctx, dateLine, serif(500), 62, maxW);
  ctx.fillText(dateLine, cx, 1210);

  const block = (label: string, v: CoupleConfig["ceremony"], y: number) => {
    if (!v.name && !v.area) return;
    ctx.fillStyle = cfg.theme.accent;
    fitFont(ctx, label.toUpperCase(), serif(600), 44, maxW);
    ctx.fillText(label.toUpperCase().split("").join(" "), cx, y);
    ctx.fillStyle = ink;
    fitFont(ctx, v.name, serif(500), 64, maxW);
    ctx.fillText(v.name, cx, y + 78);
    ctx.fillStyle = soft;
    fitFont(ctx, v.area, serif(400, true), 54, maxW);
    ctx.fillText(v.area, cx, y + 146);
  };
  block("Ceremony", cfg.ceremony, 1350);
  block("Reception", cfg.reception, 1600);

  ctx.fillStyle = soft;
  fitFont(ctx, "Hold down on invite for a closer view", serif(400, true), 46, maxW);
  ctx.fillText("Hold down on invite for a closer view", cx, 1880);
  return toTexture(c, true, 16);
}

/**
 * Wax-seal monogram: height field (initials + rim) → normal map, plus a colour
 * map. Applied to a 3D seal mesh with a gold metallic material.
 */
export function makeSealTextures(cfg: CoupleConfig): { color: Texture; normal: Texture } {
  const S = 512;
  const { c: hc, ctx: h } = canvas(S, S);
  h.fillStyle = "#000"; h.fillRect(0, 0, S, S);
  // Raised outer rim + inner ring
  h.strokeStyle = "#fff"; h.lineWidth = 34;
  h.beginPath(); h.arc(S / 2, S / 2, S * 0.43, 0, Math.PI * 2); h.stroke();
  h.strokeStyle = "#999"; h.lineWidth = 6;
  h.beginPath(); h.arc(S / 2, S / 2, S * 0.36, 0, Math.PI * 2); h.stroke();
  h.fillStyle = "#fff";
  h.textAlign = "center"; h.textBaseline = "middle";
  const ini = cfg.initials;
  fitFont(h, ini, (px) => `600 ${px}px ${SERIF}`, 210, S * 0.58);
  h.fillText(ini, S / 2, S * 0.52);
  // Soften into a height field.
  const { c: bc, ctx: b } = canvas(S, S);
  b.filter = "blur(5px)";
  b.drawImage(hc, 0, 0);
  const height = b.getImageData(0, 0, S, S).data;

  const { c: nc, ctx: n } = canvas(S, S);
  const out = n.createImageData(S, S);
  const hAt = (x: number, y: number) => height[(Math.min(S - 1, Math.max(0, y)) * S + Math.min(S - 1, Math.max(0, x))) * 4] / 255;
  const strength = 6;
  for (let y = 0; y < S; y++) {
    for (let x = 0; x < S; x++) {
      const dx = (hAt(x + 1, y) - hAt(x - 1, y)) * strength;
      const dy = (hAt(x, y + 1) - hAt(x, y - 1)) * strength;
      const len = Math.hypot(dx, dy, 1);
      const i = (y * S + x) * 4;
      out.data[i] = ((-dx / len) * 0.5 + 0.5) * 255;
      out.data[i + 1] = ((dy / len) * 0.5 + 0.5) * 255;
      out.data[i + 2] = ((1 / len) * 0.5 + 0.5) * 255;
      out.data[i + 3] = 255;
    }
  }
  n.putImageData(out, 0, 0);

  // Colour: gold wax with darker recesses.
  const { c: cc, ctx: col } = canvas(S, S);
  const g = col.createRadialGradient(S * 0.42, S * 0.38, S * 0.05, S / 2, S / 2, S * 0.5);
  g.addColorStop(0, shade(cfg.theme.gold, 1.15));
  g.addColorStop(1, shade(cfg.theme.gold, 0.7));
  col.fillStyle = g; col.fillRect(0, 0, S, S);
  col.globalCompositeOperation = "multiply";
  col.globalAlpha = 0.35;
  col.drawImage(bc, 0, 0);
  return { color: toTexture(cc), normal: toTexture(nc, false) };
}

export function shade(hex: string, k: number): string {
  const n = parseInt(hex.slice(1), 16);
  const ch = (s: number) => Math.max(0, Math.min(255, Math.round(((n >> s) & 255) * k)));
  return `rgb(${ch(16)},${ch(8)},${ch(0)})`;
}

/** Soft radial blob (white→transparent) for contact shadows. */
export function makeBlobTexture(): Texture {
  const S = 256;
  const { c, ctx } = canvas(S, S);
  const g = ctx.createRadialGradient(S / 2, S / 2, 0, S / 2, S / 2, S / 2);
  g.addColorStop(0, "rgba(255,255,255,1)");
  g.addColorStop(0.45, "rgba(255,255,255,0.55)");
  g.addColorStop(1, "rgba(255,255,255,0)");
  ctx.fillStyle = g; ctx.fillRect(0, 0, S, S);
  return toTexture(c, false, 1);
}
