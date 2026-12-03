// Exports the runtime card-face texture (transparent, text only) for Blender
// look-dev stills: assets/generated/lookdev_card_face.png. Not used at runtime.
// Needs `vite preview` on :4173 (or QA_URL).
import { createRequire } from "node:module";
import { writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const { chromium } = createRequire(join(root, "web/package.json"))("playwright");
const base = process.env.QA_URL ?? "http://localhost:4173";
const browser = await chromium.launch({ args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
const page = await browser.newPage();
await page.goto(`${base}/?qa=1`);
await page.waitForFunction(() => window.__wi);
const url = await page.evaluate(() => window.__wi.cardFace(false));
writeFileSync(join(root, "assets/generated/lookdev_card_face.png"), Buffer.from(url.split(",")[1], "base64"));
await browser.close();
console.log("wrote assets/generated/lookdev_card_face.png");
