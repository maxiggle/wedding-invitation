"""M2 look-dev review sheet: S2 wide + S2 phone on top, S3 and S4 below.

    python qa/m2_sheet.py <stills dir> <out.jpg>

One JPEG, 1600 px wide, <= 400 KB (the review budget).
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).parent))
from contact_sheet import MAX_BYTES, MAX_W, font  # noqa: E402

GAP, LABEL = 6, 22
BG = (24, 20, 18)


def main() -> None:
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    im = {k: Image.open(src / f"{k}.png").convert("RGB") for k in ("S2", "S2_phone", "S3", "S4")}
    labels = {
        "S2": "S2 stage (desktop 16:10)",
        "S2_phone": "S2 phone",
        "S3": "S3 nightstand approach",
        "S4": "S4 invitation card",
    }
    # Row 1: S2 + portrait phone at the same height, filling the width.
    p = im["S2_phone"]
    a1 = im["S2"].width / im["S2"].height
    a2 = p.width / p.height
    h1 = int((MAX_W - 3 * GAP) / (a1 + a2))
    w1, w2 = round(h1 * a1), round(h1 * a2)
    # Row 2: S3 + S4 side by side.
    w3 = (MAX_W - 3 * GAP) // 2
    h3 = round(w3 * im["S3"].height / im["S3"].width)
    extra = src / "N1_frontL.png"
    he = h3 if extra.exists() else 0
    if extra.exists():
        im["N1"] = Image.open(extra).convert("RGB")
        labels["N1"] = "Flower stand close-up"
    H = GAP + LABEL + h1 + GAP + LABEL + h3 + GAP + ((LABEL + he + GAP) if he else 0)
    sheet = Image.new("RGB", (MAX_W, H), BG)
    d = ImageDraw.Draw(sheet)
    f = font(15)

    def put(key, x, y, w, h):
        d.text((x + 2, y + 3), labels[key], fill=(226, 214, 196), font=f)
        sheet.paste(im[key].resize((w, h), Image.LANCZOS), (x, y + LABEL))

    put("S2", GAP, GAP, w1, h1)
    put("S2_phone", GAP * 2 + w1, GAP, w2, h1)
    y2 = GAP + LABEL + h1 + GAP
    put("S3", GAP, y2, w3, h3)
    put("S4", GAP * 2 + w3, y2, w3, h3)
    if he:
        put("N1", GAP, y2 + LABEL + h3 + GAP, w3, he)

    q = 88
    while True:
        sheet.save(out, "JPEG", quality=q, optimize=True, progressive=True)
        if out.stat().st_size <= MAX_BYTES or q <= 40:
            break
        q -= 4
    print(f"wrote {out} {sheet.width}x{sheet.height} q{q} {out.stat().st_size // 1000} KB")


if __name__ == "__main__":
    main()
