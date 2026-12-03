"""草地 detail 层实机截图对比：detail=0 / 0.25 / 0.5 三档。

裁同一块草地 + 局部放大，看 detail 到底给画面加了什么、有没有砂纸感。
"""

import os
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "map")

SHOTS = [
    ("_shot_detail0.png", "detail = 0  原始写实底"),
    ("_shot_detail025.png", "detail = 0.25  轻档"),
    ("_shot_detail050.png", "detail = 0.5  重档"),
]

# 草地集中区域：地图偏左下。用同一裁剪框保证可比。
# 1600×900 画面，草地在大片区域。取左下草地 + 中心草地两块。
REGIONS = [
    ("左下草地", 300, 620, 260),   # (cx, cy, half)
    ("中心草地", 900, 500, 200),
]


def font(sz):
    try:
        return ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", sz)
    except Exception:
        return ImageFont.load_default()


def label(img, text, xy, sz=18):
    d = ImageDraw.Draw(img)
    f = font(sz)
    tw = d.textlength(text, font=f)
    d.rectangle([xy[0] - 2, xy[1] - 2, xy[0] + tw + 10, xy[1] + sz + 8], fill=(20, 20, 22))
    d.text((xy[0] + 3, xy[1] + 2), text, fill=(238, 234, 226))


def main():
    # 打开三张
    imgs = []
    for fn, txt in SHOTS:
        p = os.path.join(ROOT, fn)
        if not os.path.exists(p):
            print("缺", p)
            return
        imgs.append((Image.open(p).convert("RGB"), txt))

    for rname, cx, cy, half in REGIONS:
        rows = []
        for im, txt in imgs:
            c = im.crop((cx - half, cy - half, cx + half, cy + half))
            c = c.resize((half * 4, half * 4), Image.NEAREST)   # 2× 放大
            tile = Image.new("RGB", (half * 4 + 20, half * 4 + 40), (16, 16, 18))
            tile.paste(c, (10, 10))
            label(tile, txt, (12, half * 4 + 16))
            rows.append(tile)

        W = sum(t.size[0] for t in rows)
        H = max(t.size[1] for t in rows)
        canvas = Image.new("RGB", (W, H), (16, 16, 18))
        x = 0
        for t in rows:
            canvas.paste(t, (x, 0))
            x += t.size[0]
        out = os.path.join(OUT, "_grass_detail_shot_%s.png" % rname)
        canvas.save(out)
        print("→", out, canvas.size)


if __name__ == "__main__":
    main()
