# -*- coding: utf-8 -*-
"""程序化生成地形贴图 + 法线贴图（PPU 16，1 世界单位 = 16px）

顶面 / 墙面 256×256（覆盖 16 世界单位，周期 16.0）；栏杆 32×32（周期 2.0）。

v3 —— 三代方案的取舍记录（别再走回头路）：

**v1**：均匀噪点。上屏是砂纸。
**v2**：加了结构，但每张塞 1500+ 元素，覆盖率 60%，结构被噪点淹没。
**v3** 三条修正：

1. **噪声控制「密度」而不是「颜色」**（最关键的一条）。
   v2 用低频噪声去改底色 → 必然出现一大片一大片的色块，也就是「迷彩」。
   现在底色是平的，噪声只决定「这里草密、那里草疏」「这里石子多、那里少」。
   真实的草地、土路、河滩都是这个读法：颜色均匀，密度不均。
2. **加密色阶**。palette.json 的 7 档跨度太大（相邻 ΔRGB 常 20+），
   硬切就是硬边。这里插值成 13 档，于是可以只走 ±0.5 档。
3. **靠边不靠块**。石板的立体感来自 1px 受光边 + 1px 背光边 + 深缝，
   不是来自整块面的明暗差。垄沟同理：靠「沟底深 + 垄沿亮」两条线成立。

另：石墙 / 石板用 16 与 32 随机分块，打破机械网格。
分块必须能整除 128，否则平铺出现接缝错位。

所有图案按贴图尺寸取模环绕，四边无缝平铺。

    python tools/make_terrain.py
"""
import json
import math
import os
import random

from PIL import Image, ImageDraw, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

W = H = 128


def set_size(n):
    global W, H
    W = H = n


def cnt(n):
    """按画布面积换算元素数量（基准 128²）。改贴图尺寸时不用重调每个数字。"""
    return max(1, int(round(n * W * H / 16384)))


with open(os.path.join(ROOT, "map", "palette.json"), encoding="utf-8") as f:
    _TEX = json.load(f)["textures"]


def ramp(name):
    return [tuple(int(h[i:i + 2], 16) for i in (1, 3, 5)) for h in _TEX[name]["ramp"]]


def densify(r, k=2):
    """相邻两档之间插 k-1 个中间色：7 档 → 13 档。

    没有中间色，想压低明暗差就只能退回原档，等于没做。
    """
    out = []
    for i in range(len(r) - 1):
        for j in range(k):
            t = j / k
            out.append(tuple(round(r[i][c] * (1 - t) + r[i + 1][c] * t) for c in range(3)))
    out.append(r[-1])
    return out


STONE = densify(ramp("stone"))
SOIL = densify(ramp("soil"))
GRASS = densify(ramp("grass"))
FARM = densify(ramp("farm"))
WATER = densify(ramp("water"))


# ============================================================ 环绕绘制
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
    d.point((int(x) % W, int(y) % H), fill=fill)


# ============================================================ 噪声
def vnoise(rng, n, cells, octaves=2, persist=0.5):
    """可平铺 value noise，返回 0..1。cells 越小斑块越大。"""
    total = [[0.0] * n for _ in range(n)]
    amp, norm = 1.0, 0.0
    for o in range(octaves):
        c = max(1, cells << o)
        g = [[rng.random() for _ in range(c)] for _ in range(c)]
        for y in range(n):
            fy = y / n * c
            y0 = int(fy)
            ty = fy - y0
            ty = ty * ty * (3 - 2 * ty)
            y0 %= c
            y1 = (y0 + 1) % c
            for x in range(n):
                fx = x / n * c
                x0 = int(fx)
                tx = fx - x0
                tx = tx * tx * (3 - 2 * tx)
                x0 %= c
                x1 = (x0 + 1) % c
                total[y][x] += amp * ((g[y0][x0] * (1 - tx) + g[y0][x1] * tx) * (1 - ty) +
                                      (g[y1][x0] * (1 - tx) + g[y1][x1] * tx) * ty)
        norm += amp
        amp *= persist
    return [[v / norm for v in row] for row in total]


def scatter(rng, n, dens, floor=0.35):
    """密度散布：先随机取点，再按该点噪声值决定留不留。

    噪声只影响「多不多」，不影响「什么色」，
    所以不会出现迷彩斑，只会出现「这里密一点」。
    """
    pts = []
    for _ in range(n):
        x, y = rng.randrange(W), rng.randrange(H)
        if rng.random() < floor + (1 - floor) * dens[y][x]:
            pts.append((x, y))
    return pts


def mix(a, b, t):
    """两色线性混合。石墙掺一点暖土色，才不像预制混凝土板。"""
    return tuple(round(a[i] * (1 - t) + b[i] * t) for i in range(3))


def _hash01(x, y):
    """确定性白噪声。Bayer 矩阵是规则棋盘，放大后能看出格子；
    换成哈希白噪，颗粒是不规则的，才像自然的土面/草面颗粒。"""
    n = (x * 73856093) ^ (y * 19349663)
    n = (n ^ (n >> 13)) * 1274126177
    return ((n ^ (n >> 16)) & 0xFFFF) / 65535.0


def dither_tone(img, dense, noise, lo, hi):
    """用有序抖动在 [lo, hi] 档之间过渡，代替硬切成块。

    直接按噪声硬切档 = 迷彩斑（v2 的病）。
    用抖动把过渡区打散成 1px 颗粒，远看是平滑渐变，近看是颗粒。
    """
    px = img.load()
    for y in range(H):
        for x in range(W):
            t = noise[y][x] * (hi - lo) + lo
            i = int(t)
            frac = t - i
            th = _hash01(x, y)
            idx = min(hi, i + (1 if frac > th else 0))
            px[x, y] = dense[idx]


def partition(rng, total, sizes):
    """把 total 拆成 sizes 里的若干块之和（必须能整除）。"""
    parts = []
    s = 0
    while s < total:
        rem = total - s
        ok = [v for v in sizes if v <= rem]
        v = rng.choice(ok)
        parts.append(v)
        s += v
    return parts


# ============================================================ 笔刷
def blade(d, x, y, h, lean, col, tip):
    """一根弧形草叶：逐点画保证 8 连通，顶端按 lean 弯出去。"""
    for i in range(h):
        t = i / max(1, h - 1)
        wrap_point(d, round(x + lean * t * t), y - i, col)
    wrap_point(d, round(x + lean), y - h + 1, tip)


def pebble(d, cx, cy, r, face, light, dark, shadow):
    """半埋卵石：落地影 + 石体 + 左上高光 + 右下暗边。"""
    wrap_ellipse(d, cx - r, cy - r + 1, cx + r, cy + r + 1, shadow)
    wrap_ellipse(d, cx - r, cy - r, cx + r, cy + r, face)
    if r >= 2:
        wrap_point(d, cx - r + 1, cy - r + 1, light)
        wrap_point(d, cx + r - 1, cy + r - 1, dark)


def clod(d, rng, x, y, w, h, face, top, bottom):
    """小土块：上/左受光、下/右背光，读起来是一颗凸起的块。

    只画「顶亮底暗」两条横线的话，3×2 的块就变成一条横杠，
    成片之后是培根碎 / 木屑。必须四边都压，才是块。
    """
    wrap_rect(d, x, y, x + w - 1, y + h - 1, face)
    if w <= 2 or h <= 2:
        # 2×2 的块四边一压，四个像素全是边 → 退化成棋盘格。
        # 这么小的块只点一个高光就够了。
        wrap_point(d, x, y, top)
        return
    wrap_rect(d, x, y, x + w - 1, y, top)                       # 顶受光
    wrap_rect(d, x, y, x, y + h - 1, top)                       # 左受光
    wrap_rect(d, x, y + h - 1, x + w - 1, y + h - 1, bottom)    # 底背光
    wrap_rect(d, x + w - 1, y, x + w - 1, y + h - 1, bottom)    # 右背光
    # 随机啃掉角：全是规整矩形的话，成片之后像一地方砖 / 华夫饼
    for _ in range(rng.randrange(0, 3)):
        wrap_point(d, rng.choice([x, x + w - 1]), rng.choice([y, y + h - 1]), bottom)


# ============================================================ 草地
def grass_wild():
    """草地：平坦底色 + 疏密不均的弧形草簇。

    玩家实际看到的是 342 株 3D 草面片，贴图只负责「一片有疏密的绿」。
    旧版把贴图当主视觉，又脏又花，还和 3D 草打架。
    """
    set_size(256)
    rng = random.Random(7)
    img = Image.new("RGB", (W, H), GRASS[6])
    d = ImageDraw.Draw(img)

    # 大尺度明暗用 Bayer 抖动做，不是硬切成块 —— 硬切必出迷彩。
    nz0 = vnoise(rng, W, 3, octaves=2, persist=0.5)
    dither_tone(img, GRASS, nz0, 4, 8)
    d = ImageDraw.Draw(img)

    # 草簇：密度由噪声控制（草厚的地方密）
    dens = vnoise(rng, W, 5, octaves=2, persist=0.5)
    for bx, by in scatter(rng, cnt(340), dens, floor=0.25):
        v = dens[by][bx]
        if v > 0.62:
            col, tip = GRASS[8], GRASS[9]       # 厚草：深
        elif v > 0.42:
            col, tip = GRASS[7], GRASS[5]
        else:
            col, tip = GRASS[5], GRASS[4]       # 稀草：浅，露土
        lean = rng.choice([-2, -1, -1, 0, 0, 1, 1, 2])
        for _ in range(rng.randrange(3, 7)):
            blade(d, bx + rng.randrange(-2, 3), by, rng.randrange(4, 8),
                  lean + rng.randrange(-1, 2), col, tip)

    # 土斑 4 处：只露一点点土，多了就脏
    for cx, cy in scatter(rng, 4, dens, floor=1.0):
        r = rng.randrange(2, 4)
        wrap_ellipse(d, cx - r, cy - r + 1, cx + r, cy + r, GRASS[9])
        wrap_ellipse(d, cx - r + 1, cy - r + 1, cx + r - 1, cy + r, SOIL[9])
        wrap_point(d, cx, cy - 1, SOIL[8])

    # 石子 14 颗
    for x, y in scatter(rng, cnt(14), dens, floor=0.6):
        wrap_point(d, x, y, STONE[7])
        wrap_point(d, x, y - 1, STONE[5])

    # 野花 4 朵
    for x, y in scatter(rng, 4, dens, floor=1.0):
        wrap_point(d, x, y, GRASS[1])
        wrap_point(d, x, y - 1, GRASS[2])

    return img


# ============================================================ 土路
def road_lit():
    """碎石土路：平坦压实土 + 疏密不均的半埋嵌石 + 干裂。

    v2 的车辙带是错的：高对比 + 等间距 = 木纹 / 污渍。
    真实土路是一色土，靠石子读质感。
    """
    set_size(256)
    rng = random.Random(23)
    img = Image.new("RGB", (W, H), SOIL[6])
    d = ImageDraw.Draw(img)

    # 压实带：抖动过渡，比硬切块干净
    nz0 = vnoise(rng, W, 3, octaves=2, persist=0.5)
    dither_tone(img, SOIL, nz0, 5, 7)
    d = ImageDraw.Draw(img)

    dens = vnoise(rng, W, 4, octaves=2, persist=0.5)

    # 1) 压实土块：路面的「肉」。只有石子没有土，就成了一把撒在纸上的豆子。
    for x, y in scatter(rng, cnt(420), dens, floor=0.6):
        w = rng.choice([3, 4, 4, 5, 6])
        h = rng.choice([3, 3, 4, 4])
        c = rng.choice([SOIL[5], SOIL[6], SOIL[6], SOIL[7]])
        clod(d, rng, x, y, w, h, c, SOIL[4], SOIL[8])

    # 2) 嵌石：小、暗、密，半埋在土里。亮灰石在棕土上会跳成彩色纸屑。
    for cx, cy in scatter(rng, cnt(190), dens, floor=0.2):
        r = rng.choice([1, 1, 1, 2, 2])
        face = rng.choice([SOIL[3], SOIL[4], SOIL[4], SOIL[5], STONE[9]])
        pebble(d, cx, cy, r, face, SOIL[2], SOIL[9], SOIL[9])

    # 3) 细砂：按密度撒，别铺满
    for x, y in scatter(rng, cnt(420), dens, floor=0.3):
        wrap_point(d, x, y, rng.choice([SOIL[5], SOIL[7], SOIL[6]]))

    # 4) 干裂 5 条：短折线，给踩实的土一点硬度
    for _ in range(5):
        x, y = rng.randrange(W), rng.randrange(H)
        for _ in range(rng.randrange(4, 9)):
            wrap_point(d, x, y, SOIL[8])
            x += rng.choice([-1, 0, 1])
            y += rng.choice([0, 1])

    return img


# ============================================================ 耕地
def soil_plowed():
    """耕地：以「翻起的土块」为主，垄沟只留极淡的方向感。

    上一版画的是垄沟剖面（沟底→沟壁→垄面→垄顶 6 个色阶），
    128px 里 4 条完美水平的横带 + 平铺后跨格连成直线，
    上屏就是木地板 / 瓦楞纸 —— 这是「用横条纹表示田垄」的必然结果。

    改法：底色直接取暗档当「土块之间的缝」，铺满 3~6px 的小土块，
    垄沟只画 ±0.5 档的淡带。远看是「一块翻过的土」，
    近看全是带顶光的小土块，方向感由法线贴图补。
    """
    set_size(256)
    rng = random.Random(3)
    # 底色贴近土块面色 —— 土和碎石的区别就在「缝隙大不大」。
    # 底色太暗、块又亮，每颗块都成了独立的金色小石子。
    img = Image.new("RGB", (W, H), FARM[6])
    d = ImageDraw.Draw(img)

    # 0) 干湿分区：抖动过渡，避免整片死平
    nz0 = vnoise(rng, W, 3, octaves=2, persist=0.5)
    dither_tone(img, FARM, nz0, 5, 8)
    d = ImageDraw.Draw(img)

    # 1) 淡垄沟：只差半档，给「这是犁过的田」一点方向，不构成条纹
    for y0 in range(0, H, 32):
        ph = rng.uniform(0, 6.28)
        for x in range(W):
            wob = round(1.6 * math.sin(ph + x / W * 6.28 * 2))
            for r in range(6):
                wrap_point(d, x, y0 + r + wob, FARM[7])

    # 2) 大土块 90 个：4~9px，顶光只提一档
    for _ in range(cnt(90)):
        x, y = rng.randrange(W), rng.randrange(H)
        w = rng.randrange(4, 9)
        h = rng.randrange(3, 8)
        clod(d, rng, x, y, w, h, FARM[6], FARM[4], FARM[9])

    # 3) 中土块 560 个：3~5px
    dens = vnoise(rng, W, 4, octaves=2, persist=0.5)
    for x, y in scatter(rng, cnt(760), dens, floor=0.65):
        w = rng.choice([3, 3, 4, 4, 5])
        h = rng.choice([3, 3, 3, 4])
        c = rng.choice([FARM[5], FARM[6], FARM[6], FARM[7]])
        clod(d, rng, x, y, w, h, c, FARM[4], FARM[9])

    # 4) 细土粒 1000 个：把缝填满，这是「土」而不是「碎石」的关键
    for x, y in scatter(rng, cnt(1300), dens, floor=0.55):
        wrap_point(d, x, y, rng.choice([FARM[5], FARM[6], FARM[7], FARM[8]]))

    # 5) 碎石 26 颗：少量，点缀
    for x, y in scatter(rng, cnt(26), dens, floor=0.7):
        wrap_point(d, x, y, FARM[10])
        wrap_point(d, x, y - 1, FARM[5])

    return img


# ============================================================ 河岸
def gravel_shore():
    """河岸：湿泥底 + 疏密分层的卵石。"""
    set_size(256)
    rng = random.Random(20261203)
    img = Image.new("RGB", (W, H), SOIL[8])
    d = ImageDraw.Draw(img)

    # 湿泥深浅：抖动过渡
    nz0 = vnoise(rng, W, 3, octaves=2, persist=0.5)
    dither_tone(img, SOIL, nz0, 7, 9)
    d = ImageDraw.Draw(img)

    dens = vnoise(rng, W, 4, octaves=2, persist=0.5)

    # 大石：只落在「石滩」区。石色压暗到 STONE[8] 一带，
    # 亮灰石摆在棕泥上会像撒了一把豆子。
    for cx, cy in scatter(rng, cnt(26), dens, floor=0.05):
        pebble(d, cx, cy, rng.choice([3, 3, 4]), rng.choice([STONE[8], STONE[9]]),
               STONE[6], STONE[10], SOIL[10])
    # 中石
    for cx, cy in scatter(rng, cnt(70), dens, floor=0.1):
        pebble(d, cx, cy, 2, rng.choice([STONE[8], STONE[9], STONE[7]]),
               STONE[6], STONE[10], SOIL[10])
    # 小石
    for x, y in scatter(rng, cnt(150), dens, floor=0.2):
        wrap_point(d, x, y + 1, SOIL[10])
        wrap_point(d, x, y, rng.choice([STONE[8], STONE[9]]))

    # 泥沙
    for x, y in scatter(rng, cnt(300), dens, floor=0.35):
        wrap_point(d, x, y, rng.choice([SOIL[7], SOIL[9], SOIL[8]]))

    return img


# ============================================================ 水面
def water_surface():
    """水面：底色 + 短波纹 + 碎高光。

    之前水面是 unshaded 的纯色块，一整条河就是一块蓝色塑料。
    水不吃光，只能靠贴图自己画波纹 —— 这也正是像素水面的常规做法。
    """
    set_size(256)
    rng = random.Random(77)
    # 底色压深一档：水面是全场景最亮最饱和的一块，
    # 用最亮档会像贴了一张蓝色卡纸，抢掉整片地的注意力。
    img = Image.new("RGB", (W, H), WATER[3])
    d = ImageDraw.Draw(img)

    # 不做大片深浅（会读成雾斑）。水面的层次交给波纹密度。

    # 波纹：短横向弧线，成组出现，每组 2~3 条平行
    for _ in range(cnt(90)):
        y0 = rng.randrange(H)
        x0 = rng.randrange(W)
        ln = rng.randrange(4, 20)
        amp = rng.uniform(0.4, 1.2)
        ph = rng.uniform(0, 6.28)
        for i in range(ln):
            t = i / max(1, ln - 1)
            yy = y0 + amp * math.sin(ph + t * 3.14)
            wrap_point(d, x0 + i, yy, WATER[1])
            if rng.random() < 0.45:
                wrap_point(d, x0 + i, yy + 1, WATER[4])

    # 碎高光：单像素亮点，水面反光的「眼」
    for _ in range(cnt(40)):
        x, y = rng.randrange(W), rng.randrange(H)
        wrap_point(d, x, y, WATER[1])

    return img


# ============================================================ 砌石墙
def stone_wall():
    """砌石墙：16/32 随机分块的长条石、2px 深缝、错半砖。

    纯 16px 等宽 = 砖墙，太机械。混 32px 的长石才有「砌」的感觉。
    分块宽度必须是 16 的倍数，否则 128 平铺会错位。
    """
    set_size(256)
    BH = 8
    rng = random.Random(11)
    img = Image.new("RGB", (W, H), STONE[10])
    d = ImageDraw.Draw(img)

    for row in range(H // BH):
        y0 = row * BH
        off = 0 if row % 2 == 0 else 8
        sh = 2 if rng.random() < 0.7 else 1          # 横缝偶尔 1px
        wrap_rect(d, 0, y0, W - 1, y0 + sh - 1, STONE[10])
        cols = partition(rng, W, [16, 16, 16, 32])
        x = -off
        for cw in cols:
            face = rng.choice([STONE[4], STONE[5], STONE[5], STONE[5], STONE[6], STONE[7]])
            # 三成石头掺一点暖土色：全冷灰的石头看着就是预制混凝土板
            if rng.random() < 0.35:
                face = mix(face, SOIL[8], rng.uniform(0.12, 0.34))
            sv = 2 if rng.random() < 0.75 else 1     # 竖缝偶尔 1px
            x0, y1, x1 = x + sv, y0 + BH - 1, x + cw - 1
            wrap_rect(d, x, y0, x + sv - 1, y1, STONE[10])
            wrap_rect(d, x0, y0 + sh, x1, y1, face)

            # 竖向渐变：顶亮 → 面 → 底暗。
            # 只压 1px 边的话砖面是一块死平的色板，看着像塑料扣板；
            # 走 4 行渐变，砖才有「圆弧凸起」的体积。
            wrap_rect(d, x0, y0 + sh, x1, y0 + sh, STONE[3])
            wrap_rect(d, x0, y0 + sh + 1, x1, y0 + sh + 1, STONE[4])
            wrap_rect(d, x0, y1 - 1, x1, y1 - 1, STONE[7])
            wrap_rect(d, x0, y1, x1, y1, STONE[8])
            wrap_rect(d, x0, y0 + sh, x0, y1, STONE[4])      # 左侧受光
            wrap_rect(d, x1, y0 + sh, x1, y1, STONE[7])      # 右侧背光

            # 内部斑驳：2×2 的小色块，比撒单像素更像石头的麻面
            for _ in range(rng.randrange(2, 5)):
                mx = rng.randrange(x0 + 2, max(x0 + 3, x1 - 2))
                my = rng.randrange(y0 + sh + 2, max(y0 + sh + 3, y1 - 2))
                wrap_rect(d, mx, my, mx + 1, my + 1,
                          rng.choice([STONE[4], STONE[6], STONE[7]]))

            # 缺角：每块随机啃 1~3 个角，打掉「规整矩形」
            for _ in range(rng.randrange(1, 4)):
                ax = rng.choice([x0, x1])
                ay = rng.choice([y0 + sh, y1])
                wrap_point(d, ax, ay, STONE[10])
                if rng.random() < 0.5:
                    wrap_point(d, ax + (1 if ax == x0 else -1), ay, STONE[9])
            x += cw

    # 风化 120 点
    for _ in range(cnt(120)):
        x, y = rng.randrange(W), rng.randrange(H)
        wrap_point(d, x, y, rng.choice([STONE[4], STONE[8], STONE[9]]))

    return img


# ============================================================ 石板台面
def stone_lit():
    """石板台面：16/32 随机分块、2px 缝。

    立体感全部来自「1px 受光顶边 + 1px 背光底边 + 2px 深缝」，
    板面本身几乎不变色。v2 在板面上撒了 26 个大斑，
    看起来像油渍 —— 那是把「脏」当成了「质感」。
    """
    set_size(256)
    rng = random.Random(31)
    img = Image.new("RGB", (W, H), STONE[9])
    d = ImageDraw.Draw(img)

    y = 0
    for rh in partition(rng, H, [16, 16, 16, 32]):
        cols = partition(rng, W, [16, 16, 32])
        x = -rng.choice([0, 8])
        for cw in cols:
            face = rng.choice([STONE[5]] * 5 + [STONE[4], STONE[6]])
            if rng.random() < 0.3:
                face = mix(face, SOIL[8], rng.uniform(0.10, 0.30))
            x0, y0 = x + 2, y + 2
            x1, y1 = x + cw - 1, y + rh - 1
            wrap_rect(d, x, y, x + 1, y + rh - 1, STONE[9])     # 竖缝
            wrap_rect(d, x0, y0, x1, y1, face)
            wrap_rect(d, x0, y0, x1, y0, STONE[3])              # 受光顶边
            wrap_rect(d, x0, y1, x1, y1, STONE[7])              # 背光底边
            wrap_rect(d, x0, y0, x0, y1, STONE[7])              # 左侧微暗
            if rng.random() < 0.5:                              # 角落磨损
                wrap_point(d, x0, y1, STONE[9])
                wrap_point(d, x1, y0, STONE[7])
            x += cw
        wrap_rect(d, 0, y, W - 1, y + 1, STONE[9])              # 横缝
        y += rh

    # 尘土 100 点（不做大片磨损斑，那会读成油渍）
    for _ in range(cnt(100)):
        x, y = rng.randrange(W), rng.randrange(H)
        wrap_point(d, x, y, rng.choice([STONE[4], STONE[6], STONE[5]]))

    return img


# ============================================================ 石栏
def stone_rail():
    set_size(32)
    img = Image.new("RGB", (W, H), STONE[8])
    d = ImageDraw.Draw(img)
    wrap_rect(d, 0, 5, W - 1, 10, STONE[5])
    wrap_rect(d, 0, 5, W - 1, 6, STONE[3])
    wrap_rect(d, 0, 10, W - 1, 11, STONE[10])
    for x in (2, 16):
        wrap_rect(d, x, 3, x + 3, 27, STONE[6])
        wrap_rect(d, x, 3, x, 27, STONE[4])
        wrap_rect(d, x + 3, 3, x + 3, 27, STONE[10])
        wrap_rect(d, x, 27, x + 3, 27, STONE[10])
    return img


# ============================================================ 法线
def normal_map(albedo, strength=3.0, blur=0.7):
    """亮度 → 高度 → Sobel → 切线空间法线（OpenGL 约定，G 向上）。

    必须先高斯模糊：不模糊的话每个像素的噪点都会变成一处凹凸，
    法线图本身就是砂纸，打光上去全是麻点。
    """
    g = albedo.convert("L").filter(ImageFilter.GaussianBlur(blur))
    px = g.load()
    n = g.width
    out = Image.new("RGB", (n, n))
    o = out.load()
    for y in range(n):
        for x in range(n):
            l = px[(x - 1) % n, y]
            r = px[(x + 1) % n, y]
            u = px[x, (y - 1) % n]
            dn = px[x, (y + 1) % n]
            dx = (r - l) / 255.0 * strength
            dy = (dn - u) / 255.0 * strength
            nx, ny, nz = -dx, -dy, 1.0
            ln = math.sqrt(nx * nx + ny * ny + nz * nz)
            o[x, y] = (int((nx / ln * 0.5 + 0.5) * 255),
                       int((ny / ln * 0.5 + 0.5) * 255),
                       int((nz / ln * 0.5 + 0.5) * 255))
    return out


NORMAL_STRENGTH = {
    "grass_wild": 1.0,
    "road_lit": 2.0,
    "soil_plowed": 3.2,
    "gravel_shore": 2.6,
    "stone_wall": 3.0,
    "stone_lit": 2.2,
    "stone_rail": 1.8,
    "water": 1.0,
}


BUILDERS = {
    "stone_wall": stone_wall,
    "gravel_shore": gravel_shore,
    "grass_wild": grass_wild,
    "soil_plowed": soil_plowed,
    "road_lit": road_lit,
    "stone_lit": stone_lit,
    "stone_rail": stone_rail,
    "water": water_surface,
}

if __name__ == "__main__":
    out_dir = os.path.join(ROOT, "assets", "terrain")
    os.makedirs(out_dir, exist_ok=True)
    for name, fn in BUILDERS.items():
        img = fn()
        assert img.width == img.height, f"{name} 不是正方形 {img.size}"
        img.save(os.path.join(out_dir, name + ".png"))
        normal_map(img, NORMAL_STRENGTH.get(name, 2.5)).save(
            os.path.join(out_dir, name + "_n.png"))
        colors = len(img.convert("RGB").getcolors(65536))
        print(f"{name:14s} {img.width}x{img.height}  {colors} colors  + normal")
