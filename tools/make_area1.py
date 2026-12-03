# -*- coding: utf-8 -*-
"""农田区域一 · 施工图生成器（引擎唯一真相源）
把 area1_plan.png 的布局翻译成「纯色块图」map/farm.png，颜色严格取自 palette.json。

布局（33 × 18，1 像素 = 1 格 = 1 世界单位）：
  高台 y0–7  level 1        低地 y8–17  level 0
  河   x15–17 竖穿全图       石桥 (15–17, 8–9)
  主路 y8–9  东西贯通        石阶 (6,7)(7,7)(25,7)(26,7) 1→0
  灵田一 (3–10, 2–5)   灵田二 (22–29, 2–5)   ← 高台
  灵田三 (3–10, 10–14) 灵田四 (22–29, 10–14) ← 低地
  每块田中央 2×2 为石灯柱位（地形照铺田土，物件另建）

输出：map/farm.png（33×18）、map/props.json、map/_area1_check.png（10 倍检查图）
"""
import json
import os

from PIL import Image, ImageDraw

ROOT = r"D:/code/godot/IndustryOfXiuXian"

W, H = 33, 18
RIVER = (15, 16, 17)
ROAD = (8, 9)
PLOTS = [(3, 2, 10, 5), (22, 2, 29, 5), (3, 10, 10, 14), (22, 10, 29, 14)]
STAIRS = [(6, 7), (7, 7), (25, 7), (26, 7)]

# 灯柱位（左上角，占 2×2）——居中算法与 plan_area1.py 一致
ARRAYS = []
for (a, b, c, e) in PLOTS:
    ARRAYS.append((a + (c - a + 1 - 2) // 2, b + (e - b + 1 - 2) // 2))

BRIDGE = [(x, y) for x in RIVER for y in ROAD]

# 颜色必须与 palette.json 的 palette 段完全一致，否则会被当成未定义色
C = {
    "grass_l0": (60, 130, 55),
    "grass_l1": (46, 107, 44),
    "farm_l0": (200, 165, 60),
    "farm_l1": (168, 138, 50),
    "road_l0": (140, 100, 55),
    "step_01": (245, 225, 70),
    "water": (60, 110, 190),
    "bridge": (150, 110, 60),
}


def classify(x, y):
    if (x, y) in BRIDGE:
        return "bridge"
    if x in RIVER:
        return "water"
    if y in ROAD:
        return "road_l0"
    if (x, y) in STAIRS:
        return "step_01"
    for (a, b, c, e) in PLOTS:
        if a <= x <= c and b <= y <= e:
            return "farm_l1" if y <= 7 else "farm_l0"
    return "grass_l1" if y <= 7 else "grass_l0"


def build():
    img = Image.new("RGB", (W, H))
    px = img.load()
    grid = []
    for y in range(H):
        row = []
        for x in range(W):
            s = classify(x, y)
            row.append(s)
            px[x, y] = C[s]
        grid.append(row)
    return img, grid


def stats(grid):
    cnt = {}
    for row in grid:
        for s in row:
            cnt[s] = cnt.get(s, 0) + 1
    plantable = 0
    for (a, b, c, e) in PLOTS:
        area = (c - a + 1) * (e - b + 1)
        plantable += area - 4          # 每块扣掉 2×2 灯柱位
    return cnt, plantable


def check_image(img, path, scale=12):
    """放大 + 网格 + 坐标刻度，用来肉眼核对布局"""
    w, h = img.size
    pad_l, pad_t = 46, 28
    out = Image.new("RGB", (pad_l + w * scale + 12, pad_t + h * scale + 12), (24, 26, 30))
    big = img.resize((w * scale, h * scale), Image.NEAREST)
    out.paste(big, (pad_l, pad_t))
    d = ImageDraw.Draw(out)
    for x in range(w + 1):
        X = pad_l + x * scale
        d.line([(X, pad_t), (X, pad_t + h * scale)], fill=(0, 0, 0) if x % 5 else (255, 255, 255), width=1)
        if x % 5 == 0:
            d.text((X + 2, pad_t - 14), str(x), fill=(210, 210, 200))
    for y in range(h + 1):
        Y = pad_t + y * scale
        d.line([(pad_l, Y), (pad_l + w * scale, Y)], fill=(0, 0, 0) if y % 5 else (255, 255, 255), width=1)
        if y % 5 == 0:
            d.text((8, Y - 5), str(y), fill=(210, 210, 200))
    out.save(path)
    return out.size


def main():
    img, grid = build()
    cnt, plantable = stats(grid)

    png = os.path.join(ROOT, "map", "farm.png")
    img.save(png)
    print("saved", png, img.size)

    props = {
        "note": "石灯柱位：地形照铺田土，物件由运行时的 Props 系统实例化并生成碰撞",
        "props": [
            {"type": "stone_lantern", "cell": [ax, ay], "size": [2, 2], "block": True}
            for (ax, ay) in ARRAYS
        ],
    }
    pj = os.path.join(ROOT, "map", "props.json")
    with open(pj, "w", encoding="utf-8") as f:
        json.dump(props, f, ensure_ascii=False, indent=2)
    print("saved", pj)

    ck = os.path.join(ROOT, "map", "_area1_check.png")
    print("saved", ck, check_image(img, ck))

    print("\n格子统计：")
    for k in ("grass_l1", "grass_l0", "farm_l1", "farm_l0", "road_l0", "step_01", "water", "bridge"):
        print(f"  {k:9s} {cnt.get(k, 0):4d}")
    print(f"  合计       {sum(cnt.values()):4d}")
    print(f"\n可种格（扣除 4 处灯柱位）= {plantable}")
    print(f"灯柱位 = {ARRAYS}")

    # 自检：所有颜色都必须在 palette.json 里定义
    with open(os.path.join(ROOT, "map", "palette.json"), encoding="utf-8") as f:
        pal = json.load(f)["palette"]
    used = {"%d,%d,%d" % c for c in set(C.values())}
    missing = used - set(pal.keys())
    print("palette 缺失色：", missing if missing else "无 ✓")


if __name__ == "__main__":
    main()
