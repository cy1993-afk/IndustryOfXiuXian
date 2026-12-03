# -*- coding: utf-8 -*-
"""地形贴图调色板 · 唯一色源

规则：
  - 每族 7 档（水 3 档），明度均匀递减，覆盖 0.16~0.88 全明度带
  - 所有地形贴图只准用这里的颜色，量化时 expand_palette 必须为 false
  - 输出：map/palette.json 的 textures 段、map/palette.gpl、map/palette_card.png

改色只改这里，然后重跑：
    python tools/palette_def.py
"""
import json
import os

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 每族从亮到暗，7 档（水 3 档）。hex 之外不写别的，明度靠肉眼均匀。
TEXTURES = {
    "stone": {
        "label": "青石",
        "note": "冷青灰，暗部带蓝。石墙/石阶/桥/岸石共用",
        "ramp": ["#d8dcde", "#b6bcbf", "#969da1", "#787f84",
                 "#5c6368", "#42484c", "#2b3033"],
    },
    "soil": {
        "label": "土路",
        "note": "暖灰棕，干土色。主路/田埂/裸土",
        "ramp": ["#e6d5c0", "#cbb79e", "#ad9880", "#8c7862",
                 "#6b5a47", "#4b3e30", "#33261a"],
    },
    "grass": {
        "label": "草地",
        "note": "黄绿，不是信号绿。野草/高台草地",
        "ramp": ["#b8dd97", "#9cc47b", "#80a662", "#66874e",
                 "#4d693b", "#364b29", "#1e3318"],
    },
    "farm": {
        "label": "耕地",
        "note": "饱和黄棕，比土路更黄更沉。灵田/垄沟",
        "ramp": ["#dcbb7c", "#c2a166", "#a5854f", "#86693c",
                 "#684f2c", "#4a361d", "#2e2012"],
    },
    "water": {
        "label": "水",
        "note": "三档够用：高光/水面/深水",
        "ramp": ["#6fb3dd", "#4787b8", "#2a5c85"],
    },
}

# 各族在色块施工图里认领的标识色（保持与 map/palette.json 现有 palette 段一致）
SURFACE_KEY = {
    "stone": "stone",
    "soil": "road",
    "grass": "grass",
    "farm": "farm",
    "water": "water",
}


def rgb(hex_str):
    h = hex_str.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def update_json():
    path = os.path.join(ROOT, "map", "palette.json")
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    data["textures"] = {
        name: {"label": spec["label"], "note": spec["note"], "ramp": spec["ramp"]}
        for name, spec in TEXTURES.items()
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return path


def write_gpl():
    path = os.path.join(ROOT, "map", "palette.gpl")
    lines = ["GIMP Palette", "Name: BaiYeZong Terrain", "Columns: 7", "#"]
    for name, spec in TEXTURES.items():
        lines.append("# " + spec["label"])
        for i, hx in enumerate(spec["ramp"]):
            r, g, b = rgb(hx)
            lines.append(f"{r:3d} {g:3d} {b:3d}\t{name}_{i}")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return path


def font(sz):
    for p in (r"C:/Windows/Fonts/msyh.ttc", r"C:/Windows/Fonts/simhei.ttf"):
        if os.path.exists(p):
            return ImageFont.truetype(p, sz)
    return ImageFont.load_default()


def write_card():
    """一张色卡：每行一族，色块 + 色值，给美术和对图用。"""
    SW, SH, GAP = 92, 62, 6
    PAD, ROW_H = 18, SH + 34
    cols = max(len(s["ramp"]) for s in TEXTURES.values())
    W = PAD * 2 + 150 + cols * (SW + GAP)
    H = PAD * 2 + len(TEXTURES) * ROW_H + 40
    img = Image.new("RGB", (W, H), (24, 26, 30))
    d = ImageDraw.Draw(img)
    f_title = font(20)
    f_name = font(15)
    f_small = font(11)

    d.text((PAD, PAD), "百业宗 · 地形贴图调色板", font=f_title, fill=(238, 232, 216))
    y0 = PAD + 40

    for row, (name, spec) in enumerate(TEXTURES.items()):
        y = y0 + row * ROW_H
        d.text((PAD, y + 6), spec["label"], font=f_name, fill=(228, 222, 206))
        d.text((PAD, y + 26), name, font=f_small, fill=(132, 138, 148))
        for i, hx in enumerate(spec["ramp"]):
            x = PAD + 150 + i * (SW + GAP)
            r, g, b = rgb(hx)
            d.rectangle([x, y, x + SW, y + SH], fill=(r, g, b), outline=(60, 64, 70))
            lum = 0.299 * r + 0.587 * g + 0.114 * b
            ink = (20, 22, 24) if lum > 128 else (230, 228, 220)
            d.text((x + 4, y + SH - 26), hx.upper(), font=f_small, fill=ink)
            d.text((x + 4, y + SH - 13), str(i), font=f_small, fill=ink)

    note = "每族 7 档（水 3 档），明度 0.88 → 0.16 均匀递减；贴图只准取这里，量化 expand_palette=false"
    d.text((PAD, H - 30), note, font=f_small, fill=(140, 146, 156))
    path = os.path.join(ROOT, "map", "palette_card.png")
    img.save(path)
    return path


if __name__ == "__main__":
    print("json :", update_json())
    print("gpl  :", write_gpl())
    print("card :", write_card())
    total = sum(len(s["ramp"]) for s in TEXTURES.values())
    print("colors:", total)
