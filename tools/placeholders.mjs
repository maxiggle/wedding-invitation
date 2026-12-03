// Generates placeholder assets for the sample couple (no downloads):
//   web/public/couples/_placeholder/couple.png   — transparent silhouette, feet on the bottom edge
//   web/public/couples/_placeholder/gallery/N.jpg — sample gallery images
// Usage: node tools/placeholders.mjs
import { createRequire } from "node:module";
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const require = createRequire(join(root, "web/package.json"));
const { chromium } = require("playwright");
// Written to a separate folder so a real couple's photos are never overwritten.
const out = join(root, "web/public/couples/_placeholder");
mkdirSync(join(out, "gallery"), { recursive: true });

const W = 900, H = 1600;
const couple = `
<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">
 <defs>
  <linearGradient id="suit" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#3a3532"/><stop offset=".7" stop-color="#4d4743"/><stop offset="1" stop-color="#6a625c"/></linearGradient>
  <linearGradient id="gown" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#cfc8bf"/><stop offset=".65" stop-color="#e7e1d8"/><stop offset="1" stop-color="#f4efe7"/></linearGradient>
  <linearGradient id="skin" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#6b4a39"/><stop offset="1" stop-color="#8d634c"/></linearGradient>
 </defs>
 <!-- Groom -->
 <g>
  <path d="M250 1585 L262 1000 L408 1000 L418 1585 L352 1585 L338 1080 L322 1585 Z" fill="#2e2a28"/>
  <path d="M236 1588 q-4 -18 18 -22 l70 0 q6 12 0 22 z M330 1588 q-4 -18 18 -22 l78 0 q8 12 0 22 z" fill="#141210"/>
  <path d="M205 420 Q330 360 455 420 L470 760 L440 1030 L232 1030 L196 760 Z" fill="url(#suit)"/>
  <path d="M310 395 L330 520 L350 395 Z" fill="#f2eee8"/>
  <path d="M322 430 l8 -10 l8 10 l-8 10 z" fill="#7a1d35"/>
  <path d="M200 430 Q170 560 180 800 L215 800 L232 520 Z" fill="#3a3532"/>
  <path d="M455 430 Q505 520 520 640 L470 690 L455 560 Z" fill="#544d48"/>
  <rect x="300" y="330" width="60" height="70" rx="20" fill="url(#skin)"/>
  <ellipse cx="330" cy="268" rx="62" ry="78" fill="url(#skin)"/>
  <path d="M268 250 Q270 180 330 182 Q392 180 394 250 Q380 215 330 214 Q282 215 268 250 Z" fill="#1d1513"/>
 </g>
 <!-- Bride -->
 <g>
  <path d="M520 700 Q470 1100 330 1590 L880 1590 Q760 1100 700 700 Z" fill="url(#gown)"/>
  <path d="M540 430 Q610 400 690 430 L705 710 L515 710 Z" fill="url(#gown)"/>
  <path d="M520 700 Q610 730 700 700 L700 720 Q610 750 520 720 Z" fill="#c9b796"/>
  <path d="M470 640 Q520 600 560 640 L600 660 Q560 700 510 690 Z" fill="url(#skin)"/>
  <circle cx="490" cy="660" r="34" fill="#f6f3ee"/><circle cx="470" cy="650" r="20" fill="#ffffff"/><circle cx="510" cy="672" r="18" fill="#efe9df"/>
  <rect x="590" y="360" width="52" height="70" rx="18" fill="url(#skin)"/>
  <ellipse cx="616" cy="300" rx="56" ry="72" fill="url(#skin)"/>
  <path d="M556 300 Q548 214 616 212 Q690 212 680 300 Q670 250 616 246 Q566 250 556 300 Z" fill="#1d1513"/>
  <circle cx="660" cy="236" r="34" fill="#1d1513"/>
  <path d="M672 236 Q760 520 742 900 Q700 600 650 300 Z" fill="#ffffff" opacity=".35"/>
 </g>
</svg>`;

const galleryHtml = (i) => `<canvas id=c width=900 height=900></canvas><script>
 const c = document.getElementById('c').getContext('2d');
 const hues = [[38,40,88],[350,45,82],[30,30,70],[20,25,60],[45,35,90],[340,30,75]][${i}%6];
 const g = c.createLinearGradient(0,0,900,900);
 g.addColorStop(0,'hsl('+hues[0]+','+hues[1]+'%,'+hues[2]+'%)');
 g.addColorStop(1,'hsl('+(hues[0]+20)+','+(hues[1]-10)+'%,'+(hues[2]-25)+'%)');
 c.fillStyle=g; c.fillRect(0,0,900,900);
 c.globalAlpha=.25; c.fillStyle='#fff';
 for (let k=0;k<7;k++){ c.beginPath(); c.arc(150+k*110, 450+Math.sin(k+${i})*160, 60+20*Math.cos(k*${i}+1), 0, 7); c.fill(); }
 c.globalAlpha=.85; c.fillStyle='#3d2a24'; c.font='italic 64px serif'; c.textAlign='center';
 c.fillText('Sample photo ${i + 1}', 450, 470);
</script>`;

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: W, height: H } });
await page.setContent(`<html><body style="margin:0;background:transparent">${couple}</body></html>`);
writeFileSync(join(out, "couple.png"), await page.screenshot({ omitBackground: true, type: "png" }));
await page.setViewportSize({ width: 900, height: 900 });
for (let i = 0; i < 6; i++) {
  await page.goto("about:blank");
  await page.setContent(`<html><body style="margin:0">${galleryHtml(i)}</body></html>`);
  await page.waitForTimeout(50);
  writeFileSync(join(out, `gallery/${i + 1}.jpg`), await page.screenshot({ type: "jpeg", quality: 70 }));
}
await browser.close();
console.log("placeholders written to", out);
