# -*- coding: utf-8 -*-
"""道具 / 植被贴图（透明背景）

grass_tuft.png  512×128  野草丛图集（4 种变体横排，每种 128×128）

为什么从 16×16 改成 128×128
--------------------------
16px 画布上画草叶，一根叶子只有 1px 宽，斜线必然跳格断线，最后只能画成
「锯齿尖刺」——远看像绿色栅栏。而地面这轮已经换成 1024px 摄影材质，
16px 的像素尖刺跟写实地面放在一起是两种画风在打架，这是「质感」最后
一块短板。

128px 画布可以画 25~35 根 2~3px 宽的弧形草叶，再 4× 超采样抗锯齿，
边缘是柔的、叶片是弯的、能透过草看到地面。草簇尺寸由 shader 的 quad
控制，与贴图分辨率无关，所以换图集不影响散布密度和世界尺度。

    python tools/make_props.py
"""
import json
import os
import random

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

with open(os.path.join(ROOT, "map", "palette.json"), encoding="utf-8") as f:
    _TEX = json.load(f)["textures"]


def ramp(name):
    return [tuple(int(h[i:i + 2], 16) for i in (1, 3, 5)) for h in _TEX[name]["ramp"]]


GRASS = ramp("grass")

# 摄影草地取样出来的色阶：比调色板更闷、更黄，才和 1024px 地面同族。
# 索引：0 最亮梢 … 5 最暗根
TONE = [
    (152, 170, 96),
    (128, 148, 78),
    (104, 124, 62),
    (84, 102, 48),
    (64, 78, 38),
    (46, 56, 28),
]
DRY = (132, 118, 70)      # 枯草，混 8% 进去，否则一丛纯绿像塑料盆栽

SS = 4                    # 超采样倍数
CELL = 128
COLS = 4


def _blade(dr, mr, bx, by, h, lean, w0, base_col, rng, droop=0.0):
    """画一根草叶：底部宽 w0，向上变细并弯曲，顶端收成一点。

    亮度沿叶片做**连续**渐变（根 0.70 → 梢 1.16），不分段。
    上一版按 t 硬切三段颜色，上屏是一节一节的色带；
    而顶端用 max(0.06,...) 保底宽度，会留一个 1~2px 的平头，
    远看整丛像被剪刀剪过。
    """
    seg = 20
    prev = None
    for i in range(seg + 1):
        t = i / seg
        # 1.25 次幂：根部几乎竖直，往上越弯越明显；droop 让部分叶片倒伏
        x = bx + lean * (t ** 1.25) + droop * (t ** 3.0)
        y = by - h * t
        w = w0 * (1.0 - t) ** 0.50
        if i == seg:
            w = 0.0                      # 最后一环收成一点，才是尖
        k = 0.70 + 0.46 * t
        col = (min(255, int(base_col[0] * k)),
               min(255, int(base_col[1] * k)),
               min(255, int(base_col[2] * k)))
        if prev is not None:
            x0, y0, ww0, c0 = prev
            dr.polygon(
                [(x0 - ww0, y0), (x0 + ww0, y0), (x + w, y), (x - w, y)],
                fill=c0)
            mr.polygon(
                [(x0 - ww0, y0), (x0 + ww0, y0), (x + w, y), (x - w, y)],
                fill=255)
        prev = (x, y, w, col)


def grass_tuft():
    """4 种野草丛横排成 512×128 图集，每种 128×128。"""
    W, H = CELL * COLS * SS, CELL * SS
    # RGB 与 alpha 分开画：透明区域填草色，缩小后边缘不会发黑
    rgb = Image.new("RGB", (W, H), TONE[3])
    dr = ImageDraw.Draw(rgb)
    msk = Image.new("L", (W, H), 0)
    mr = ImageDraw.Draw(msk)

    for v in range(COLS):
        rng = random.Random(101 + v * 37)
        ox = v * CELL * SS
        cx = ox + CELL * SS * 0.5

        # 后排先画（矮、暗），前排后画（高、亮）—— 有前后层次才像一丛
        layers = [
            (rng.randint(22, 28), 0.72, TONE[4], 1.10),   # 后
            (rng.randint(24, 32), 0.88, TONE[3], 1.30),   # 中
            (rng.randint(20, 26), 1.00, TONE[2], 1.50),   # 前
        ]
        for count, hscale, c_base, wscale in layers:
            for _ in range(count):
                # 基底横向铺开，越靠边越外倾
                b = rng.uniform(4.0, 124.0)
                edge = (b - 64.0) / 64.0
                h = (rng.uniform(92, 124) - abs(edge) * rng.uniform(14, 34)) * hscale
                h = max(22.0, h)
                lean = edge * rng.uniform(24, 46) + rng.uniform(-11, 11)
                # 22% 的叶子倒伏，丛才不会像一排直立的钉子
                droop = rng.uniform(22, 54) if rng.random() < 0.22 else 0.0
                w0 = rng.uniform(0.95, 1.75) * wscale
                col = DRY if rng.random() < 0.07 else c_base
                _blade(
                    dr, mr,
                    ox + b * SS, CELL * SS - rng.uniform(0, 2) * SS,
                    h * SS, lean * SS, w0 * SS,
                    col, rng, droop * SS)

        # 根部压暗：细窄的一小撮，让草「扎」进地里，而不是浮着
        for _ in range(rng.randint(14, 20)):
            bx = ox + rng.uniform(8, 120) * SS
            rr = rng.uniform(1.6, 3.2) * SS
            dr.ellipse([bx - rr, CELL * SS - rr * 0.7, bx + rr, CELL * SS],
                       fill=TONE[5])
            mr.ellipse([bx - rr, CELL * SS - rr * 0.7, bx + rr, CELL * SS],
                       fill=255)

    rgb = rgb.resize((CELL * COLS, CELL), Image.LANCZOS)
    msk = msk.resize((CELL * COLS, CELL), Image.LANCZOS)
    out = rgb.convert("RGBA")
    out.putalpha(msk)
    return out


BUILDERS = {
    "grass_tuft": grass_tuft,
}

if __name__ == "__main__":
    out_dir = os.path.join(ROOT, "assets", "terrain")
    for name, fn in BUILDERS.items():
        img = fn()
        path = os.path.join(out_dir, name + ".png")
        img.save(path)
        print(f"{name:14s} {img.width}x{img.height} -> {path}")
