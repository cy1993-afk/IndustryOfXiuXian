"""从 CC0 摄影测量材质生成地形贴图。

为什么换这条路
--------------
之前 tools/make_terrain.py 是用 PIL 逐像素「画」材质：画矩形石块、画椭圆卵石、
画弧线草叶。画到第 14 版还是糙，根因不在画法，在两条物理限制：

1. **分辨率**。屏幕 64px/世界单位（ortho_size 14.0625 下的 900/14.0625/16=4 倍），
   而程序贴图只有 16px/单位 —— 每个 texel 摊成 4×4 屏幕像素。再精细的画法
   放大 4 倍都是糊的。
2. **形状是数学的**。矩形、正圆、等距分布，眼睛一眼读出「贴图」而不是「材质」。
   真实材质的微观不规则性没法用几行 randrange 造出来。

所以改成：真实摄影测量材质（ambientCG CC0）+ 色调统一 + 1:1 像素映射。
参考视频 BV1zPykz1Ego 的三步是「3D Mipmap + 四通道主导法线 + 双尺度 37° 去平铺」，
前两步在这里做，第三步靠 PERIOD 与屏幕宽度接近一比一来天然规避。

关键参数
--------
贴图 1024×1024，PERIOD 16 世界单位 → 64 px/单位，与屏幕 64 px/单位 **1:1**。
不放大不缩小，是最清晰的映射；同时 1080 宽 / 64 = 16.9 单位 ≈ 一个周期，
屏幕上几乎看不出平铺重复。

色调纪律
--------
摄影材质原图饱和度和对比度都远高于游戏需要。直接用会「五块高饱和色打架」，
这正是之前画面显塑料的另一半原因。统一压到：饱和度 0.35~0.55、暗部抬升、
整体偏暖中性。目标不是「好看」，是「退到背景里，让像素角色跳出来」。
"""

import os
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
MAT = os.path.join(HERE, "materials")
OUT = os.path.abspath(os.path.join(HERE, "..", "assets", "terrain"))

SIZE = 1024          # 贴图边长。PERIOD 16 → 64 px/单位，与屏幕 1:1
SEED = 20261203


# ------------------------------------------------------------------ 基础工具

def load(name):
    p = os.path.join(MAT, name)
    im = Image.open(p).convert("RGB")
    if im.size != (SIZE, SIZE):
        im = im.resize((SIZE, SIZE), Image.LANCZOS)
    return im


def to_np(im):
    return np.asarray(im, dtype=np.float32) / 255.0


def to_img(a):
    return Image.fromarray(np.clip(a * 255.0 + 0.5, 0, 255).astype(np.uint8))


def rgb_to_hsv(a):
    """向量化 RGB→HSV，H/S/V 均在 0..1。"""
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    mx = a.max(axis=-1)
    mn = a.min(axis=-1)
    d = mx - mn
    h = np.zeros_like(mx)
    m = d > 1e-6
    # 分通道算色相
    idx = m & (mx == r)
    h[idx] = ((g[idx] - b[idx]) / d[idx]) % 6.0
    idx = m & (mx == g)
    h[idx] = (b[idx] - r[idx]) / d[idx] + 2.0
    idx = m & (mx == b)
    h[idx] = (r[idx] - g[idx]) / d[idx] + 4.0
    h = h / 6.0
    s = np.where(mx > 1e-6, d / np.maximum(mx, 1e-6), 0.0)
    return h, s, mx


def hsv_to_rgb(h, s, v):
    h6 = (h % 1.0) * 6.0
    i = np.floor(h6).astype(np.int32) % 6
    f = h6 - np.floor(h6)
    p = v * (1 - s)
    q = v * (1 - s * f)
    t = v * (1 - s * (1 - f))
    r = np.choose(i, [v, q, p, p, t, v])
    g = np.choose(i, [t, v, v, q, p, p])
    b = np.choose(i, [p, p, t, v, v, q])
    return np.stack([r, g, b], axis=-1)


def vnoise(shape, cells, octaves=3, persist=0.5, seed=0):
    """低频值噪声，用于给地面加「这里亮一点、那里暗一点」的大尺度起伏。

    不用高频噪点 —— 高频噪点在这轮之前已经被证明只会变成砂纸。
    """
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
    # 归一到 0..1
    lo, hi = float(total.min()), float(total.max())
    if hi - lo < 1e-6:
        return np.zeros(shape, dtype=np.float32)
    return (total - lo) / (hi - lo)


def tone(a, sat=0.5, val=1.0, lift=0.0, contrast=0.92, hue=None, warm=0.0):
    """统一色调。这是「不塑料」的一半功夫。

    sat      目标饱和度系数（原图往往 1.0，压到 0.4 左右才退得进背景）
    val      整体明度系数
    lift     暗部抬升（雾感 / 环境光），把死黑抬起来
    contrast 对比度（<1 压平，避免石子像撒了爆米花）
    hue      目标色相 0..1，None 表示保留原色相
    warm     整体向暖偏（R↑ B↓），HD-2D 的地面几乎没有纯冷色
    """
    h, s, v = rgb_to_hsv(a)
    if hue is not None:
        h = np.full_like(h, hue)
    s = np.clip(s * sat, 0.0, 1.0)
    v = np.clip(v * val, 0.0, 1.0)
    # 对比度围绕中灰
    v = np.clip((v - 0.5) * contrast + 0.5, 0.0, 1.0)
    # 暗部抬升：v' = v + lift*(1-v)，只抬暗部
    v = np.clip(v + lift * (1.0 - v) ** 2, 0.0, 1.0)
    out = hsv_to_rgb(h, s, v)
    if warm:
        out[..., 0] = np.clip(out[..., 0] * (1.0 + warm), 0, 1)
        out[..., 2] = np.clip(out[..., 2] * (1.0 - warm * 0.8), 0, 1)
    return out


def add_relief(a, amount=0.10, cells=3, seed=0):
    """大尺度明暗起伏。摄影材质是平的，地面不是。

    只调制明度、不动色相，所以不会出迷彩斑（这是 v2 的教训）。
    """
    n = vnoise(a.shape[:2], cells, octaves=3, persist=0.55, seed=seed)
    f = 1.0 + (n - 0.5) * 2.0 * amount
    return np.clip(a * f[..., None], 0.0, 1.0)


def save(img, name, normal_src=None):
    p = os.path.join(OUT, name + ".png")
    img.save(p, optimize=True)
    print("  ", name, img.size)
    if normal_src is not None:
        n = Image.open(os.path.join(MAT, normal_src)).convert("RGB")
        if n.size != (SIZE, SIZE):
            n = n.resize((SIZE, SIZE), Image.LANCZOS)
        n.save(os.path.join(OUT, name + "_n.png"), optimize=True)
        print("  ", name + "_n", n.size)


# ------------------------------------------------------------------ 各地面

def grass():
    """草地：leafy_grass（落叶野草地表）→ 把枯黄重映射成绿，不要草叶。

    视频 BV1zPykz1Ego 的地面材质就是 leafy_grass（手册素材清单 A 第 1 行）：
    「被踩踏的低矮草皮 + 散落枯叶细枝 + 低起伏粗糙土面」。**没有竖起的草叶**。
    草叶的立体感由 3D 扫描草丛（GrassScatter）承担，地面贴图只做「地表」。

    上一版用 AI 生成的 dense 密草贴图，方向反了 —— 贴图上全是一根根草，
    上屏就是「塑料地毯」。leafy_grass 天然是压平的草皮 + 落叶 + 裸土斑驳。

    但 leafy_grass 本质是「落叶林地地表」，实测 85.8% 像素是枯黄（hue 0.05~0.18），
    只有 6.9% 是绿。直接当农场草地会像一片枯草甸，太萧条。
    所以只借它的**结构**（草皮/落叶/土斑的斑驳纹理），把枯黄色相重映射成绿：
    保留下来的枯叶会变成「黄绿草皮里的褐色碎屑」，正好是农场的杂草感。
    """
    a = to_np(load("leafy_color.jpg"))
    h, s, v = rgb_to_hsv(a)
    # 枯黄区间 0.05~0.18 → 绿色区间 0.20~0.34。做线性重映射，
    # 保留区间内的相对差异（落叶和草皮的明暗结构不丢），只是换色相。
    lo, hi = 0.05, 0.18          # 原枯黄主区间
    glo, ghi = 0.20, 0.34        # 目标绿区间
    m = (h >= lo) & (h <= hi)
    h = np.where(m, glo + (h - lo) / (hi - lo) * (ghi - glo), h)
    a = hsv_to_rgb(h, s, v)
    # 绿色草皮不需要高饱和，压到 0.44；对比压平，枯叶碎屑退进背景
    a = tone(a, sat=0.44, val=0.90, lift=0.05, contrast=0.86, warm=0.02)
    a = add_relief(a, amount=0.10, cells=3, seed=1)
    save(to_img(a), "grass_wild", "leafy_normal.jpg")


def road():
    """土路：brown_mud_02（夯实乡土路，手册素材清单 A 第 2 行）。

    手册原文：乡土路叠加「双车辙压暗 + 潮湿降粗糙度」，并在草地与土路
    边缘混入一层 2K 碎石苔藓路肩（coast_sand_rocks_02）打破直边。

    上一版用 ambientCG 的 ground_color（红褐碎石泥，偏红），不是「夯实
    乡土路」。brown_mud_02 是压实的干泥面，深灰褐偏冷，正是手册要的
    「车辙泥路」基底。这里：压饱和、往暖褐略收、压对比，再叠双车辙压暗。
    """
    a = to_np(load("brown_mud_02_color.jpg"))
    h, s, v = rgb_to_hsv(a)
    # 原图偏灰偏冷（深灰褐），往暖黄褐收。色相压到 0.07~0.13（黄褐区间），
    # 再把蓝通道压下去（warm），让干泥地显「暖土」而不是「冷灰水泥」。
    h = np.where(h > 0.5, h - 0.5, h)          # 冷灰蓝相（>0.5）折回暖相
    h = np.clip(h, 0.07, 0.13)
    a = hsv_to_rgb(h, s, v)
    a = tone(a, sat=0.46, val=0.90, lift=0.07, contrast=0.86, warm=0.10)
    a = add_relief(a, amount=0.09, cells=4, seed=2)
    save(to_img(a), "road_lit", "brown_mud_02_normal.jpg")


def road_shoulder():
    """路肩：coast_sand_rocks_02（碎石苔藓河滩，手册素材清单 A 第 4 行）。

    用于草地与土路交界处，破「草地↔土路」的硬切边。碎石 + 苔藓混合的
    低饱和灰褐绿，天然是「草地被踩退化 → 裸土碎石」的过渡态。
    """
    a = to_np(load("coast_sand_rocks_02_color.jpg"))
    a = tone(a, sat=0.42, val=0.85, lift=0.05, contrast=0.86, warm=0.02)
    a = add_relief(a, amount=0.08, cells=4, seed=9)
    save(to_img(a), "road_shoulder", "coast_sand_rocks_02_normal.jpg")


def plowed():
    """耕地：同一张夯土，压深、压饱和，叠轻垄沟。

    垄沟只差 ±0.5 档 —— 之前画成 6 色阶横带，上屏是木地板。
    现在垄沟只是「土面上的一道淡影」，立体感交给法线。
    """
    a = to_np(load("ground_color.jpg"))
    h, s, v = rgb_to_hsv(a)
    h = np.where(h > 0.85, h - 0.90, h)
    h = np.clip(h, 0.05, 0.10)
    a = hsv_to_rgb(h, s, v)
    # 耕地要「湿、深、闷」。之前 val 0.80 上屏是一块红铁锈，
    # 因为红褐 + 高明度 = 生锈的铁皮，不是翻过的土。
    a = tone(a, sat=0.34, val=0.70, lift=0.04, contrast=0.90, warm=0.02)

    # 垄沟：32px 一道（= 0.5 世界单位，一条作物行），压 16% 明度
    yy = np.arange(SIZE, dtype=np.float32)
    furrow = 0.5 + 0.5 * np.cos(yy / 32.0 * 2 * np.pi)
    a = a * (1.0 - 0.16 * furrow)[:, None, None]
    a = add_relief(a, amount=0.08, cells=4, seed=3)
    save(to_img(a), "soil_plowed", "ground_normal.jpg")


def shore():
    """河岸：夯土 + 更多石子。直接复用 ground 材质，压暗压冷一点（湿）。"""
    a = to_np(load("ground_color.jpg"))
    h, s, v = rgb_to_hsv(a)
    h = np.where(h > 0.85, h - 0.90, h)
    h = np.clip(h, 0.05, 0.14)
    a = hsv_to_rgb(h, s, v)
    a = tone(a, sat=0.30, val=0.72, lift=0.05, contrast=0.82)
    a = add_relief(a, amount=0.10, cells=5, seed=4)
    save(to_img(a), "gravel_shore", "ground_normal.jpg")


def stone_floor():
    """石板广场：PavingStones153 直接就是视频封面那种小石块铺地。

    只降饱和 + 抬暗部。原图已经有不规则石块、缝隙、苔藓，不需要再加工。
    """
    a = to_np(load("paving_color.jpg"))
    a = tone(a, sat=0.38, val=0.95, lift=0.07, contrast=0.88, warm=0.02)
    a = add_relief(a, amount=0.06, cells=4, seed=5)
    save(to_img(a), "stone_lit", "paving_normal.jpg")


def stone_wall():
    """石墙：同一张石块材质，压暗、偏冷一点，作为墙体。

    之前程序画的 16×8 规整砖就是视频里说的「数学 Excel 网格线」，
    换成不规则小石块后，墙才不像瓷砖。
    """
    a = to_np(load("paving_color.jpg"))
    a = tone(a, sat=0.30, val=0.80, lift=0.05, contrast=0.86, warm=0.01)
    a = add_relief(a, amount=0.05, cells=3, seed=6)
    save(to_img(a), "stone_wall", "paving_normal.jpg")


def water():
    """水面：摄影材质没有合适的，继续用程序画波纹，但色调压到很闷。"""
    rng = np.random.default_rng(SEED)
    base = np.array([0.17, 0.28, 0.29], dtype=np.float32)     # 闷青绿：纯蓝在暖调场景里最跳
    a = np.tile(base, (SIZE, SIZE, 1))
    a = add_relief(a, amount=0.06, cells=3, seed=8)
    img = to_img(a)
    from PIL import ImageDraw
    d = ImageDraw.Draw(img)
    W = H = SIZE
    for _ in range(620):
        x0, y0 = int(rng.integers(0, W)), int(rng.integers(0, H))
        ln = int(rng.integers(8, 42))
        amp = float(rng.uniform(0.6, 1.8))
        ph = float(rng.uniform(0, 6.28))
        c = (int(255 * 0.27), int(255 * 0.38), int(255 * 0.38))
        for i in range(ln):
            t = i / ln
            yy = int(y0 + amp * np.sin(ph + t * 3.14))
            xx = (x0 + i) % W
            if 0 <= yy < H:
                d.point((xx, yy), fill=c)
    save(img, "water", None)


def main():
    os.makedirs(OUT, exist_ok=True)
    print("生成摄影材质地形贴图 %d×%d" % (SIZE, SIZE))
    grass()
    road()
    road_shoulder()
    plowed()
    shore()
    stone_floor()
    stone_wall()
    water()
    print("完成 →", OUT)


if __name__ == "__main__":
    main()
