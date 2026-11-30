import type { CoupleConfig } from "../config/schema";
import { resolveAsset } from "../config/load";
import { longDate, timeText } from "../scene/textures";
import { icons } from "./icons";

export type SheetName = "info" | "rsvp" | "gifts" | "gallery";

const esc = (s: string) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);
const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/** In-page sheets (never an outside app) with focus trapping and Esc to close. */
export class Sheets {
  private root = document.getElementById("sheet-root")!;
  private openName: SheetName | null = null;
  private lastFocus: HTMLElement | null = null;
  private timer = 0;
  private lightbox: HTMLElement | null = null;
  onChange: (open: boolean) => void = () => {};

  constructor(private cfg: CoupleConfig, private baseUrl: string, private guestName: string) {
    document.addEventListener("keydown", (e) => this.onKey(e), true);
  }

  get isOpen() { return this.openName !== null; }
  get current() { return this.openName; }

  open(name: SheetName) {
    if (this.openName) this.close(false);
    this.lastFocus = document.activeElement as HTMLElement;
    this.openName = name;
    const titles: Record<SheetName, string> = { info: "Wedding Information", rsvp: "RSVP", gifts: "Gift Registry", gallery: "Gallery" };
    this.root.innerHTML = `
      <div class="scrim" data-close></div>
      <div class="sheet" role="dialog" aria-modal="true" aria-labelledby="sheet-title">
        <header><h2 id="sheet-title">${titles[name]}</h2>
          <button class="x" type="button" data-close aria-label="Close">${icons.close}</button></header>
        <div class="body">${this[name]()}</div>
      </div>`;
    this.root.querySelectorAll("[data-close]").forEach((el) => el.addEventListener("click", () => this.close()));
    this.wire(name);
    document.getElementById("ui")!.inert = true;
    requestAnimationFrame(() => {
      this.root.classList.add("sheet-open");
      (this.root.querySelector(".sheet .x") as HTMLElement)?.focus({ preventScroll: true });
    });
    this.onChange(true);
  }

  close(restoreFocus = true) {
    if (!this.openName) return;
    this.closeLightbox();
    clearInterval(this.timer);
    this.openName = null;
    this.root.classList.remove("sheet-open");
    const old = this.root.innerHTML;
    document.getElementById("ui")!.inert = false;
    window.setTimeout(() => { if (!this.openName && this.root.innerHTML === old) this.root.innerHTML = ""; }, 450);
    if (restoreFocus) this.lastFocus?.focus({ preventScroll: true });
    this.onChange(false);
  }

  private onKey(e: KeyboardEvent) {
    if (!this.openName) return;
    if (e.key === "Escape") {
      e.preventDefault(); e.stopPropagation();
      if (this.lightbox) this.closeLightbox(); else this.close();
      return;
    }
    if (this.lightbox && (e.key === "ArrowLeft" || e.key === "ArrowRight")) {
      this.stepLightbox(e.key === "ArrowLeft" ? -1 : 1);
      return;
    }
    if (e.key !== "Tab") return;
    const scope = (this.lightbox ?? this.root.querySelector(".sheet")) as HTMLElement;
    const f = [...scope.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((el) => el.offsetParent !== null || el === document.activeElement);
    if (!f.length) return;
    const first = f[0], last = f[f.length - 1];
    if (e.shiftKey && (document.activeElement === first || !scope.contains(document.activeElement))) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && (document.activeElement === last || !scope.contains(document.activeElement))) { e.preventDefault(); first.focus(); }
  }

  // ---------- Info ----------
  private info(): string {
    const c = this.cfg;
    const venue = (label: string, v: CoupleConfig["ceremony"]) => !v.name && !v.area ? "" : `
      <h3>${label}</h3>
      <div class="venue"><div><div class="name">${esc(v.name)}</div><div class="muted">${esc(v.area)}${v.time ? ` · ${esc(v.time)}` : ""}</div></div>
      ${v.mapsUrl ? `<a class="chip-link" href="${esc(v.mapsUrl)}" target="_blank" rel="noopener">${icons.pin}Map</a>` : ""}</div>`;
    return `
      <p style="font-size:1.35rem;margin-top:12px">${esc(c.partner1)} <span style="font-family:var(--script);color:var(--accent);font-size:1.6em">&amp;</span> ${esc(c.partner2)}</p>
      <p class="muted">${esc(longDate(c))} · ${esc(timeText(c))}</p>
      <div class="countdown" aria-label="Countdown to the wedding" data-countdown>
        <div><b data-u="d">–</b><span>Days</span></div><div><b data-u="h">–</b><span>Hours</span></div>
        <div><b data-u="m">–</b><span>Mins</span></div><div><b data-u="s">–</b><span>Secs</span></div>
      </div>
      ${venue("Ceremony", c.ceremony)}
      ${venue("Reception", c.reception)}
      ${c.schedule.length ? `<h3>Order of the day</h3><ul class="schedule">${c.schedule.map((s) => `<li><time>${esc(s.time)}</time><span>${esc(s.item)}</span></li>`).join("")}</ul>` : ""}
      ${c.dressCode.note || c.dressCode.colors.length ? `<h3>Dress code</h3><p>${esc(c.dressCode.note)}</p>
        <div class="swatches">${c.dressCode.colors.map((col) => `<i style="background:${esc(col)}" title="${esc(col)}"></i>`).join("")}</div>` : ""}
      ${c.story ? `<h3>Our story</h3><p>${esc(c.story)}</p>` : ""}
      ${c.contacts.length ? `<h3>Contacts</h3><div class="contacts">${c.contacts.map((p) => `
        <div class="venue"><div class="name">${esc(p.name)}</div>
        <a class="chip-link" href="tel:${esc(p.phone.replace(/[^\d+]/g, ""))}">${icons.phone}${esc(p.phone)}</a></div>`).join("")}</div>` : ""}`;
  }

  private tickCountdown() {
    const el = this.root.querySelector("[data-countdown]");
    if (!el) return;
    let ms = new Date(this.cfg.date).getTime() - Date.now();
    if (ms <= 0) {
      el.outerHTML = `<p class="countdown-done" style="margin-top:14px;font-size:1.3rem;color:var(--accent)">${ms > -86400000 ? "Today is the day!" : "Just married!"}</p>`;
      clearInterval(this.timer);
      return;
    }
    const d = Math.floor(ms / 86400000); ms -= d * 86400000;
    const h = Math.floor(ms / 3600000); ms -= h * 3600000;
    const m = Math.floor(ms / 60000); ms -= m * 60000;
    const s = Math.floor(ms / 1000);
    const set = (u: string, v: number) => { const b = el.querySelector(`[data-u="${u}"]`); if (b) b.textContent = String(v).padStart(2, "0"); };
    set("d", d); set("h", h); set("m", m); set("s", s);
  }

  // ---------- RSVP ----------
  private rsvp(): string {
    const max = this.cfg.rsvp.maxGuests;
    const guest = /^Dear (.*),$/.exec(this.guestName)?.[1] ?? "";
    return `
      <p class="muted" style="margin-top:12px">Kindly let us know if you can make it.</p>
      <form class="form" novalidate>
        <label>Your name <input type="text" name="name" autocomplete="name" required value="${esc(guest)}" maxlength="80"></label>
        <fieldset style="border:0;padding:0;margin:0"><legend style="font-weight:600;margin-bottom:6px">Will you attend?</legend>
          <div class="seg">
            <label><input type="radio" name="attending" value="yes" checked><span>Joyfully accept</span></label>
            <label><input type="radio" name="attending" value="no"><span>Regretfully decline</span></label>
          </div></fieldset>
        <label data-guests>Number of guests (including you)
          <select name="guests">${Array.from({ length: max }, (_, i) => `<option>${i + 1}</option>`).join("")}</select></label>
        <label>Message for the couple <textarea name="message" maxlength="600" placeholder="Optional"></textarea></label>
        <button class="btn-primary" type="submit">Send RSVP</button>
        <p class="status" role="status"></p>
      </form>`;
  }

  private wireRsvp() {
    const form = this.root.querySelector("form")!;
    const status = form.querySelector(".status")!;
    const guestsLabel = form.querySelector<HTMLElement>("[data-guests]")!;
    form.addEventListener("change", () => {
      const yes = (form.elements.namedItem("attending") as RadioNodeList).value === "yes";
      guestsLabel.style.display = yes ? "" : "none";
    });
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(form);
      const name = String(fd.get("name") ?? "").trim();
      if (!name) { status.textContent = "Please enter your name."; (form.elements.namedItem("name") as HTMLElement).focus(); return; }
      const attending = fd.get("attending") === "yes";
      const reply = {
        couple: this.cfg.slug, name, attending,
        guests: attending ? Number(fd.get("guests") ?? 1) : 0,
        message: String(fd.get("message") ?? "").trim(),
        sentAt: new Date().toISOString(),
      };
      const btn = form.querySelector("button[type=submit]") as HTMLButtonElement;
      if (this.cfg.rsvp.endpoint) {
        btn.disabled = true; status.textContent = "Sending…";
        try {
          const res = await fetch(this.cfg.rsvp.endpoint, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(reply) });
          if (!res.ok) throw new Error(String(res.status));
          status.textContent = attending ? "Thank you! We can't wait to celebrate with you." : "Thank you for letting us know. You'll be missed.";
        } catch {
          status.textContent = "Sorry, that didn't go through. Please try again.";
          btn.disabled = false;
        }
      } else {
        const text = attending
          ? `Hello ${this.cfg.partner1} & ${this.cfg.partner2}! This is ${name}. I joyfully accept your wedding invitation${reply.guests > 1 ? ` (${reply.guests} guests)` : ""}.${reply.message ? `\n\n${reply.message}` : ""}`
          : `Hello ${this.cfg.partner1} & ${this.cfg.partner2}! This is ${name}. Sadly I can't make it to the wedding.${reply.message ? `\n\n${reply.message}` : ""}`;
        const url = `https://wa.me/${this.cfg.rsvp.whatsapp}?text=${encodeURIComponent(text)}`;
        window.open(url, "_blank", "noopener");
        status.textContent = "Opening WhatsApp with your reply…";
      }
    });
  }

  // ---------- Gifts ----------
  private gifts(): string {
    const g = this.cfg.gifts;
    return `
      ${g.note ? `<p style="margin-top:12px">${esc(g.note)}</p>` : ""}
      ${g.accounts.map((a, i) => `
        <div class="account">
          <div class="muted">${esc(a.bank)}</div>
          <button class="copy-btn" type="button" data-copy="${i}" aria-label="Copy account number ${esc(a.number)}">${icons.copy}<span>Copy</span></button>
          <div class="num">${esc(a.number)}</div>
          <div>${esc(a.name)}</div>
        </div>`).join("")}
      ${g.registries.length ? `<h3>Registries</h3>${g.registries.map((r) => `<p><a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.name || r.url)}</a></p>`).join("")}` : ""}`;
  }

  private wireGifts() {
    this.root.querySelectorAll<HTMLButtonElement>("[data-copy]").forEach((b) => {
      b.addEventListener("click", async () => {
        const num = this.cfg.gifts.accounts[Number(b.dataset.copy)].number;
        let ok = false;
        try { await navigator.clipboard.writeText(num); ok = true; } catch {
          const ta = document.createElement("textarea");
          ta.value = num; ta.style.position = "fixed"; ta.style.opacity = "0";
          document.body.appendChild(ta); ta.select();
          try { ok = document.execCommand("copy"); } catch { /* ignore */ }
          ta.remove();
        }
        const label = b.querySelector("span")!;
        label.textContent = ok ? "Copied" : "Copy failed";
        setTimeout(() => (label.textContent = "Copy"), 1800);
      });
    });
  }

  // ---------- Gallery ----------
  private gallery(): string {
    const imgs = this.cfg.gallery.map((u) => resolveAsset(this.baseUrl, u));
    const upload = this.cfg.uploadUrl
      ? `<p style="margin-top:16px"><a class="chip-link" href="${esc(this.cfg.uploadUrl)}" target="_blank" rel="noopener">${icons.upload}Share your photos</a></p>` : "";
    if (!imgs.length) return `<p class="muted" style="margin-top:14px">Photos will appear here after the wedding.</p>${upload}`;
    return `<div class="grid">${imgs.map((u, i) => `<button type="button" data-img="${i}" aria-label="Open photo ${i + 1} of ${imgs.length}"><img src="${esc(u)}" alt="" loading="lazy" decoding="async"></button>`).join("")}</div>${upload}`;
  }

  private lbIndex = 0;
  private wireGallery() {
    this.root.querySelectorAll<HTMLButtonElement>("[data-img]").forEach((b) => b.addEventListener("click", () => this.openLightbox(Number(b.dataset.img))));
  }
  openLightbox(i: number) {
    const imgs = this.cfg.gallery.map((u) => resolveAsset(this.baseUrl, u));
    if (!imgs.length) return;
    this.closeLightbox();
    this.lbIndex = (i + imgs.length) % imgs.length;
    const lb = document.createElement("div");
    lb.className = "lightbox";
    lb.setAttribute("role", "dialog");
    lb.setAttribute("aria-modal", "true");
    lb.setAttribute("aria-label", "Photo viewer");
    lb.innerHTML = `<img alt="Photo ${this.lbIndex + 1}" src="${esc(imgs[this.lbIndex])}">
      <button class="nav prev" type="button" aria-label="Previous photo">${icons.chevL}</button>
      <button class="nav next" type="button" aria-label="Next photo">${icons.chevR}</button>
      <button class="x sheet-x" type="button" aria-label="Close photo">${icons.close}</button>
      <div class="count">${this.lbIndex + 1} / ${imgs.length}</div>`;
    lb.querySelector(".prev")!.addEventListener("click", () => this.stepLightbox(-1));
    lb.querySelector(".next")!.addEventListener("click", () => this.stepLightbox(1));
    lb.querySelector(".x")!.addEventListener("click", () => this.closeLightbox());
    let sx = 0;
    lb.addEventListener("pointerdown", (e) => (sx = e.clientX));
    lb.addEventListener("pointerup", (e) => { const dx = e.clientX - sx; if (Math.abs(dx) > 50) this.stepLightbox(dx > 0 ? -1 : 1); });
    this.root.appendChild(lb);
    this.lightbox = lb;
    (lb.querySelector(".x") as HTMLElement).focus();
  }
  private stepLightbox(d: number) { const i = this.lbIndex + d; this.openLightbox(i); }
  private closeLightbox() {
    if (!this.lightbox) return;
    this.lightbox.remove();
    this.lightbox = null;
    (this.root.querySelector(`[data-img="${this.lbIndex}"]`) as HTMLElement | null)?.focus();
  }

  private wire(name: SheetName) {
    if (name === "info") { this.tickCountdown(); this.timer = window.setInterval(() => this.tickCountdown(), 1000); }
    if (name === "rsvp") this.wireRsvp();
    if (name === "gifts") this.wireGifts();
    if (name === "gallery") this.wireGallery();
  }
}
