import { ConfigError, validateConfig, type CoupleConfig } from "./schema";

export const DEFAULT_SLUG = "adaeze-tobenna";
const SLUG_RE = /^[a-z0-9][a-z0-9-]{0,63}$/;

/** Couple is chosen by `?couple=<slug>` or by the first path segment (`/<slug>`). */
export function resolveSlug(loc: Location = window.location): string {
  const q = new URLSearchParams(loc.search).get("couple");
  if (q) return q.toLowerCase();
  const seg = loc.pathname.split("/").filter(Boolean)[0];
  if (seg && SLUG_RE.test(seg) && !seg.includes(".")) return seg;
  return DEFAULT_SLUG;
}

export interface LoadedConfig { config: CoupleConfig; baseUrl: string }

export async function loadConfig(slug: string): Promise<LoadedConfig> {
  if (!SLUG_RE.test(slug)) throw new ConfigError([`"${slug}" is not a valid invitation link`]);
  const baseUrl = `/couples/${slug}/`;
  let res: Response;
  try {
    res = await fetch(`${baseUrl}config.json`, { cache: "no-cache" });
  } catch {
    throw new ConfigError(["Could not reach the server. Check your connection and reload."]);
  }
  if (!res.ok) throw new ConfigError([`No invitation found for "${slug}" (HTTP ${res.status})`]);
  let raw: unknown;
  try {
    raw = await res.json();
  } catch (e) {
    throw new ConfigError([`config.json is not valid JSON: ${(e as Error).message}`]);
  }
  return { config: validateConfig(raw), baseUrl };
}

/** `?to=Name` → "Dear Name,"; otherwise "Hi Guest,". */
export function guestGreeting(loc: Location = window.location): string {
  const to = new URLSearchParams(loc.search).get("to")?.trim();
  if (!to) return "Hi Guest,";
  return `Dear ${to.slice(0, 60)},`;
}

export function resolveAsset(baseUrl: string, url: string): string {
  if (!url) return "";
  if (/^(https?:)?\/\//.test(url) || url.startsWith("/") || url.startsWith("data:")) return url;
  return baseUrl + url;
}
