# -*- coding: utf-8 -*-
"""农田区域一 · 布局简图 v4
河竖穿中央(3格) / 顶部瀑布 / 四块田贴路 / 东西主路跨河 / 东入口 西出口
v4: 每块灵田中央留 2×2 阵法位（人物不可通行）
输出: map/area1_plan.png
"""
import math
import os
from PIL import Image, ImageDraw, ImageFont

W, H = 33, 18
C = 30
MX, MY = 96, 128
MAPW, MAPH = W * C, H * C
LEG_TOP = MY + MAPH + 30
LEG_H = 82
CW = MX * 2 + MAPW
CH = LEG_TOP + LEG_H + 26

CO = {
    "grass0":   (104, 156, 90),
    "grass1":   (90, 140, 80),
    "farm":     (178, 140, 78),
    "farm_d":   (152, 116, 60),
    "road":     (172, 142, 104),
    "road_d":   (138, 110, 78),
    "water":    (66, 124, 172),
    "water_d":  (42, 94, 140),
    "spring":   (94, 166, 200),
    "stone":    (132, 128, 120),
    "stone_l":  (176, 172, 164),
    "step":     (200, 182, 124),
    "step_d":   (166, 148, 96),
    "array":    (54, 44, 74),
    "array_r":  (198, 166, 94),
    "array_r2": (150, 120, 70),
}


def font(sz, bold=False):
    cands = []
    if bold:
        cands.append(r"C:/Windows/Fonts/msyhbd.ttc")
    cands += [r"C:/Windows/Fonts/msyh.ttc", r"C:/Windows/Fonts/simhei.ttf",
              r"C:/Windows/Fonts/simsun.ttc"]
    for p in cands:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, sz)
            except Exception:
                pass
    return ImageFont.load_default()


F_TITLE = font(31, True)
F_SUB = font(16)
F_LAB = font(20, True)
F_SML = font(15)
F_LEG = font(16)
F_EDGE = font(17, True)

RIVER = (15, 16, 17)          # 3 格宽
ROAD = (8, 9)
PLOTS = [(3, 2, 10, 5), (22, 2, 29, 5), (3, 10, 10, 14), (22, 10, 29, 14)]
STAIRS = [(6, 7), (7, 7), (25, 7), (26, 7)]

# 每块灵田中央 2×2 阵法位（居中，人物不可通行）
ARRAYS = []
for (a, b, c, e) in PLOTS:
    ARRAYS.append((a + (c - a + 1 - 2) // 2, b + (e - b + 1 - 2) // 2))


def is_array(x, y):
    for (ax, ay) in ARRAYS:
        if ax <= x <= ax + 1 and ay <= y <= ay + 1:
            return True
    return False


def classify(x, y):
    if x in RIVER:
        return "source" if y <= 1 else "river"
    if y in ROAD:
        return "road"
    if (x, y) in STAIRS:
        return "step"
    for (a, b, c, e) in PLOTS:
        if a <= x <= c and b <= y <= e:
            return "array" if is_array(x, y) else "farm"
    return "grass1" if y <= 7 else "grass0"


GRID = [[classify(x, y) for x in range(W)] for y in range(H)]

img = Image.new("RGBA", (CW, CH), (24, 26, 30, 255))
d = ImageDraw.Draw(img)


def px(x, y):
    return MX + x * C, MY + y * C


def cell_rect(x, y):
    x0, y0 = px(x, y)
    return [x0, y0, x0 + C - 1, y0 + C - 1]


# ---------------- 底色 ----------------
for y in range(H):
    for x in range(W):
        s = GRID[y][x]
        c = {"river": CO["water"], "source": CO["spring"], "road": CO["road"],
             "step": CO["step"], "farm": CO["farm"], "array": CO["farm"]}.get(s, CO.get(s, CO["grass0"]))
        d.rectangle(cell_rect(x, y), fill=c)

# ---------------- 灵田垄线 + 田块边框 ----------------
for y in range(H):
    for x in range(W):
        if GRID[y][x] != "farm":
            continue
        x0, y0 = px(x, y)
        for k in (8, 15, 22):
            d.line([(x0, y0 + k), (x0 + C - 1, y0 + k)], fill=CO["farm_d"])

# ---------------- 石灯柱（占 2×2，内嵌阵法，人物不可通行）----------------
def octagon(cx, cy, r, rot=22.5):
    return [(cx + r * math.cos(math.radians(rot + 45 * i)),
             cy + r * math.sin(math.radians(rot + 45 * i))) for i in range(8)]


STONE_BASE = (150, 146, 136)
STONE_EDGE = (78, 74, 68)
TILE_DARK = (68, 78, 82)
TILE_LIT = (108, 120, 124)
GLOW_OUT = (128, 92, 46)
GLOW_MID = (238, 184, 96)
GLOW_CORE = (255, 242, 202)

for (ax, ay) in ARRAYS:
    cx = MX + ax * C + C          # 2 格中心
    cy = MY + ay * C + C

    # 落地阴影（同形八角，右下偏移，被基座压住只露月牙）
    d.polygon(octagon(cx + 3, cy + 4, 28), fill=(140, 104, 56))

    # 八角石基座（俯视，平边朝正方向）
    d.polygon(octagon(cx, cy, 28), fill=STONE_BASE, outline=STONE_EDGE)
    d.polygon(octagon(cx, cy, 25), outline=(112, 108, 100))

    # 八角瓦顶灯盖 + 八条瓦脊
    d.polygon(octagon(cx, cy, 21), fill=TILE_DARK, outline=TILE_LIT)
    for i in range(8):
        a = math.radians(22.5 + 45 * i)
        d.line([(cx + 11 * math.cos(a), cy + 11 * math.sin(a)),
                (cx + 20 * math.cos(a), cy + 20 * math.sin(a))],
               fill=(126, 140, 144), width=1)

    # 顶部镂空：内嵌阵法，光从灯室透出
    d.ellipse([cx - 11, cy - 11, cx + 11, cy + 11], fill=(120, 114, 104), outline=(86, 82, 74))
    d.ellipse([cx - 9, cy - 9, cx + 9, cy + 9], fill=GLOW_OUT)
    d.ellipse([cx - 7, cy - 7, cx + 7, cy + 7], fill=GLOW_MID)
    d.ellipse([cx - 3, cy - 3, cx + 3, cy + 3], fill=GLOW_CORE)
    rr = 5.5
    d.polygon([(cx, cy - rr), (cx + rr, cy), (cx, cy + rr), (cx - rr, cy)],
              outline=(150, 96, 38))

    # 四角柱脚
    for i in range(4):
        a = math.radians(45 + 90 * i)
        bx = cx + 24 * math.cos(a)
        by = cy + 24 * math.sin(a)
        d.rectangle([bx - 3, by - 3, bx + 3, by + 3], fill=(104, 100, 92), outline=STONE_EDGE)

for (x0, y0, x1, y1) in PLOTS:
    a = px(x0, y0)
    b = px(x1 + 1, y1 + 1)
    d.rectangle([a[0], a[1], b[0] - 1, b[1] - 1], outline=CO["farm_d"], width=2)

# ---------------- 水面波纹 ----------------
for y in range(H):
    for x in range(W):
        if GRID[y][x] not in ("river", "source"):
            continue
        x0, y0 = px(x, y)
        for k in (9, 20):
            d.line([(x0 + 5, y0 + k), (x0 + 14, y0 + k)], fill=CO["water_d"])

# ---------------- 主路中线 ----------------
for y in ROAD:
    d.line([(MX, MY + y * C + C // 2), (MX + MAPW, MY + y * C + C // 2)],
           fill=CO["road_d"], width=2)

# ---------------- 石阶 ----------------
for (sx, sy) in STAIRS:
    x0, y0 = px(sx, sy)
    for k in (9, 18):
        d.line([(x0 + 2, y0 + k), (x0 + C - 3, y0 + k)], fill=CO["step_d"], width=2)

# ---------------- 梯田石壁 ----------------
def hwall(yb, gaps):
    segs = [(0, W)]
    for g0, g1 in gaps:
        ns = []
        for a, b in segs:
            if g1 < a or g0 > b:
                ns.append((a, b))
                continue
            if a < g0:
                ns.append((a, g0))
            if b > g1:
                ns.append((g1 + 1, b))
        segs = ns
    for a, b in segs:
        x0, x1 = MX + a * C, MX + b * C
        d.rectangle([x0, yb - 5, x1, yb + 4], fill=CO["stone"])
        d.rectangle([x0, yb - 5, x1, yb - 1], fill=CO["stone_l"])
        for xx in range(int(x0) + 6, int(x1), 12):
            d.line([(xx, yb - 4), (xx, yb + 3)], fill=(110, 106, 98))


hwall(MY + 8 * C, [(6, 7), (25, 26), (15, 17)])

# 河道切开的峡谷侧壁（高台 -> 河面）
for bx in (15, 18):
    x0 = MX + bx * C
    d.rectangle([x0 - 5, MY + 2 * C, x0 + 4, MY + 8 * C], fill=CO["stone"])
    d.line([(x0 - 5, MY + 2 * C), (x0 - 5, MY + 8 * C)], fill=CO["stone_l"], width=2)
    for yy in range(MY + 2 * C + 6, MY + 8 * C, 12):
        d.line([(x0 - 4, yy), (x0 + 3, yy)], fill=(110, 106, 98))

# ---------------- 瀑布 ----------------
fx0 = MX + 15 * C
fx1 = MX + 18 * C
fy = MY + 2 * C
d.rectangle([fx0 + 5, fy - 16, fx1 - 5, fy + 11], fill=CO["spring"])
for i in range(5):
    xx = fx0 + 13 + i * (fx1 - fx0 - 26) // 4
    d.line([(xx, fy - 15), (xx, fy + 10)], fill=(236, 249, 253), width=3)
d.line([(fx0 + 5, fy + 11), (fx1 - 5, fy + 11)], fill=(246, 253, 255), width=2)
for dx in (-16, -8, 0, 8, 16):
    d.ellipse([fx0 + 45 + dx - 3, fy + 15, fx0 + 45 + dx + 3, fy + 21],
              fill=(242, 251, 255))

# ---------------- 石桥 ----------------
bx0, by0 = px(15, 8)
d.rectangle([bx0, by0, bx0 + 3 * C - 1, by0 + 2 * C - 1], fill=CO["stone_l"])
d.rectangle([bx0, by0, bx0 + 3 * C - 1, by0 + 2 * C - 1], outline=(104, 100, 94), width=2)
for yy in range(by0 + 8, by0 + 2 * C, 10):
    d.line([(bx0 + 3, yy), (bx0 + 3 * C - 4, yy)], fill=(146, 142, 134), width=2)

# ---------------- 网格 ----------------
ov = Image.new("RGBA", (CW, CH), (0, 0, 0, 0))
od = ImageDraw.Draw(ov)
for x in range(W + 1):
    od.line([(MX + x * C, MY), (MX + x * C, MY + MAPH)], fill=(0, 0, 0, 24))
for y in range(H + 1):
    od.line([(MX, MY + y * C), (MX + MAPW, MY + y * C)], fill=(0, 0, 0, 24))
img.alpha_composite(ov)
d = ImageDraw.Draw(img)
d.rectangle([MX - 2, MY - 2, MX + MAPW + 1, MY + MAPH + 1], outline=(74, 78, 86), width=2)


# ---------------- 文字 ----------------
def txt(xy, s, f, fill=(255, 255, 255), oc=(22, 26, 22), ow=2, anchor="mm"):
    x, y = xy
    for dx in range(-ow, ow + 1):
        for dy in range(-ow, ow + 1):
            if dx * dx + dy * dy <= ow * ow + 1:
                d.text((x + dx, y + dy), s, font=f, fill=oc, anchor=anchor)
    d.text((x, y), s, font=f, fill=fill, anchor=anchor)


def leader(p0, p1, col=(250, 250, 240)):
    d.line([p0, p1], fill=(20, 24, 20), width=3)
    d.line([p0, p1], fill=col, width=1)


d.text((MX, 44), "百业宗 · 农田区域一　布局简图", font=F_TITLE, fill=(240, 236, 220), anchor="lm")
d.text((MX, 78), "33 × 18 格　|　1 格 = 1 世界单位　|　可种 128 格　|　色块示意，非最终美术", font=F_SUB,
       fill=(150, 154, 160), anchor="lm")
d.text((MX, 103), "每块灵田中央 2×2（共 16 格）立石灯柱、内嵌阵法，禁行且不计入可种面积", font=F_SUB,
       fill=(196, 168, 112), anchor="lm")

# 北向
nx, ny = MX + 22, MY + 26
d.polygon([(nx, ny - 15), (nx - 7, ny + 5), (nx, ny - 1), (nx + 7, ny + 5)], fill=(236, 232, 214))
txt((nx, ny + 18), "北", F_SML, fill=(236, 232, 214), ow=2)

# 瀑布
leader((MX + 17.7 * C, MY + 1.95 * C), (MX + 18.6 * C, MY + 1.45 * C))
txt((MX + 18.8 * C, MY + 1.45 * C), "瀑布", F_LAB, anchor="lm")
txt((MX + 16 * C, MY + 0.55 * C), "上游", F_SML)

# 四块田（标签放田块左上角，避开中央阵法）
for (a, b, c, e), name, sub in [
    ((3, 2, 10, 5), "灵田一", "西北"),
    ((22, 2, 29, 5), "灵田二", "东北"),
    ((3, 10, 10, 14), "灵田三", "西南"),
    ((22, 10, 29, 14), "灵田四", "东南"),
]:
    txt((MX + (a + 0.2) * C, MY + (b + 0.5) * C), name, F_LAB, anchor="lm")
    txt((MX + (a + 0.2) * C, MY + (b + 1.45) * C), sub, F_SML, anchor="lm")

# 河
txt((MX + 16 * C, MY + 12.6 * C), "河", F_LAB)
txt((MX + 16 * C, MY + 16.6 * C), "下游", F_SML)

# 石阶
leader((MX + 6.4 * C, MY + 7.45 * C), (MX + 4.4 * C, MY + 7.45 * C))
txt((MX + 4.2 * C, MY + 7.45 * C), "石阶", F_SML, anchor="rm")
leader((MX + 26.6 * C, MY + 7.45 * C), (MX + 28.8 * C, MY + 7.45 * C))
txt((MX + 29.0 * C, MY + 7.45 * C), "石阶", F_SML, anchor="lm")

# 石灯柱标注
leader((MX + 8 * C, MY + 4.2 * C), (MX + 10.3 * C, MY + 4.55 * C))
txt((MX + 10.5 * C, MY + 4.15 * C), "石灯柱 2×2", F_SML, anchor="lm")
txt((MX + 10.5 * C, MY + 4.62 * C), "内嵌阵法·禁行", F_SML, anchor="lm")

# 桥
leader((MX + 17.5 * C, MY + 8.2 * C), (MX + 19.2 * C, MY + 7.45 * C))
txt((MX + 19.4 * C, MY + 7.45 * C), "石桥", F_SML, anchor="lm")

# 入口 / 出口
roadY = MY + 9 * C
d.line([(MX + MAPW + 46, roadY), (MX + MAPW + 8, roadY)], fill=(240, 220, 150), width=3)
d.polygon([(MX + MAPW + 4, roadY), (MX + MAPW + 16, roadY - 7), (MX + MAPW + 16, roadY + 7)],
          fill=(240, 220, 150))
d.text((MX + MAPW + 8, roadY - 26), "入口", font=F_EDGE, fill=(240, 220, 150), anchor="lm")

d.line([(MX - 46, roadY), (MX - 8, roadY)], fill=(240, 220, 150), width=3)
d.polygon([(MX - 4, roadY), (MX - 16, roadY - 7), (MX - 16, roadY + 7)], fill=(240, 220, 150))
d.text((MX - 8, roadY - 26), "出口", font=F_EDGE, fill=(240, 220, 150), anchor="rm")

# ---------------- 图例 ----------------
items = [
    ("灵田（可种）", CO["farm"]),
    ("石灯柱（禁行）", (150, 146, 136)),
    ("土路（主路）", CO["road"]),
    ("石阶", CO["step"]),
    ("河 / 上游", CO["water"]),
    ("瀑布", CO["spring"]),
    ("石桥", CO["stone_l"]),
    ("梯田石壁", CO["stone"]),
    ("高台草地", CO["grass1"]),
    ("低地草地", CO["grass0"]),
]
d.line([(MX, LEG_TOP - 12), (MX + MAPW, LEG_TOP - 12)], fill=(60, 64, 72), width=1)
colw = MAPW // 5
for i, (name, col) in enumerate(items):
    r, c = divmod(i, 5)
    x = MX + c * colw
    y = LEG_TOP + 8 + r * 32
    d.rectangle([x, y + 3, x + 24, y + 17], fill=col, outline=(90, 94, 100))
    if name.startswith("石灯"):
        d.ellipse([x + 9, y + 7, x + 15, y + 13], fill=GLOW_MID)
        d.ellipse([x + 11, y + 9, x + 13, y + 11], fill=GLOW_CORE)
    d.text((x + 32, y + 10), name, font=F_LEG, fill=(206, 204, 196), anchor="lm")

out = r"D:/code/godot/IndustryOfXiuXian/map/area1_plan.png"
os.makedirs(os.path.dirname(out), exist_ok=True)
img.convert("RGB").save(out)
print("saved", out, img.size)
