"""生成「手绘晕染色块风」草地贴图 —— 对齐用户参考图，而非摄影测量。

背景
----
用户给的参考图（暖雪/手绘 HD-2D 那种）里，草地是：
  · 手绘/油画晕染的色块，不是摄影测量的细碎颗粒
  · 低饱和黄绿/橄榄绿，偏灰偏暗
  · **没有草叶线条、没有一根根竖草** —— 是「平整的深浅色块拼接」
  · 深浅斑驳像水彩笔触（深绿斑块 + 浅黄绿块交错）

之前走过的弯路（都在这条记录里）：
  1. AI 生「写实摄影密草」（gen_grass.py 的 dense prompt）→ 满贴图草叶
  2. leafy_grass 摄影材质 → 落叶细碎颗粒，缩略图下仍是「草叶纹理」
  3. 后处理像素化 / detail 颗粒 → 都不是「手绘晕染」

本脚本：文生图，prompt 严格锚定「手绘晕染色块、无草叶、低饱和黄绿」，
然后沿用 gen_grass.py 里已经验证过的 offset-blend 无缝化 + 色调统一。

用法
----
    python tools/gen_grass_painterly.py           # 生成全部候选
    python tools/gen_grass_painterly.py --one 0   # 只跑第 0 个
"""

import base64
import io
import json
import os
import sys
import urllib.request

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.abspath(os.path.join(HERE, ".."))
OUT = os.path.join(ROOT, "assets", "terrain")
CAND = os.path.join(ROOT, "map", "_grass_painterly")

from gen_grass import model_conf, generate, seamless, flatten, grade, to_np, to_img  # noqa: E402

SIZE = 1024
BAND = 96

# 参考图的草地特征，凝练成一句「锚」，每个 prompt 都带上，避免模型自由发挥
ANCHOR = (
    "手绘游戏背景的草地材质，油画水彩晕染质感，不是照片不是3D渲染不是像素画。"
    "平整的地面，没有任何竖起的草叶、没有草茎线条、没有单独的小草。"
    "只有大块柔和晕染的深浅色块斑驳，像被画笔涂抹过的色块拼接。"
    "低饱和度的暖黄绿色、橄榄绿，偏灰偏暗，自然质朴。"
    "均匀柔和的漫射光，没有方向性光源，没有投影，没有明暗渐变。"
    "四边可无缝平铺。画面中没有任何物体、石头、花、昆虫、人物。"
)

PROMPTS = [
    # 0 主推：纯色块晕染，最贴参考图
    ("flat_block",
     ANCHOR + "整体是几大片深浅不一的黄绿色块，色块之间有柔和的晕染过渡，"
     "像大面积的水彩平涂。不要任何纹理颗粒、不要草叶细节，只要色块的明暗层次。"),

    # 1 带一点笔触方向：更有「手绘」感，但仍无草叶
    ("brush",
     ANCHOR + "色块之间带有隐约的笔触走向和涂抹痕迹，像油画刮刀或大号画笔的痕迹，"
     "但这些是色块的明暗变化，不是草叶线条。整体柔和、无锐利边缘。"),

    # 2 带一点土斑杂色：贴参考图里「草地+土斑」的斑驳
    ("soil_patch",
     ANCHOR + "黄绿色块之间零星夹杂少量更暗的土黄色斑块和灰色小斑点，"
     "像草地被踩踏后露出的泥土，斑块边缘柔和晕染，不成形状。"),

    # 3 更深更灰：贴参考图「树影下偏墨绿」的那块
    ("muted",
     ANCHOR + "整体更暗更灰，橄榄绿偏墨绿，像阴凉处的草地，"
     "色块对比更柔和，几乎没有高亮区域。"),
]


def main():
    os.makedirs(CAND, exist_ok=True)
    base, key, model = model_conf()
    print("model:", model)

    only = None
    if "--one" in sys.argv:
        only = int(sys.argv[sys.argv.index("--one") + 1])

    for i, (tag, prompt) in enumerate(PROMPTS):
        if only is not None and i != only:
            continue
        print("[%d] %s 生图中..." % (i, tag), flush=True)
        im = generate(base, key, model, prompt)
        print("  原始尺寸", im.size)

        a = to_np(im.resize((SIZE, SIZE), Image.LANCZOS))
        a = seamless(a, BAND)
        a = flatten(a, k=0.5)
        out = to_img(a)
        out.save(os.path.join(CAND, "%d_%s.png" % (i, tag)))
        # 2×2 平铺检查
        t = Image.new("RGB", (SIZE * 2, SIZE * 2))
        for r in range(2):
            for c in range(2):
                t.paste(out, (c * SIZE, r * SIZE))
        t.resize((900, 900), Image.LANCZOS).save(os.path.join(CAND, "%d_%s_tile.png" % (i, tag)))
    print("done ->", CAND)


if __name__ == "__main__":
    main()
