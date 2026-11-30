// Per-couple config: couples/<slug>/config.json. Validated at startup; any
// problem is reported on the loader screen instead of a blank page.

export interface Venue { name: string; area: string; time?: string; mapsUrl: string }
export interface ScheduleItem { time: string; item: string }
export interface Contact { name: string; phone: string }
export interface BankAccount { bank: string; name: string; number: string }
export interface Registry { name: string; url: string }

export interface CoupleConfig {
  slug: string;
  partner1: string;
  partner2: string;
  initials: string;
  date: string;
  timeZone: string;
  ceremony: Venue;
  reception: Venue;
  schedule: ScheduleItem[];
  dressCode: { note: string; colors: string[] };
  story: string;
  contacts: Contact[];
  theme: { accent: string; doorVelvet: string; gold: string };
  couple: { image: string; heightM: number; exposure: number; temperature: number; saturation: number };
  rsvp: { endpoint: string; whatsapp: string; maxGuests: number };
  gifts: { note: string; accounts: BankAccount[]; registries: Registry[] };
  gallery: string[];
  uploadUrl: string;
  music: string;
}

export class ConfigError extends Error {
  constructor(public problems: string[]) {
    super(`Invalid invitation config:\n- ${problems.join("\n- ")}`);
  }
}

type Obj = Record<string, unknown>;
const isObj = (v: unknown): v is Obj => typeof v === "object" && v !== null && !Array.isArray(v);
const HEX = /^#[0-9a-fA-F]{6}$/;

/** Validates `raw` and returns a fully-populated config (optional fields defaulted). */
export function validateConfig(raw: unknown): CoupleConfig {
  const p: string[] = [];
  if (!isObj(raw)) throw new ConfigError(["config.json must be a JSON object"]);

  const str = (o: Obj, k: string, path: string, required = true): string => {
    const v = o[k];
    if (v === undefined || v === null) {
      if (required) p.push(`${path}${k} is required`);
      return "";
    }
    if (typeof v !== "string") { p.push(`${path}${k} must be text`); return ""; }
    if (required && !v.trim()) p.push(`${path}${k} must not be empty`);
    return v;
  };
  const num = (o: Obj, k: string, path: string, def: number, min = -Infinity, max = Infinity): number => {
    const v = o[k];
    if (v === undefined) return def;
    if (typeof v !== "number" || !Number.isFinite(v)) { p.push(`${path}${k} must be a number`); return def; }
    if (v < min || v > max) { p.push(`${path}${k} must be between ${min} and ${max}`); return def; }
    return v;
  };
  const obj = (o: Obj, k: string, path: string): Obj => {
    const v = o[k];
    if (v === undefined) return {};
    if (!isObj(v)) { p.push(`${path}${k} must be an object`); return {}; }
    return v;
  };
  const arr = <T>(o: Obj, k: string, path: string, each: (v: unknown, path: string) => T): T[] => {
    const v = o[k];
    if (v === undefined) return [];
    if (!Array.isArray(v)) { p.push(`${path}${k} must be a list`); return []; }
    return v.map((x, i) => each(x, `${path}${k}[${i}].`));
  };
  const color = (o: Obj, k: string, path: string, def: string): string => {
    const v = o[k];
    if (v === undefined) return def;
    if (typeof v !== "string" || !HEX.test(v)) { p.push(`${path}${k} must be a colour like #a51d4a`); return def; }
    return v;
  };
  const venue = (o: Obj, k: string): Venue => {
    const v = obj(o, k, "");
    return {
      name: str(v, "name", `${k}.`, false),
      area: str(v, "area", `${k}.`, false),
      time: str(v, "time", `${k}.`, false),
      mapsUrl: str(v, "mapsUrl", `${k}.`, false),
    };
  };

  const r = raw;
  const partner1 = str(r, "partner1", "");
  const partner2 = str(r, "partner2", "");
  let initials = str(r, "initials", "", false);
  if (!initials) initials = (partner1[0] ?? "") + (partner2[0] ?? "");
  if (initials.length > 3) p.push("initials must be at most 3 characters");

  const date = str(r, "date", "");
  if (date && Number.isNaN(Date.parse(date))) p.push(`date "${date}" is not a valid ISO date, e.g. 2026-12-29T10:00:00+01:00`);
  const timeZone = str(r, "timeZone", "", false) || "UTC";
  try { new Intl.DateTimeFormat("en", { timeZone }); } catch { p.push(`timeZone "${timeZone}" is not a known time zone`); }

  const theme = obj(r, "theme", "");
  const couple = obj(r, "couple", "");
  const rsvp = obj(r, "rsvp", "");
  const gifts = obj(r, "gifts", "");
  const dress = obj(r, "dressCode", "");

  const cfg: CoupleConfig = {
    slug: str(r, "slug", ""),
    partner1, partner2, initials: initials.toUpperCase(),
    date, timeZone,
    ceremony: venue(r, "ceremony"),
    reception: venue(r, "reception"),
    schedule: arr(r, "schedule", "", (v, path) => {
      if (!isObj(v)) { p.push(`${path} must be an object`); return { time: "", item: "" }; }
      return { time: str(v, "time", path, false), item: str(v, "item", path, false) };
    }).filter((s) => s.time || s.item),
    dressCode: {
      note: str(dress, "note", "dressCode.", false),
      colors: arr(dress, "colors", "dressCode.", (v, path) => {
        if (typeof v !== "string" || !HEX.test(v)) p.push(`${path.slice(0, -1)} must be a colour like #5a2a1f`);
        return String(v);
      }),
    },
    story: str(r, "story", "", false),
    contacts: arr(r, "contacts", "", (v, path) => {
      if (!isObj(v)) { p.push(`${path} must be an object`); return { name: "", phone: "" }; }
      return { name: str(v, "name", path, false), phone: str(v, "phone", path, false) };
    }).filter((c) => c.name || c.phone),
    theme: {
      accent: color(theme, "accent", "theme.", "#a51d4a"),
      doorVelvet: color(theme, "doorVelvet", "theme.", "#3b0a17"),
      gold: color(theme, "gold", "theme.", "#c9a24a"),
    },
    couple: {
      image: str(couple, "image", "couple.", false) || "couple.png",
      heightM: num(couple, "heightM", "couple.", 1.75, 1.2, 2.2),
      exposure: num(couple, "exposure", "couple.", 0, -3, 3),
      temperature: num(couple, "temperature", "couple.", 0, -1, 1),
      saturation: num(couple, "saturation", "couple.", 1, 0, 2),
    },
    rsvp: {
      endpoint: str(rsvp, "endpoint", "rsvp.", false),
      whatsapp: str(rsvp, "whatsapp", "rsvp.", false).replace(/[^\d]/g, ""),
      maxGuests: Math.round(num(rsvp, "maxGuests", "rsvp.", 2, 1, 20)),
    },
    gifts: {
      note: str(gifts, "note", "gifts.", false),
      accounts: arr(gifts, "accounts", "gifts.", (v, path) => {
        if (!isObj(v)) { p.push(`${path} must be an object`); return { bank: "", name: "", number: "" }; }
        return { bank: str(v, "bank", path, false), name: str(v, "name", path, false), number: str(v, "number", path, false) };
      }).filter((a) => a.number),
      registries: arr(gifts, "registries", "gifts.", (v, path) => {
        if (!isObj(v)) { p.push(`${path} must be an object with name and url`); return { name: "", url: "" }; }
        return { name: str(v, "name", path, false), url: str(v, "url", path, false) };
      }).filter((g) => g.url),
    },
    gallery: arr(r, "gallery", "", (v, path) => {
      if (typeof v !== "string") p.push(`${path.slice(0, -1)} must be an image URL`);
      return String(v);
    }),
    uploadUrl: str(r, "uploadUrl", "", false),
    music: str(r, "music", "", false),
  };

  if (cfg.rsvp.endpoint && !/^https?:\/\//.test(cfg.rsvp.endpoint)) p.push("rsvp.endpoint must start with https://");
  if (!cfg.rsvp.endpoint && !cfg.rsvp.whatsapp) p.push("rsvp needs either an endpoint or a whatsapp number");

  if (p.length) throw new ConfigError(p);
  return cfg;
}
