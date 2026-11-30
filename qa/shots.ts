// QA: screenshot every UI/camera state at desktop + phone, check camera
// continuity, idle drift, parallax and the couple-plane viewing angle, then
// build one light contact sheet per viewport.
//
//   node qa/shots.ts                  (expects `vite preview` on :4173; `make qa` does it all)
//   QA_URL=http://localhost:5173 node qa/shots.ts
//
// Uses the Playwright copy in web/node_modules (matches the pre-installed browser).
import { createRequire } from "node:module";
import { mkdirSync, writeFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const require = createRequire(join(root, "web/package.json"));
const { chromium, webkit } = require("playwright");
const BASE = process.env.QA_URL ?? "http://localhost:4173";
const OUT = join(root, "qa/out");
const ENGINES = (process.env.QA_ENGINES ?? "chromium").split(",");
mkdirSync(OUT, { recursive: true });

type Shot = { file: string; label: string };
type Report = Record<string, unknown>;

const VIEWPORTS = [
  { name: "desktop", width: 1440, height: 900, isMobile: false, hasTouch: false },
  { name: "phone", width: 390, height: 844, isMobile: true, hasTouch: true },
];

const launchArgs = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"];

async function run(engine: string, vp: (typeof VIEWPORTS)[number]) {
  const browserType = engine === "webkit" ? webkit : chromium;
  const browser = await browserType.launch(engine === "chromium" ? { args: launchArgs } : {});
  const ctx = await browser.newContext({
    viewport: { width: vp.width, height: vp.height }, deviceScaleFactor: 1, isMobile: vp.isMobile, hasTouch: vp.hasTouch,
  });
  const shots: Shot[] = [];
  const report: Report = { engine, viewport: vp.name };
  const errors: string[] = [];
  const tag = `${engine}-${vp.name}`;
  let n = 0;

  const open = async (query = "") => {
    const page = await ctx.newPage();
    page.on("pageerror", (e: Error) => errors.push(e.message));
    page.on("console", (m: { type(): string; text(): string }) => { if (m.type() === "error") errors.push(m.text()); });
    await page.goto(`${BASE}/?qa=1&tier=high${query}`);
    return page;
  };
  const snap = async (page: any, label: string, waitMs = 750) => {
    await page.waitForTimeout(waitMs); // let CSS layer transitions settle
    const file = `${tag}-${String(++n).padStart(2, "0")}.jpg`;
    await page.screenshot({ path: join(OUT, file), type: "jpeg", quality: 72 });
    shots.push({ file, label });
  };
  const wi = (page: any, expr: string) => page.evaluate(`(async () => { const w = window.__wi; return ${expr}; })()`);
  const ready = async (page: any) => { await page.waitForFunction(() => (window as any).__wi, null, { timeout: 60000 }); await wi(page, "w.ready"); };

  // 1. Loader (frozen) ------------------------------------------------------
  {
    const page = await open("&hold=loader");
    await page.waitForTimeout(600);
    await snap(page, "Loader", 200);
    await page.close();
  }
  // 2. Invalid config → readable error on the loader -------------------------
  {
    const page = await ctx.newPage();
    await page.route("**/couples/adaeze-tobenna/config.json", (r: any) =>
      r.fulfill({ contentType: "application/json", body: JSON.stringify({ slug: "x", partner1: "", date: "next spring", theme: { accent: "red" } }) }));
    await page.goto(`${BASE}/?qa=1`);
    await snap(page, "Invalid config", 900);
    await page.close();
  }
  // 3. Preparing… (clicked before the stage finished loading) ---------------
  {
    const page = await open("&slow=20000&to=Ngozi");
    await page.waitForFunction(() => (window as any).__wi, null, { timeout: 60000 });
    await wi(page, "w.advance(0.5)");
    await page.click("#seal-btn");
    await wi(page, "w.advance(0.6)");
    await snap(page, "Clicked early: Preparing… (?to=Ngozi)");
    await page.close();
  }

  // Main journey -------------------------------------------------------------
  const page = await open();
  await ready(page);
  await wi(page, "w.advance(1.0)");
  await snap(page, "S0 Doors (Hi Guest)");
  await page.click("#seal-btn"); // real click through the HTML hit target
  await wi(page, "w.advance(0.75)");
  await snap(page, "Doors opening (0.75s)", 100);
  await wi(page, "w.advance(1.25)");
  await snap(page, "S1 Fly-back (2.0s)", 100);
  await wi(page, "w.advance(2.6)");
  const a0 = await wi(page, "w.info()");
  await snap(page, "S2 Stage idle (t)");
  await wi(page, "w.advance(6)");
  await snap(page, "S2 Stage idle (t+6s): drift");
  await page.click("#view-invite");
  await wi(page, "w.advance(1.1)");
  await snap(page, "S3 To invitation (1.1s)", 100);
  await wi(page, "w.advance(1.6)");
  await snap(page, "S3 Invitation view");
  // Press & hold the card
  const box = await page.locator("#card-hold").boundingBox();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await wi(page, "w.advance(1.3)");
  await snap(page, "S4 Hold (card fills frame)");
  await page.mouse.up();
  await wi(page, "w.advance(1.2)");
  // Sheets
  for (const [sel, label] of [["#more-info", "Info sheet"], ['[data-sheet="rsvp"]', "RSVP sheet"], ['[data-sheet="gifts"]', "Gifts sheet"], ['[data-sheet="gallery"]', "Gallery sheet"]]) {
    await page.click(sel);
    await snap(page, label, 700);
    if (label === "Gallery sheet") {
      await page.click('[data-img="1"]');
      await snap(page, "Gallery lightbox", 300);
      await page.keyboard.press("Escape");
    }
    await page.keyboard.press("Escape");
    await page.waitForTimeout(500);
  }
  // Close invite, interrupted halfway by View Invitation again
  await page.click("#close-invite");
  await wi(page, "w.advance(1.0)");
  await snap(page, "S5 Close invite (1.0s)", 100);
  const traceStart = await wi(page, "w.trace.length");
  await wi(page, "w.viewInvite()"); // interrupt mid-move (programmatic: button is hidden mid-flight)
  await wi(page, "w.advance(0.8)");
  await wi(page, "w.closeInvite()");
  await wi(page, "w.advance(2.6)");
  await snap(page, "Back on stage after interruptions");
  // Analyse the whole trace
  const trace: any[] = await wi(page, "w.trace");
  report.continuity = analyseContinuity(trace);
  report.interruption = analyseContinuity(trace.slice(traceStart));
  const vis = trace.filter((s) => s.ca >= 0);
  const worst = vis.reduce((m, s) => (s.ca > m.ca ? s : m), vis[0]);
  report.coupleMaxViewAngle = `${worst.ca.toFixed(1)}° at ${worst.state}/${worst.shot}@${worst.t.toFixed(2)}s`;
  report.coupleMaxViewAngleIdle = Math.max(...vis.filter((s) => !s.shot.startsWith("→")).map((s) => s.ca)).toFixed(1);
  // Idle: never stops + front flowers slide against the backdrop
  const idle = await page.evaluate(() => {
    const w = (window as any).__wi, a = w.app, cam = a.camera;
    const V = cam.position.constructor;
    const proj = (x: number, y: number, z: number) => new V(x, y, z).project(cam);
    const out: { speed: number; rel: number }[] = [];
    let prev = cam.position.clone();
    for (let i = 0; i < 48; i++) {
      w.advance(0.5);
      const f = proj(1.6, 1.42, 0.6), b = proj(1.6, 1.42, -3.0);
      out.push({ speed: cam.position.distanceTo(prev) / 0.5, rel: (f.x - b.x) * innerWidth * 0.5 });
      prev = cam.position.clone();
    }
    return out;
  });
  const speeds = idle.map((s) => s.speed), rels = idle.map((s) => s.rel);
  report.idle = {
    minSpeed_cm_s: (Math.min(...speeds) * 100).toFixed(2),
    maxSpeed_cm_s: (Math.max(...speeds) * 100).toFixed(2),
    frontVsBackdropParallax_px: (Math.max(...rels) - Math.min(...rels)).toFixed(0),
  };
  report.stageInfo = a0;
  report.drawCallsStage = (await wi(page, "w.info()")).drawCalls;
  await page.close();

  // Reduced motion ------------------------------------------------------------
  {
    const p2 = await open("&motion=reduced");
    await ready(p2);
    await wi(p2, "w.advance(0.5)");
    await p2.click("#seal-btn");
    await wi(p2, "w.advance(0.1)");
    await snap(p2, "Reduced motion: cross-fade", 120);
    await wi(p2, "w.advance(1)");
    await snap(p2, "Reduced motion: stage (no drift)");
    await p2.close();
  }

  report.errors = errors;
  await browser.close();
  return { shots, report };
}

function analyseContinuity(trace: { x: number; y: number; z: number; t: number; shot: string; state: string }[]) {
  // Max frame-to-frame step and max change of velocity (snaps show up as spikes).
  // Only consecutive simulation steps count (the trace has gaps where the page was idle).
  let maxStep = 0, maxDv = 0, stepAt = "", dvAt = "";
  for (let i = 2; i < trace.length; i++) {
    const a = trace[i - 2], b = trace[i - 1], c = trace[i];
    if (Math.abs(c.t - b.t - (b.t - a.t)) > 1e-6) continue;
    const v1 = [b.x - a.x, b.y - a.y, b.z - a.z], v2 = [c.x - b.x, c.y - b.y, c.z - b.z];
    const st = Math.hypot(...v2), dv = Math.hypot(v2[0] - v1[0], v2[1] - v1[1], v2[2] - v1[2]);
    if (st > maxStep) { maxStep = st; stepAt = `${c.state}/${c.shot}@${c.t.toFixed(2)}s`; }
    if (dv > maxDv) { maxDv = dv; dvAt = `${c.state}/${c.shot}@${c.t.toFixed(2)}s`; }
  }
  return { frames: trace.length, maxStep_cm: (maxStep * 100).toFixed(2), stepAt, maxDeltaV_cm_per_frame: (maxDv * 100).toFixed(3), dvAt };
}

const all: Report[] = [];
for (const engine of ENGINES) {
  for (const vp of VIEWPORTS) {
    const { shots, report } = await run(engine, vp);
    all.push(report);
    const manifest = join(OUT, `${engine}-${vp.name}.json`);
    writeFileSync(manifest, JSON.stringify(shots, null, 1));
    const sheet = join(OUT, `contact-${engine}-${vp.name}.jpg`);
    execFileSync(process.env.QA_PYTHON ?? "python3", [join(root, "qa/contact_sheet.py"), manifest, sheet, vp.name === "phone" ? "8" : "4"], { stdio: "inherit" });
    console.log(JSON.stringify(report, null, 1));
  }
}
writeFileSync(join(OUT, "report.json"), JSON.stringify(all, null, 1));
