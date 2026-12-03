"""实拍材质 → 像素风：可比对的上屏模拟

为什么要有这个脚本
------------------
「Godot 能不能把实拍图变像素」在引擎里能做，但**做在哪个环节**决定成败。
这里把三种落点做成同尺寸对比图，直接用眼睛判，不靠猜。

三种落点
--------
A 现状：贴图 1024，PERIOD 16 世界单位 → 64 texel/单位。
        屏幕 64px/单位（ortho_size 14.0625 下 900/14.0625）。
        → **1 texel = 1 屏幕像素**，这是「高清写实」，不是像素风。
        「像素化」= 让 1 texel 占 N×N 屏幕像素。

B 贴图降到 256 + 减色 16：
        256/16 = 16 texel/单位，屏幕 64px → 每 texel 4×4 屏像素。
        **恰好等于 PPU 16**（角色贴图也是 16px/单位），地面和角色同一格子。

C 贴图降到 128 + 减色 12：
        8 texel/单位 → 每 texel 8×8 屏像素。更硬的像素风，但地面信息量减半。

上屏模拟的算法（关键，保证三格可比）
------------------------------
屏幕像素 / texel = 1024 / T。所以取屏幕上 4×4 世界单位（= 256 屏幕像素）的一块：
  1024 贴图裁 256px → 1:1 显示
  256  贴图裁 64px  → NEAREST 放大 4× → 256
  128  贴图裁 32px  → NEAREST 放大 8× → 256
三张都是 256×256，拼在一起就是「同一块地、同一面积、不同像素风」的真实观感。

降采样的正确顺序（直接 resize 会糊成低分辨率照片）
--------------------------------------------
1. 保边平滑成色块：反复中值滤波。摄影材质的草叶/颗粒在高分辨率下是细节，
   在 256 下是脏噪点。先糊成色块，再降，才是「像素画」而不是「糊照片」。
2. 面积平均降采样（BOX，不是 LANCZOS —— LANCZOS 有负瓣，会振铃）。
3. 中位切分减色，**不抖色**（抖色在像素风里会变成棋盘雪花）。
4. 减色后补偿饱和度：色数一少，画面会整体发灰。
"""

import os
import numpy as np
from PIL import Image, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
TEX = os.path.join(ROOT, "assets", "terrain")
OUT = os.path.join(ROOT, "map")

PERIOD = 16.0          # 一个贴图周期覆盖的世界单位
SCREEN = 64.0          # 屏幕像素/世界单位


def crop_region(im, world=4.0):
    """取一块 world×world 世界单位的区域。

    像素数由贴图自身的分辨率决定：texel/单位 = 贴图边长 / PERIOD。
    1024 → 64/单位 → 4 单位 = 256px；256 → 64px；128 → 32px。
    """
    w, h = im.size
    px = max(4, int(round(world * w / PERIOD)))
    x0 = (w - px) // 3                # 偏左一点，避开正中可能的平坦区
    y0 = (h - px) // 3
    return im.crop((x0, y0, x0 + px, y0 + px))


def blockify(im, target, rounds=3, median=5):
    """保边平滑 → 面积平均降采样。返回 target×target。"""
    # 先降一半再做中值，省时间且色块更整
    mid = max(target * 2, 64)
    im = im.resize((mid, mid), Image.BOX)
    for _ in range(rounds):
        im = im.filter(ImageFilter.MedianFilter(median))
    return im.resize((target, target), Image.BOX)


def reduce_colors(im, n, sat_gain=1.10):
    """中位切分减色（无抖色）+ 饱和度补偿。"""
    q = im.quantize(colors=n, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    q = q.convert("RGB")
    a = np.asarray(q, dtype=np.float32) / 255.0
    g = a.mean(axis=-1, keepdims=True)
    a = np.clip(g + (a - g) * sat_gain, 0.0, 1.0)
    return Image.fromarray((a * 255.0 + 0.5).astype(np.uint8))


def upscale(im, factor):
    return im.resize((im.size[0] * factor, im.size[1] * factor), Image.NEAREST)


def label(img, text, font_size=20, xy=(8, 6)):
    from PIL import ImageDraw, ImageFont
    d = ImageDraw.Draw(img)
    try:
        f = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", font_size)
    except Exception:
        f = ImageFont.load_default()
    tw = d.textlength(text, font=f)
    x, y = xy
    d.rectangle([x - 2, y - 2, x + tw + 12, y + font_size + 8], fill=(24, 24, 26))
    d.text((x + 4, y + 2), text, fill=(240, 236, 228), font=f)
    return img


def make_tile(im, text, size, pad=10):
    """把图贴进一格，标签放在下方，返回整格。"""
    tile = Image.new("RGB", (size + pad * 2, size + 40), (18, 18, 20))
    tile.paste(im.resize((size, size), Image.NEAREST), (pad, pad))
    label(tile, text, xy=(pad, size + pad + 8))
    return tile


def main():
    os.makedirs(OUT, exist_ok=True)
    src = Image.open(os.path.join(TEX, "grass_wild.png")).convert("RGB")
    print("源:", src.size)

    world = 4.0

    # A 现状：1024 贴图，1 texel = 1 屏幕像素
    a = crop_region(src, world)

    # B 256 / 16 色 → 每 texel 4×4 屏幕像素（= PPU 16）
    b_small = reduce_colors(blockify(src, 256, rounds=3, median=5), 16)
    b = upscale(crop_region(b_small, world), 4)          # 64px → 256

    # C 128 / 12 色 → 每 texel 8×8 屏幕像素
    c_small = reduce_colors(blockify(src, 128, rounds=4, median=5), 12)
    c = upscale(crop_region(c_small, world), 8)          # 32px → 256

    # D 对照：只减色不降分辨率（海报滤镜，不是像素风）
    d = reduce_colors(src, 16, sat_gain=1.0).resize((256, 256), Image.BOX)
    d = crop_region(reduce_colors(src, 16, sat_gain=1.0), world)

    tiles = [
        make_tile(a, "A 现状 1024  texel=1px  写实", 256),
        make_tile(d, "D 1024 仅减16色  海报化", 256),
        make_tile(b, "B 256/16色  texel=4px  =PPU16", 256),
        make_tile(c, "C 128/12色  texel=8px  硬像素", 256),
    ]
    W = sum(t.size[0] for t in tiles)
    H = max(t.size[1] for t in tiles)
    canvas = Image.new("RGB", (W, H), (18, 18, 20))
    x = 0
    for t in tiles:
        canvas.paste(t, (x, 0))
        x += t.size[0]
    canvas.save(os.path.join(OUT, "_photo_to_pixel_ab.png"))
    print("→ _photo_to_pixel_ab.png", canvas.size)

    # 局部 8× 放大：看像素格边缘是否干净
    z, zs = 8, 4.0
    az = crop_region(src, zs).resize((32 * z, 32 * z), Image.NEAREST)
    bz = upscale(crop_region(b_small, zs), z)
    cz = upscale(crop_region(c_small, zs), z)
    zt = [make_tile(az, "A 写实 8×", 256),
          make_tile(bz, "B 256/16色 8×", 256),
          make_tile(cz, "C 128/12色 8×", 256)]
    zw = sum(t.size[0] for t in zt)
    zoom = Image.new("RGB", (zw, 296), (18, 18, 20))
    x = 0
    for t in zt:
        zoom.paste(t, (x, 0))
        x += t.size[0]
    zoom.save(os.path.join(OUT, "_photo_to_pixel_zoom.png"))
    print("→ _photo_to_pixel_zoom.png", zoom.size)

    upscale(b_small, 4).save(os.path.join(OUT, "_pixel_grass_256x4.png"))
    print("→ _pixel_grass_256x4.png (256 贴图 4× 上屏预览)")

    materials_grid(src)


def materials_grid(_src=None):
    """跨材质对比：哪些贴图降采样后还能认出来，哪些直接糊。

    同一套算法，同一块世界面积（4 世界单位），唯一变量是材质本身的
    空间频率：石板是「大块结构」，草地是「高频细线」。
    """
    specs = [
        ("grass_wild", 16.0, "草地"),
        ("stone_lit", 16.0, "石板路"),
        ("stone_wall", 4.0, "石墙(P=4)"),
        ("road_lit", 16.0, "土路"),
    ]
    size = 220
    rows = []
    for name, period, label_cn in specs:
        try:
            im = Image.open(os.path.join(TEX, name + ".png")).convert("RGB")
        except FileNotFoundError:
            continue
        if im.size != (1024, 1024):
            im = im.resize((1024, 1024), Image.LANCZOS)

        # 写实版：该 PERIOD 下 4 世界单位的区域
        def crop_with(im2, world=4.0):
            w = im2.size[0]
            px = max(4, int(round(world * w / period)))
            x0 = (w - px) // 3
            y0 = (w - px) // 3
            return im2.crop((x0, y0, x0 + px, y0 + px))

        # 像素版 = 16 texel/世界单位，屏幕 64px/单位 → 每 texel 4 屏像素
        target = int(period * 16)
        small = reduce_colors(blockify(im, target, rounds=3, median=5), 16)
        factor = max(1, int(round(64.0 / 16.0)))   # =4
        pix = crop_with(small).resize(
            (crop_with(im).size[0] * factor, crop_with(im).size[1] * factor), Image.NEAREST)

        real_tile = make_tile(crop_with(im), "%s 写实" % label_cn, size)
        pix_tile = make_tile(pix, "%s %dpx/16色" % (label_cn, target), size)
        rows.append((real_tile, pix_tile))

    if not rows:
        return
    cw, ch = rows[0][0].size
    W = cw * 2
    H = ch * len(rows)
    canvas = Image.new("RGB", (W, H), (18, 18, 20))
    for i, (r, p) in enumerate(rows):
        canvas.paste(r, (0, i * ch))
        canvas.paste(p, (cw, i * ch))
    canvas.save(os.path.join(OUT, "_photo_to_pixel_materials.png"))
    print("→ _photo_to_pixel_materials.png", canvas.size)


if __name__ == "__main__":
    main()
