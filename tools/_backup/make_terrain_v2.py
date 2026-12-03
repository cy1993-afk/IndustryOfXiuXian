# -*- coding: utf-8 -*-
"""程序化生成地形贴图（PPU 16，1 世界单位 = 16px）

顶面 / 墙面 128×128（覆盖 8 世界单位，周期 8.0）；栏杆 32×32（周期 2.0）。
只用 map/palette.json 的 textures 色，保证 AIPixel 量化 expand_palette=false 时 0 变化。

v2 重写的原因 —— 旧版三张地面贴图是「均匀噪点」，上屏就是一张砂纸：

1. **结构优先于噪点**。草地要有成簇草叶 / 土斑 / 石子，土路要有拼铺石块，
   田地要有分段垄沟。纯噪点没有可辨识的形状，眼睛就读成「一片色」。
2. **明暗要有大尺度分布**。先用有机斑块铺出「草皮团 / 湿土斑 / 磨损带」，
   再叠高频细节。全是高频噪点，视觉上就是一片灰。
3. **周期 8 格而不是 4 格**。像素密度不变（仍 16px/格），重复感减半。

所有图案按贴图尺寸取模环绕，保证四边可无缝平铺。

    python tools/make_terrain.py
"""
import json
import os
import random

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

W = H = 128         # 当前绘制画布尺寸，set_size() 改


def set_size(n):
    global W, H
    W = H = n


with open(os.path.join(ROOT, "map", "palette.json"), encoding="utf-8") as f:
    _TEX = json.load(f)["textures"]


def ramp(name):
    return [tuple(int(h[i:i + 2], 16) for i in (1, 3, 5)) for h in _TEX[name]["ramp"]]


STONE = ramp("stone")   # 0 最亮 … 6 最暗
SOIL = ramp("soil")
GRASS = ramp("grass")
FARM = ramp("farm")
WATER = ramp("water")


# ---------- 环绕绘制 ----------
def wrap_rect(d, x0, y0, x1, y1, fill):
    for dx in (-W, 0, W):
        for dy in (-H, 0, H):
            d.rectangle([x0 + dx, y0 + dy, x1 + dx, y1 + dy], fill=fill)


def wrap_line(d, pts, fill, width=1):
    for dx in (-W, 0, W):
        for dy in (-H, 0, H):
            d.line([(x + dx, y + dy) for x, y in pts], fill=fill, width=width)


def wrap_ellipse(d, x0, y0, x1, y1, fill):
    for dx in (-W, 0, W):
        for dy in (-H, 0, H):
            d.ellipse([x0 + dx, y0 + dy, x1 + dx, y1 + dy], fill=fill)


def wrap_point(d, x, y, fill):
    d.point((x % W, y % H), fill=fill)


def blob(d, rng, cx, cy, r, fill, lobes=(3, 6)):
    """有机形状：几个椭圆叠在一起，边缘不规则，比单个圆更像自然斑块。"""
    for _ in range(rng.randrange(lobes[0], lobes[1] + 1)):
        ox = rng.randrange(-r // 2, r // 2 + 1)
        oy = rng.randrange(-r // 2, r // 2 + 1)
        rr = rng.randrange(max(2, r // 2), r + 1)
        wrap_ellipse(d, cx + ox - rr, cy + oy - rr, cx + ox + rr, cy + oy + rr, fill)


# ---------- 野草（128）----------
def grass_wild():
    """草地：有机草皮团（大尺度明暗） + 成簇草叶 + 土斑 + 石子 + 零星野花。

    旧版只有「底色 + 均匀噪点 + 稀疏竖线」，所以看着像地毯。
    关键是第 1 步的斑块：它给了眼睛「这里草深、那里草浅」的落点。
    """
    set_size(128)
    rng = random.Random(7)
    img = Image.new("RGB", (W, H), GRASS[3])
    d = ImageDraw.Draw(img)

    # 1) 草皮团：小半径、低数量。斑块一大就成了霉斑，宁少勿多。
    for _ in range(34):
        cx, cy = rng.randrange(W), rng.randrange(H)
        blob(d, rng, cx, cy, rng.randrange(4, 10), GRASS[4])
    for _ in range(24):
        cx, cy = rng.randrange(W), rng.randrange(H)
        blob(d, rng, cx, cy, rng.randrange(4, 9), GRASS[2])

    # 2) 高频噪点：只用来打散斑块边缘
    for _ in range(1700):
        x, y = rng.randrange(W), rng.randrange(H)
        wrap_point(d, x, y, rng.choice([GRASS[4], GRASS[2], GRASS[3], GRASS[3]]))

    # 3) 草簇：亮草 / 暗草各一半，叶尖只提一档。
    #    旧版叶尖用最亮的 [0]，成片白点像下雨。
    for _ in range(165):
        x, y = rng.randrange(W), rng.randrange(H)
        dark = rng.random() < 0.5
        base = GRASS[4] if dark else GRASS[2]
        tip = GRASS[3] if dark else GRASS[2]
        for _ in range(rng.choice([2, 2, 3, 3, 4])):
            bx = x + rng.randrange(-2, 3)
            hh = rng.choice([2, 2, 3, 3, 4])
            wrap_line(d, [(bx, y), (bx, y - hh)], base)
            wrap_point(d, bx, y - hh, tip)

    # 4) 土斑：只留几处小破口，大片棕色会显得脏
    for _ in range(6):
        cx, cy = rng.randrange(W), rng.randrange(H)
        blob(d, rng, cx, cy, rng.randrange(2, 4), GRASS[5], lobes=(2, 3))

    # 5) 小石子：亮顶 + 暗底
    for _ in range(26):
        x, y = rng.randrange(W), rng.randrange(H)
        wrap_point(d, x, y, STONE[3])
        wrap_point(d, x, y - 1, STONE[2])

    # 6) 野花：极少量高光点
    for _ in range(9):
        x, y = rng.randrange(W), rng.randrange(H)
        wrap_point(d, x, y, GRASS[1])
        wrap_point(d, x, y - 1, GRASS[1])
    return img


# ---------- 拼铺石面（土路 / 石板）----------
def paved(rng, base, face_lo, face_hi, seam, cell=8, top=None, bottom=None,
          chipped=0.0, worn=0, worn_color=None):
    """抖动网格拼铺：每格一块 5~7px 的不规则石，块间留缝。

    这是「土路」和「石板地」共用的骨架。旧版土路是纯噪点，
    完全没有「一块块石头」的读法，所以看着像沙子。
    """
    img = Image.new("RGB", (W, H), seam)
    d = ImageDraw.Draw(img)
    faces = [face_lo, base, base, face_hi]
    for gy in range(0, H, cell):
        for gx in range(0, W, cell):
            bw = rng.randrange(cell - 3, cell)          # 5~7
            bh = rng.randrange(cell - 4, cell)          # 4~7
            ox = rng.randrange(-1, cell - bw + 2)
            oy = rng.randrange(-1, cell - bh + 2)
            x0, y0 = gx + ox, gy + oy
            x1, y1 = x0 + bw - 1, y0 + bh - 1
            c = rng.choice(faces)
            wrap_rect(d, x0, y0, x1, y1, c)
            if top:
                wrap_rect(d, x0, y0, x1, y0, top)       # 受光顶边
            if bottom:
                wrap_rect(d, x0, y1, x1, y1, bottom)    # 背光底边
            if rng.random() < chipped:                  # 缺角，打散规整感
                wrap_point(d, x0, y1, seam)
                wrap_point(d, x1, y0, seam)
    # 磨损：局部提亮的踩踏带
    for _ in range(worn):
        cx, cy = rng.randrange(W), rng.randrange(H)
        blob(d, rng, cx, cy, rng.randrange(2, 5), worn_color or face_hi, lobes=(2, 3))
    return img, d


def road_lit():
    """受光的碎石土路（高台顶面 / 桥面 / 台阶都用它）。"""
    set_size(128)
    rng = random.Random(23)
    img, d = paved(rng, base=SOIL[3], face_lo=SOIL[3], face_hi=SOIL[2],
                   seam=SOIL[4], cell=8, top=None, bottom=SOIL[4],
                   chipped=0.22, worn=8, worn_color=SOIL[2])
    # 细砂：让石缝里不空
    for _ in range(520):
        x, y = rng.randrange(W), rng.randrange(H)
        wrap_point(d, x, y, rng.choice([SOIL[3], SOIL[2], SOIL[2]]))
    return img


def road_dirt():
    """踩实的深色土路（低地用，暂时未接进 TEX 表）。"""
    set_size(128)
    rng = random.Random(19)
    img, d = paved(rng, base=SOIL[3], face_lo=SOIL[4], face_hi=SOIL[3],
                   seam=SOIL[5], cell=9, top=SOIL[3], bottom=SOIL[5],
                   chipped=0.26, worn=8, worn_color=SOIL[2])
    for _ in range(700):
        x, y = rng.randrange(W), rng.randrange(H)
        wrap_point(d, x, y, rng.choice([SOIL[2], SOIL[4], SOIL[3]]))
    return img


# ---------- 耕地（128）----------
def soil_plowed():
    """耕地：分段垄沟 + 土块 + 碎石。

    垄沟必须**分段**（每段 18~46px，段间留缺口）。画满整行平铺后就是木地板。
    土块最后压上去，顺便把沟沿咬得参差不齐。
    """
    set_size(128)
    rng = random.Random(3)
    img = Image.new("RGB", (W, H), FARM[3])
    d = ImageDraw.Draw(img)

    # 1) 大尺度湿土斑
    for _ in range(14):
        cx, cy = rng.randrange(W), rng.randrange(H)
        blob(d, rng, cx, cy, rng.randrange(5, 11), FARM[4])

    # 2) 土块：先铺底，后面垄沟压上来
    for _ in range(620):
        x, y = rng.randrange(W), rng.randrange(H)
        w = rng.choice([2, 3, 3, 4])
        h = rng.choice([2, 2, 3])
        c = rng.choice([FARM[2], FARM[4], FARM[1], FARM[3]])
        wrap_rect(d, x, y, x + w - 1, y + h - 1, c)
        wrap_point(d, x, y, FARM[1])
        wrap_point(d, x + w - 1, y + h - 1, FARM[5])

    # 3) 分段垄沟：周期 16px（1 格 1 垄），每段 18~46px，段间留缺口。
    #    画满整行平铺后就是木地板；分段 + 缺口才有「犁过」的读法。
    for y0 in range(0, H, 16):
        x = rng.randrange(0, 24)
        while x < W:
            seg = rng.randrange(18, 47)
            wrap_rect(d, x, y0 + 11, x + seg, y0 + 11, FARM[2])   # 沟沿受光
            wrap_rect(d, x, y0 + 12, x + seg, y0 + 13, FARM[4])   # 沟底（两像素，不压最深档）
            x += seg + rng.randrange(6, 17)

    # 4) 少量土块再压一遍，把沟沿咬得参差
    for _ in range(180):
        x, y = rng.randrange(W), rng.randrange(H)
        w = rng.choice([2, 3])
        c = rng.choice([FARM[2], FARM[3]])
        wrap_rect(d, x, y, x + w - 1, y + 1, c)

    # 5) 碎石：用暗石，亮石在深棕上会跳成白点
    for _ in range(46):
        x, y = rng.randrange(W), rng.randrange(H)
        wrap_point(d, x, y, FARM[5])
        wrap_point(d, x, y - 1, FARM[1])
    return img


# ---------- 河岸卵石（128）----------
def gravel_shore():
    """河岸：湿泥底 + 大小分层的卵石。

    旧版卵石又大又密（85 颗 r≤3 挤在 64×64 里），看着像泡泡堆。
    这次分三档尺寸、留出泥地，卵石按「亮顶 + 体 + 暗底」三像素画。
    """
    set_size(128)
    rng = random.Random(20261203)
    img = Image.new("RGB", (W, H), SOIL[4])
    d = ImageDraw.Draw(img)

    # 1) 湿泥斑
    for _ in range(16):
        cx, cy = rng.randrange(W), rng.randrange(H)
        blob(d, rng, cx, cy, rng.randrange(4, 8), SOIL[5])
    for _ in range(1400):
        x, y = rng.randrange(W), rng.randrange(H)
        wrap_point(d, x, y, rng.choice([SOIL[3], SOIL[5], SOIL[3]]))

    def pebble(cx, cy, r, face):
        wrap_rect(d, cx - r, cy + r, cx + r, cy + r, SOIL[5])                       # 落地影（只压底边）
        wrap_ellipse(d, cx - r, cy - r, cx + r, cy + r, face)
        wrap_point(d, cx - r + 1, cy - r + 1, STONE[1])                            # 高光
        wrap_point(d, cx, cy + r, STONE[4])                                        # 暗底

    # 2) 大石 18 颗
    for _ in range(18):
        cx, cy = rng.randrange(W), rng.randrange(H)
        pebble(cx, cy, rng.choice([2, 3]), rng.choice([STONE[2], STONE[3]]))
    # 3) 中石 46 颗
    for _ in range(46):
        cx, cy = rng.randrange(W), rng.randrange(H)
        pebble(cx, cy, rng.choice([1, 2]), rng.choice([STONE[2], STONE[3], STONE[4]]))
    # 4) 小石 90 颗
    for _ in range(90):
        x, y = rng.randrange(W), rng.randrange(H)
        wrap_point(d, x, y, rng.choice([STONE[3], STONE[2]]))
    return img


# ---------- 砌石墙（128）----------
def stone_wall():
    """砌石墙面：砖 8×4、缝 1px、错半砖。每块砖明度有微差，边缘有缺角。"""
    set_size(128)
    BW, BH = 8, 4
    rng = random.Random(11)
    img = Image.new("RGB", (W, H), STONE[5])
    d = ImageDraw.Draw(img)
    for row in range(H // BH):
        y0 = row * BH
        off = 0 if row % 2 == 0 else BW // 2
        wrap_rect(d, 0, y0, W - 1, y0, STONE[5])                       # 横缝
        x = -off
        while x < W + BW:
            face = rng.choice([STONE[3]] * 9 + [STONE[2], STONE[4]])
            wrap_rect(d, x, y0, x, y0 + BH - 1, STONE[5])              # 竖缝
            wrap_rect(d, x + 1, y0 + 1, x + BW - 1, y0 + BH - 2, face)
            wrap_rect(d, x + 1, y0 + 1, x + BW - 1, y0 + 1, STONE[2])        # 受光顶边
            wrap_rect(d, x + 1, y0 + BH - 2, x + BW - 1, y0 + BH - 2, STONE[4])  # 背光底边
            if rng.random() < 0.12:                                    # 缺角
                wrap_point(d, x + 1, y0 + BH - 2, STONE[5])
            x += BW
    # 横缝打断：几块石头跨过缝，免得整行连成一条直线
    for _ in range(70):
        x = rng.randrange(W)
        y = rng.randrange(0, H // BH) * BH
        wrap_rect(d, x, y, x + rng.randrange(1, 4), y, STONE[3])
    # 风化散点
    for _ in range(240):
        x, y = rng.randrange(W), rng.randrange(H)
        wrap_point(d, x, y, rng.choice([STONE[2], STONE[4], STONE[5]]))
    # 水渍：底部一带压暗，模拟墙脚潮湿
    for _ in range(16):
        cx = rng.randrange(W)
        cy = rng.randrange(0, H)
        blob(d, rng, cx, cy, rng.randrange(3, 7), STONE[5], lobes=(2, 3))
    return img


# ---------- 石板台面（128）----------
def stone_lit():
    """石板台面：16px 石板（1 格 1 块）、错半板、每块明度微差。"""
    set_size(128)
    rng = random.Random(31)
    img = Image.new("RGB", (W, H), STONE[2])
    d = ImageDraw.Draw(img)
    T = 16
    for row in range(H // T):
        y0 = row * T
        off = 0 if row % 2 == 0 else T // 2
        wrap_rect(d, 0, y0, W - 1, y0, STONE[4])
        x = -off
        while x < W + T:
            face = STONE[2]
            wrap_rect(d, x, y0, x, y0 + T - 1, STONE[4])
            wrap_rect(d, x + 1, y0 + 1, x + T - 1, y0 + T - 1, face)
            wrap_rect(d, x + 1, y0 + 1, x + T - 1, y0 + 1, STONE[1])       # 顶边受光
            wrap_rect(d, x + 1, y0 + T - 1, x + T - 1, y0 + T - 1, STONE[3])  # 底边背光
            if rng.random() < 0.5:                                          # 角落磨损
                wrap_point(d, x + 1, y0 + T - 1, STONE[4])
                wrap_point(d, x + T - 1, y0 + 1, STONE[3])
            x += T
    for _ in range(420):
        x, y = rng.randrange(W), rng.randrange(H)
        wrap_point(d, x, y, rng.choice([STONE[3], STONE[1], STONE[2]]))
    return img


# ---------- 石栏（32，单独周期）----------
def stone_rail():
    """石栏：横向扶手 + 立柱。32×32 覆盖 2 单位，每格采样 16×9px。"""
    set_size(32)
    img = Image.new("RGB", (W, H), STONE[4])
    d = ImageDraw.Draw(img)
    wrap_rect(d, 0, 6, W - 1, 11, STONE[2])
    wrap_rect(d, 0, 6, W - 1, 7, STONE[1])
    wrap_rect(d, 0, 11, W - 1, 11, STONE[4])
    for x in (2, 16):
        wrap_rect(d, x, 4, x + 3, 27, STONE[3])
        wrap_rect(d, x, 4, x, 27, STONE[1])
        wrap_rect(d, x + 3, 4, x + 3, 27, STONE[5])
    return img


BUILDERS = {
    "stone_wall": stone_wall,
    "gravel_shore": gravel_shore,
    "grass_wild": grass_wild,
    "soil_plowed": soil_plowed,
    "road_dirt": road_dirt,
    "road_lit": road_lit,
    "stone_lit": stone_lit,
    "stone_rail": stone_rail,
}

if __name__ == "__main__":
    out_dir = os.path.join(ROOT, "assets", "terrain")
    for name, fn in BUILDERS.items():
        img = fn()
        assert img.width == img.height, f"{name} 不是正方形 {img.size}"
        path = os.path.join(out_dir, name + ".png")
        img.save(path)
        colors = len(img.convert("RGB").getcolors(65536))
        print(f"{name:14s} {img.width}x{img.height}  {colors} colors -> {path}")
