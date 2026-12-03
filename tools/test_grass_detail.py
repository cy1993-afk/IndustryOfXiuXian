"""草地「颗粒感 / 去照片感」实验：两种路线各出一版平铺对比。

背景
----
用户定的方向是「颗粒感」，不是「真像素风」。前两轮已经证掉：
  · 实拍图离线降采样 → 草叶 < 1 texel，糊成苔藓
  · 引擎后处理像素化 → 平均色的随机波动，不是色块
所以这里反着来：**加高频**，而不是减高频。

两条路
------
A  detail 叠层：保留现有 1024 草底，叠一层高频细节（细草屑 + 土粒 + 微噪），
   打散「贴图是一张平滑照片」的塑料感。色相纪律和法线不动。
B  T=512 中间档：草地降到 512（2px/texel），信息减半，多一分手绘颗粒，
   但仍能看出草叶。

只生成对比图，不改任何游戏资产。选定后再落到 gen_grass / shader / 贴图。
"""

import os
import numpy as np
from PIL import Image, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
TEX = os.path.join(ROOT, "assets", "terrain")
OUT = os.path.join(ROOT, "map")

SRC = "grass_wild.png"
SEED = 20261204


def to_np(im):
    return np.asarray(im, dtype=np.float32) / 255.0


def to_img(a):
    return Image.fromarray(np.clip(a * 255.0 + 0.5, 0, 255).astype(np.uint8))


def vnoise(shape, cells, octaves=3, persist=0.5, seed=0):
    rng = np.random.default_rng(seed)
    h, w = shape
    total = np.zeros(shape, dtype=np.float32)
    amp = 1.0
    norm = 0.0
    for o in range(octaves):
        ch = max(2, int(cells * (2 ** o)))
        cw = max(2, int(cells * (2 ** o)))
        g = rng.random((ch + 1, cw + 1)).astype(np.float32)
        gi = Image.fromarray((g * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC)
        total += amp * (np.asarray(gi, dtype=np.float32) / 255.0)
        norm += amp
        amp *= persist
    total /= max(norm, 1e-6)
    lo, hi = float(total.min()), float(total.max())
    return (total - lo) / (hi - lo) if hi - lo > 1e-6 else np.zeros(shape, dtype=np.float32)


def highfreq_noise(shape, seed=0, strength=0.05):
    """高频明度噪点：只在亮度上抖动，不动色相（迷彩斑的教训）。"""
    rng = np.random.default_rng(seed)
    n = rng.random(shape).astype(np.float32) - 0.5
    n = n - np.asarray(
        Image.fromarray((n * 128 + 128).astype(np.uint8)).filter(ImageFilter.BoxBlur(1.5)),
        dtype=np.float32) / 128.0  # 去低频，只留高频
    return n * strength


def debris(shape, seed=0, count=900):
    """细碎草屑/土粒：随机短线段，方向杂乱，明度略低于或略高于草底。

    不画色 —— 只画「明度差异的碎屑」，保持草地的绿色纪律。
    """
    from PIL import ImageDraw
    rng = np.random.default_rng(seed)
    h, w = shape
    layer = Image.new("L", (w, h), 128)   # 128 = 中性
    d = ImageDraw.Draw(layer)
    for _ in range(count):
        x = int(rng.integers(0, w))
        y = int(rng.integers(0, h))
        ang = rng.uniform(0, 3.1416)
        ln = int(rng.integers(2, 6))
        v = int(rng.integers(96, 160))     # 偏暗 96 ~ 偏亮 160
        dx, dy = np.cos(ang), np.sin(ang)
        d.line([(x, y), (x + dx * ln, y + dy * ln)], fill=v, width=1)
    a = np.asarray(layer, dtype=np.float32)
    a = (a - 128.0) / 128.0                # -0.25 ~ +0.25
    return a


def add_detail(a, amount_noise=0.05, amount_debris=0.10, seed=SEED):
    """在草地上叠 detail：高频噪点 + 碎屑。两者都只调制明度。"""
    n = highfreq_noise(a.shape[:2], seed, amount_noise)
    db = debris(a.shape[:2], seed + 1, count=int(a.shape[0] * a.shape[1] * 0.0011))
    f = 1.0 + n + db * amount_debris
    return np.clip(a * f[..., None], 0.0, 1.0)


def crop_tile(im, world=3.0, period=16.0):
    """取一块 world×world 世界单位的区域，像素数随贴图分辨率走。"""
    w = im.size[0]
    px = max(4, int(round(world * w / period)))
    x0 = (w - px) // 3
    y0 = (w - px) // 3
    return im.crop((x0, y0, x0 + px, y0 + px))


def tile2x2(im):
    """2×2 平铺，接缝一眼可见。"""
    w, h = im.size
    t = Image.new("RGB", (w * 2, h * 2))
    for r in range(2):
        for c in range(2):
            t.paste(im, (c * w, r * h))
    return t


def label(img, text, sz=20):
    from PIL import ImageDraw, ImageFont
    d = ImageDraw.Draw(img)
    try:
        f = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", sz)
    except Exception:
        f = ImageFont.load_default()
    tw = d.textlength(text, font=f)
    d.rectangle([4, 4, 4 + tw + 12, 4 + sz + 10], fill=(22, 22, 24))
    d.text((10, 8), text, fill=(240, 236, 228), font=f)


def make_tile(im, text, size=360):
    t = Image.new("RGB", (size + 20, size + 42), (16, 16, 18))
    t.paste(im.resize((size, size), Image.LANCZOS), (10, 10))
    label(t, text, 18)
    return t


def main():
    os.makedirs(OUT, exist_ok=True)
    src = Image.open(os.path.join(TEX, SRC)).convert("RGB")
    print("源:", src.size)
    a = to_np(src)

    # 原图（基线）
    base = src

    # 路 A：detail 叠层（噪点 + 碎屑，两档强度）
    a_soft = add_detail(a, amount_noise=0.04, amount_debris=0.08, seed=SEED)
    a_hard = add_detail(a, amount_noise=0.07, amount_debris=0.16, seed=SEED + 9)
    detail_soft = to_img(a_soft)
    detail_hard = to_img(a_hard)

    # 路 B：T=512 中间档（2px/texel）
    b512 = src.resize((512, 512), Image.LANCZOS)

    # 对照：T=256 16 色（前一轮已经证糊，放进来做「反例」提醒）
    def blockify(im, target):
        mid = max(target * 2, 64)
        im = im.resize((mid, mid), Image.BOX)
        for _ in range(3):
            im = im.filter(ImageFilter.MedianFilter(5))
        return im.resize((target, target), Image.BOX)
    b256 = blockify(src, 256).quantize(colors=16, dither=Image.Dither.NONE).convert("RGB")

    tiles = [
        make_tile(base, "原图 1024（基线）", 360),
        make_tile(detail_soft, "A detail 轻：噪点+碎屑", 360),
        make_tile(detail_hard, "A detail 重：噪点+碎屑", 360),
        make_tile(b512, "B T=512（2px/texel）", 360),
        make_tile(b256, "反例 T=256/16色（糊）", 360),
    ]
    W = sum(t.size[0] for t in tiles)
    H = max(t.size[1] for t in tiles)
    canvas = Image.new("RGB", (W, H), (16, 16, 18))
    x = 0
    for t in tiles:
        canvas.paste(t, (x, 0))
        x += t.size[0]
    canvas.save(os.path.join(OUT, "_grass_detail_compare.png"))
    print("→ _grass_detail_compare.png", canvas.size)

    # 局部放大：detail 到底加了什么，一眼看清
    ztiles = []
    for name, im in [("原图", base), ("detail 重", detail_hard), ("T=512", b512)]:
        c = crop_tile(im, world=1.5).resize((360, 360), Image.NEAREST)
        ztiles.append(make_tile(c, name + " 局部", 360))
    W = sum(t.size[0] for t in ztiles)
    zoom = Image.new("RGB", (W, max(t.size[1] for t in ztiles)), (16, 16, 18))
    x = 0
    for t in ztiles:
        zoom.paste(t, (x, 0))
        x += t.size[0]
    zoom.save(os.path.join(OUT, "_grass_detail_zoom.png"))
    print("→ _grass_detail_zoom.png", zoom.size)


if __name__ == "__main__":
    main()
