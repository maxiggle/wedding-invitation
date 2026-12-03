"""Blender still | web screenshot, one row per shot (phone pair at the end).

    python qa/compare_sheet.py <stills dir> <qa/out> <out.jpg>

One JPEG, 1600 px wide, <= 400 KB.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).parent))
from contact_sheet import MAX_BYTES, MAX_W, font  # noqa: E402

GAP, LABEL = 6, 22


def main() -> None:
    stills, shots, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    rows = []
    for s in ("S2", "S3", "S4"):
        a, b = stills / f"{s}.jpg", shots / f"compare-{s}.png"
        if a.exists() and b.exists():
            rows.append((s, Image.open(a).convert("RGB"), Image.open(b).convert("RGB")))
    tw = (MAX_W - 3 * GAP) // 2
    th = round(tw / 1.6)
    phone = [(stills / "S2_phone.jpg"), (shots / "compare-S2_phone.png")]
    has_phone = all(p.exists() for p in phone)
    ph = 520
    pw = round(ph * 390 / 844)
    H = GAP + len(rows) * (LABEL + th + GAP) + ((LABEL + ph + GAP) if has_phone else 0)
    sheet = Image.new("RGB", (MAX_W, H), (24, 20, 18))
    d = ImageDraw.Draw(sheet)
    f = font(15)
    y = GAP
    for s, a, b in rows:
        d.text((GAP + 2, y + 3), f"{s}  Blender (Cycles)", fill=(226, 214, 196), font=f)
        d.text((2 * GAP + tw + 2, y + 3), f"{s}  web (three.js, baked)", fill=(226, 214, 196), font=f)
        sheet.paste(a.resize((tw, th), Image.LANCZOS), (GAP, y + LABEL))
        sheet.paste(b.resize((tw, th), Image.LANCZOS), (2 * GAP + tw, y + LABEL))
        y += LABEL + th + GAP
    if has_phone:
        d.text((GAP + 2, y + 3), "S2 phone  Blender | web", fill=(226, 214, 196), font=f)
        for i, p in enumerate(phone):
            sheet.paste(Image.open(p).convert("RGB").resize((pw, ph), Image.LANCZOS), (GAP + i * (pw + GAP), y + LABEL))
    q = 88
    while True:
        sheet.save(out, "JPEG", quality=q, optimize=True, progressive=True)
        if out.stat().st_size <= MAX_BYTES or q <= 40:
            break
        q -= 4
    print(f"wrote {out} {sheet.width}x{sheet.height} q{q} {out.stat().st_size // 1000} KB")


if __name__ == "__main__":
    main()
