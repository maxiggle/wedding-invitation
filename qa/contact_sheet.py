"""Build a light review contact sheet: JPEG, <= 1600 px wide, <= 400 KB.

    python qa/contact_sheet.py <manifest.json> <out.jpg> <columns>

The manifest is a list of {"file": "...jpg", "label": "..."} relative to its folder.
"""
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

MAX_W = 1600
MAX_BYTES = 400_000


def font(size: int):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf"):
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def main() -> None:
    manifest, out, cols = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])
    items = json.loads(manifest.read_text())
    imgs = [(Image.open(manifest.parent / it["file"]).convert("RGB"), it["label"]) for it in items]
    gap, label_h = 6, 22
    tile_w = (MAX_W - gap * (cols + 1)) // cols
    w0, h0 = imgs[0][0].size
    tile_h = round(tile_w * h0 / w0)
    rows = (len(imgs) + cols - 1) // cols
    sheet = Image.new("RGB", (MAX_W, rows * (tile_h + label_h + gap) + gap), (24, 20, 18))
    d = ImageDraw.Draw(sheet)
    f = font(13 if cols > 5 else 15)
    for i, (im, label) in enumerate(imgs):
        r, c = divmod(i, cols)
        x = gap + c * (tile_w + gap)
        y = gap + r * (tile_h + label_h + gap)
        sheet.paste(im.resize((tile_w, tile_h), Image.LANCZOS), (x, y + label_h))
        d.text((x + 2, y + 3), f"{i + 1}. {label}", fill=(236, 217, 176), font=f)
    q = 82
    while True:
        sheet.save(out, "JPEG", quality=q, optimize=True, progressive=True)
        if out.stat().st_size <= MAX_BYTES or q <= 40:
            break
        q -= 6
    print(f"contact sheet {out} {sheet.size[0]}x{sheet.size[1]} {out.stat().st_size // 1024} KB (q={q})")


if __name__ == "__main__":
    main()
