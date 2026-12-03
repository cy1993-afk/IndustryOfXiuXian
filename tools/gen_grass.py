"""用 qwen-image-3.0 直连生图，生成无缝平铺的草地材质。

为什么要走直连
--------------
AIPixel 的 prompt_agent 需要模型发工具调用（Lua 画布脚本），qwen-image-3.0
是纯生图模型，不发 tool_use，走 agent 循环会 70 秒空转。所以绕开画布：
直接 POST /images/generations，拿回整图，自己后处理。

为什么要后处理（关键）
----------------------
1. **生图模型不做无缝平铺**。四边对不上，贴上去就是网格线。
   用 offset-blend：把图 roll 半张（接缝跑到中心），再和原图在中心十字
   羽化混合。中心区域原图连续、边缘区域 roll 图连续，混合后首尾相接。
2. **生图模型的明暗是"一张照片"的明暗**，不是"一块材质"的明暗。
   有方向光就有整体亮暗渐变，平铺 16 次后变成一片条纹。
   要压对比、抬暗部，让明暗分布变均匀。
3. **色调必须和其余地面统一**，否则草地一块绿、土路一块黄，又回到
   "五块高饱和色打架"。

用法
----
    python tools/gen_grass.py            # 生成全部候选
    python tools/gen_grass.py --one 0    # 只跑第 0 个提示词（调试用）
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
OUT = os.path.abspath(os.path.join(HERE, "..", "assets", "terrain"))
CAND = os.path.abspath(os.path.join(HERE, "..", "map", "_grass_gen"))

from make_terrain_photo import rgb_to_hsv, hsv_to_rgb  # noqa: E402
SIZE = 1024
BAND = 96          # 无缝化混合带宽度（px）。窄了留缝，宽了草叶出重影

PROMPTS = [
    # 0 写实密草：主推
    ("dense",
     "正俯视垂直俯瞰拍摄的无缝平铺草地纹理。短而密集的野生草叶紧密交错铺满画面，"
     "草叶细长、有自然弯曲、层次交错，叶缝间隐约露出深色土壤和苔藓。"
     "均匀阴天漫射光，没有任何方向性光源，没有投影没有阴影，没有明暗渐变。"
     "橄榄绿到中等绿，低饱和度，自然质朴。真实微距摄影材质，细腻颗粒感，"
     "四边可无缝拼接平铺。画面中没有任何物体、石头、花、昆虫、人物。"),

    # 1 干湿混杂：更有野趣，花色偏暖
    ("wild",
     "正俯视的无缝平铺野外草甸纹理。新鲜草叶与少量枯黄草叶混合生长，"
     "草叶倒伏交错、密度不均，有薄薄一层枯草屑和碎叶。"
     "柔和均匀的漫射光，无方向光、无投影、无渐变。"
     "橄榄绿混少量土黄，低饱和，真实自然。高清摄影材质扫描，微观细节丰富，"
     "四边无缝可平铺。画面中没有孤立物体。"),

    # 3 短草：牧场/草坪，草叶短、密度高，最像"被踩过的村口草地"
    ("short",
     "正俯视垂直俯瞰的无缝平铺短草地纹理。牧草被反复踩踏啃食，草叶很短很密，"
     "长度均匀且紧凑，紧贴地面生长，像修剪过的牧场草坪。草叶细小、方向杂乱、"
     "互相覆压。橄榄绿到中绿，低饱和，自然真实。均匀阴天漫射光，"
     "没有任何方向光源、没有投影、没有明暗渐变。高清微距摄影材质，"
     "颗粒细腻，四边无缝可平铺。画面中没有物体、石头、花、昆虫。"),

    # 4 短草+土斑：农场感，草稀一点，露土
    ("short_soil",
     "正俯视的无缝平铺乡村短草地纹理。稀疏的短草成片生长，草叶细短，"
     "草块之间露出压实的深褐土壤和小碎石，草地与裸土交织分布。"
     "均匀漫射光，无方向光、无投影、无明暗渐变。橄榄绿与土褐混合，低饱和。"
     "真实材质摄影扫描，微观细节丰富，四边无缝可平铺。画面中没有孤立物体。"),

    # 2 短草+苔：最"静"，最不容易在平铺时暴露重复
    ("mossy",
     "正俯视无缝平铺的短草地表纹理。低矮细密的草叶贴着地面生长，"
     "夹杂零星苔藓斑块和细小土粒，整体平坦安静。"
     "均匀漫射光，无阴影无方向性。深橄榄绿，低饱和，偏冷一点。"
     "真实材质摄影，细节均匀分布，没有大块明暗，四边无缝平铺。"
     "画面中没有物体、石头、花。"),
]


# ------------------------------------------------------------------ 模型配置

def model_conf(name="qwen-image-3.0"):
    p = os.path.join(os.environ["APPDATA"], "com.aipixel.app", "models.json")
    d = json.load(open(p, encoding="utf-8"))
    for e in d.get("entries", []):
        if e.get("label") == name or e.get("model") == name:
            return e["base_url"].rstrip("/"), e["api_key"], e["model"]
    raise SystemExit("models.json 里找不到 " + name)


# ------------------------------------------------------------------ 生图

def generate(base, key, model, prompt, size=SIZE):
    body = json.dumps({
        "model": model,
        "prompt": prompt,
        "n": 1,
        # size 必须是 "宽x高"；写成 "1024*1024" 会报
        # Field 'size' must use '<width>x<height>' format
        "size": "%dx%d" % (size, size),
    }).encode("utf-8")
    req = urllib.request.Request(
        base + "/images/generations",
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + key,
        },
    )
    with urllib.request.urlopen(req, timeout=180) as r:
        d = json.loads(r.read().decode("utf-8"))

    if "error" in d:
        raise SystemExit("API error: " + str(d["error"])[:400])

    item = d["data"][0]
    if item.get("b64_json"):
        raw = base64.b64decode(item["b64_json"])
    elif item.get("url"):
        with urllib.request.urlopen(item["url"], timeout=120) as r:
            raw = r.read()
    else:
        raise SystemExit("返回里既无 b64_json 也无 url: " + str(list(item))[:200])
    return Image.open(io.BytesIO(raw)).convert("RGB")


# ------------------------------------------------------------------ 后处理

def to_np(im):
    return np.asarray(im, dtype=np.float32) / 255.0


def to_img(a):
    return Image.fromarray(np.clip(a * 255.0 + 0.5, 0, 255).astype(np.uint8))


def seamless(a, band=BAND):
    """offset-blend 无缝化。

    roll 半张后：
      · 新图四边 = 原图内部 → 边连续
      · 新图中心 = 原图四边 → 中心不连续
    所以混合权重反过来：中心用原图（那里连续），边缘用 roll 图（那里连续）。
    """
    H, W = a.shape[:2]
    b = np.roll(np.roll(a, H // 2, 0), W // 2, 1)

    yy = np.arange(H, dtype=np.float32)[:, None]
    xx = np.arange(W, dtype=np.float32)[None, :]
    dy = np.abs(yy - (H - 1) / 2.0) / H
    dx = np.abs(xx - (W - 1) / 2.0) / W
    bd = band / float(H)

    my = np.clip(1.0 - dy / bd, 0.0, 1.0)
    mx = np.clip(1.0 - dx / bd, 0.0, 1.0)
    m = np.maximum(my, mx)
    m = m * m * (3.0 - 2.0 * m)          # smoothstep，避免混合带出现硬边
    m = m[..., None]

    # 中心用 a，边缘用 b
    return b * (1.0 - m) + a * m


def flatten(a, k=0.55):
    """压掉"一张照片"的整体明暗，变成"一块材质"。

    用大尺度低通得到明暗分布，然后只把偏离中位数的部分按 k 缩回。
    色相不动 —— 只调明度，所以不会出迷彩斑。
    """
    lum = a @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    low = np.asarray(
        Image.fromarray((np.clip(lum, 0, 1) * 255).astype(np.uint8))
        .resize((32, 32), Image.BOX)
        .resize(a.shape[:2], Image.BICUBIC),
        dtype=np.float32) / 255.0
    med = float(np.median(low))
    # 只缩放"低通分量相对中位数"的偏差，细节原样保留
    ratio = np.clip(1.0 + (low / max(med, 1e-4) - 1.0) * k * 0.35, 0.72, 1.28)
    return np.clip(a * ratio[..., None], 0.0, 1.0)


def grade(a, gamma=0.80, gain=1.05, sat=1.05, lift=0.015,
          hue_shift=0.034, hue_lo=0.08, hue_hi=0.40, warm=0.020):
    """亮度曲线 + 饱和度 + 色相微调，**不碰高频结构**。

    上一版用直方图匹配对齐参考贴图，结果把草叶的明暗全抹平了：
    参考图（CC0 摄影材质）本身是低频柔和的，把 std 硬拉到它那个水平，
    草叶的立体感直接消失，只剩一片灰绿噪点。质感就藏在「叶面高光 /
    叶间暗影」的对比里，任何压缩整体对比的操作都会把它杀死。

    色相只对绿色区间（hue_lo..hue_hi）做平移：生图模型的草偏黄绿
    （像干草/麦秸），往正绿挪 0.03 就回到"活草"的色相；同时不动土色，
    否则土的暖红会被一起推成橙色。
    """
    h, s, v = rgb_to_hsv(a)
    if hue_shift:
        m = (h > hue_lo) & (h < hue_hi)
        h = np.where(m, h + hue_shift, h)
    v = np.clip(np.power(np.clip(v, 0.0, 1.0), gamma) * gain, 0.0, 1.0)
    v = np.clip(v + lift * (1.0 - v) ** 2, 0.0, 1.0)   # 只抬死黑，不动中间调
    s = np.clip(s * sat, 0.0, 1.0)
    out = hsv_to_rgb(h % 1.0, s, v)
    if warm:
        out[..., 0] = np.clip(out[..., 0] * (1.0 + warm), 0, 1)
        out[..., 2] = np.clip(out[..., 2] * (1.0 - warm * 0.6), 0, 1)
    return np.clip(out, 0.0, 1.0)


def report(a, tag):
    lum = a @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    p2, p50, p98 = np.percentile(lum, [2, 50, 98])
    print("  %-8s lum p2/50/98 = %.3f / %.3f / %.3f   spread %.3f"
          % (tag, p2, p50, p98, p98 - p2))


# ------------------------------------------------------------------ 主流程

def main():
    os.makedirs(CAND, exist_ok=True)
    base, key, model = model_conf()
    print("model:", model, "| base:", base.split("//")[-1].split("/")[0])

    only = None
    if "--one" in sys.argv:
        only = int(sys.argv[sys.argv.index("--one") + 1])

    for i, (tag, prompt) in enumerate(PROMPTS):
        if only is not None and i != only:
            continue
        print("[%d] %s 生图中..." % (i, tag), flush=True)
        im = generate(base, key, model, prompt)
        print("  原始尺寸", im.size)
        im.save(os.path.join(CAND, "%d_%s_raw.png" % (i, tag)))

        a = to_np(im.resize((SIZE, SIZE), Image.LANCZOS))
        report(a, "raw")
        a = seamless(a)
        a = flatten(a, k=0.55)
        report(a, "flat+bmp")
        a = grade(a)
        report(a, "grade")
        out = to_img(a)
        out.save(os.path.join(CAND, "%d_%s.png" % (i, tag)))
        # 2×2 平铺检查图：接缝有没有露出来，一眼就看得到
        t = Image.new("RGB", (SIZE * 2, SIZE * 2))
        for r in range(2):
            for c in range(2):
                t.paste(out, (c * SIZE, r * SIZE))
        t.resize((900, 900), Image.LANCZOS).save(
            os.path.join(CAND, "%d_%s_tile.png" % (i, tag)))
    print("done ->", CAND)


if __name__ == "__main__":
    main()
