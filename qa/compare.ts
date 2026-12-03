// M3 check: the web runtime against the approved Blender stills, shot for shot.
//
//   node qa/compare.ts        (expects `vite preview` on :4173; `make compare` does it all)
//
// Reduced motion puts every idle shot on its exact base pose (no drift), which
// is what the Blender shot cameras are. Output: qa/out/compare-*.jpg and one
// light sheet, review/m3/compare.jpg (Blender left, web right).
import { createRequire } from "node:module";
import { mkdirSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const require = createRequire(join(root, "web/package.json"));
const { chromium } = require("playwright");
const BASE = process.env.QA_URL ?? "http://localhost:4173";
const OUT = join(root, "qa/out");
const STILLS = process.env.STILLS ?? join(root, "review/m2");
const PY = process.env.QA_PYTHON ?? join(root, ".venv/bin/python");
mkdirSync(OUT, { recursive: true });

const launchArgs = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"];
const SHOTS = [
  { name: "S2", vp: { width: 1280, height: 800 }, flow: "stage" },
  { name: "S3", vp: { width: 1280, height: 800 }, flow: "invite" },
  { name: "S4", vp: { width: 1280, height: 800 }, flow: "hold" },
  { name: "S2_phone", vp: { width: 390, height: 844 }, flow: "stage" },
];

const browser = await chromium.launch({ args: launchArgs });
const errors: string[] = [];
for (const s of SHOTS) {
  const ctx = await browser.newContext({ viewport: s.vp, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  page.on("pageerror", (e: Error) => errors.push(`${s.name}: ${e.message}`));
  page.on("console", (m: { type(): string; text(): string }) => {
    if (m.type() === "error" || m.type() === "warning") errors.push(`${s.name} console: ${m.text()}`);
  });
  await page.goto(`${BASE}/?qa=1&tier=high&motion=reduced${process.env.QA_QUERY ?? ""}`);
  await page.waitForFunction(() => (window as any).__wi, null, { timeout: 120000 });
  const wi = (expr: string) => page.evaluate(`(async () => { const w = window.__wi; return ${expr}; })()`);
  await wi("w.ready");
  await wi("w.open()");
  await wi("w.advance(4)");
  if (s.flow !== "stage") { await wi("w.viewInvite()"); await wi("w.advance(3)"); }
  if (s.flow === "hold") { await wi("w.holdStart()"); await wi("w.advance(2)"); }
  // Hide the HTML layer: the comparison is about the 3D image only.
  await page.addStyleTag({ content: "body * { visibility: hidden !important; } #gl { visibility: visible !important; }" });
  await wi("w.advance(0.5)");
  await page.waitForTimeout(300);
  await page.screenshot({ path: join(OUT, `compare-${s.name}.png`) });
  console.log(`${s.name}:`, JSON.stringify(await wi("w.info()")));
  await ctx.close();
}
await browser.close();
if (errors.length) console.log("errors:\n  " + errors.join("\n  "));

mkdirSync(join(root, "review/m3"), { recursive: true });
execFileSync(PY, [join(root, "qa/compare_sheet.py"), STILLS, OUT, join(root, "review/m3/compare.jpg")], { stdio: "inherit" });
