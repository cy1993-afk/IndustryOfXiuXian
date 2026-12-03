"""把 base / 4px / 20px 三张截图按「角色周围同一块区域」裁出来放大并排。

为什么要看局部
--------------
全图缩略会把像素块平均掉，看起来「差不多」。真正决定能不能用的是角色：
16px 的角色在 900px 高的画面里只有 64 屏幕像素高，占 7%。
任何让地面「看起来像素化」的块尺寸，同时也会把角色压成 3~4 块。
这张图就是把那个临界点点出来。
"""

import os
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
OUT = os.path.join(ROOT, "map")

SHOTS = [
    ("_shot_pix_base.png", "原始 无像素化"),
    ("_shot_pix04.png", "4px 块 = 1 texel"),
    ("_shot_pix20.png", "20px 块 = 5 texel"),
]

# 角色在 1600×900 画面里的位置（三张同机位，可直接复用同一裁剪框）
CX, CY = 810, 440
HALF = 90          # 裁 180×180
ZOOM = 2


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
    tiles = []
    for fn, txt in SHOTS:
        p = os.path.join(ROOT, fn)
        if not os.path.exists(p):
            print("缺", p)
            continue
        im = Image.open(p).convert("RGB")
        c = im.crop((CX - HALF, CY - HALF, CX + HALF, CY + HALF))
        c = c.resize((HALF * 2 * ZOOM, HALF * 2 * ZOOM), Image.NEAREST)
        tile = Image.new("RGB", (HALF * 2 * ZOOM + 20, HALF * 2 * ZOOM + 40), (16, 16, 18))
        tile.paste(c, (10, 10))
        label(tile, txt, (12, HALF * 2 * ZOOM + 16))
        tiles.append(tile)

    if not tiles:
        return
    W = sum(t.size[0] for t in tiles)
    H = max(t.size[1] for t in tiles)
    canvas = Image.new("RGB", (W, H), (16, 16, 18))
    x = 0
    for t in tiles:
        canvas.paste(t, (x, 0))
        x += t.size[0]
    canvas.save(os.path.join(OUT, "_pixel_post_char_compare.png"))
    print("→", canvas.size)

    # 全图：一行三张缩略，看整体氛围
    thumbs = []
    for fn, txt in SHOTS:
        p = os.path.join(ROOT, fn)
        if not os.path.exists(p):
            continue
        im = Image.open(p).convert("RGB").resize((520, 293), Image.LANCZOS)
        t = Image.new("RGB", (540, 333), (16, 16, 18))
        t.paste(im, (10, 10))
        label(t, txt, (12, 305), 16)
        thumbs.append(t)
    if thumbs:
        W = sum(t.size[0] for t in thumbs)
        c2 = Image.new("RGB", (W, 333), (16, 16, 18))
        x = 0
        for t in thumbs:
            c2.paste(t, (x, 0))
            x += t.size[0]
        c2.save(os.path.join(OUT, "_pixel_post_full_compare.png"))
        print("→", c2.size)


if __name__ == "__main__":
    main()
