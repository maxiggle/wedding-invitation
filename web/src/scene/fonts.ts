// Self-hosted OFL fonts (latin subset only), loaded through the FontFace API so
// they count toward the loader progress and are ready before canvas text is drawn.
import cg400 from "@fontsource/cormorant-garamond/files/cormorant-garamond-latin-400-normal.woff2?url";
import cg400i from "@fontsource/cormorant-garamond/files/cormorant-garamond-latin-400-italic.woff2?url";
import cg500 from "@fontsource/cormorant-garamond/files/cormorant-garamond-latin-500-normal.woff2?url";
import cg600 from "@fontsource/cormorant-garamond/files/cormorant-garamond-latin-600-normal.woff2?url";
import pinyon from "@fontsource/pinyon-script/files/pinyon-script-latin-400-normal.woff2?url";

export const SERIF = '"Cormorant Garamond", "Times New Roman", serif';
export const SCRIPT = '"Pinyon Script", "Cormorant Garamond", cursive';

const faces: [string, string, FontFaceDescriptors][] = [
  ["Cormorant Garamond", cg400, { weight: "400", style: "normal" }],
  ["Cormorant Garamond", cg400i, { weight: "400", style: "italic" }],
  ["Cormorant Garamond", cg500, { weight: "500", style: "normal" }],
  ["Cormorant Garamond", cg600, { weight: "600", style: "normal" }],
  ["Pinyon Script", pinyon, { weight: "400", style: "normal" }],
];

export async function loadFonts(onEach?: () => void): Promise<void> {
  await Promise.all(
    faces.map(async ([family, url, desc]) => {
      try {
        const f = new FontFace(family, `url(${url}) format("woff2")`, { display: "swap", ...desc });
        await f.load();
        document.fonts.add(f);
      } catch (e) {
        console.warn("font failed", family, e);
      } finally {
        onEach?.();
      }
    }),
  );
}
export const FONT_COUNT = faces.length;
