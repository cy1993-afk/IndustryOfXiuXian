# -*- coding: utf-8 -*-
"""AIPixel MCP 客户端（127.0.0.1:7815）
用途：把现有贴图量化到统一调色板，直出 PNG 回 Godot 资源目录。
"""
import base64
import json
import urllib.request

ENDPOINT = "http://127.0.0.1:7815/"
_seq = [0]


def call(name, args=None, timeout=120):
    _seq[0] += 1
    body = json.dumps({
        "jsonrpc": "2.0", "id": _seq[0], "method": "tools/call",
        "params": {"name": name, "arguments": args or {}},
    }).encode("utf-8")
    req = urllib.request.Request(
        ENDPOINT, data=body, headers={"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.load(resp)
    if payload.get("error"):
        raise RuntimeError(f"{name}: {payload['error']}")
    result = payload.get("result") or {}
    if result.get("isError"):
        raise RuntimeError(f"{name}: {result['content'][0]['text']}")
    return result


def text_of(result):
    return (result.get("content") or [{}])[0].get("text", "")


def new_canvas(w, h, name):
    r = call("create_canvas", {"width": w, "height": h, "name": name})
    return r["structuredContent"]["id"]


def set_palette(cid, colors):
    """整幅换调色板：已有像素按就近色映射。colors 为 #rrggbb 列表。"""
    return call("apply_ops", {"id": cid, "ops": [
        {"op": "set_palette", "colors": colors}]})


def add_colors(cid, colors):
    return call("apply_ops", {"id": cid, "ops": [
        {"op": "add_palette_colors", "colors": colors}]})


def import_image(cid, path, max_colors=16, snap=8, expand=False,
                 dither=False, fit="stretch"):
    return call("import_image", {
        "id": cid, "path": path, "max_colors": max_colors,
        "snap_tolerance": snap, "expand_palette": expand,
        "dither": dither, "fit": fit}, timeout=180)


def export_png(cid, path):
    return call("export_canvas", {"id": cid, "format": "png", "path": path})


def preview(cid, out_path, frame=None):
    args = {"id": cid}
    if frame:
        args["frame"] = frame
    r = call("canvas_preview", args)
    for part in r.get("content") or []:
        if part.get("type") == "image":
            raw = base64.b64decode(part["data"])
            with open(out_path, "wb") as f:
                f.write(raw)
            return out_path
    raise RuntimeError("preview: no image content")


if __name__ == "__main__":
    r = call("list_sessions")
    print(text_of(r))
