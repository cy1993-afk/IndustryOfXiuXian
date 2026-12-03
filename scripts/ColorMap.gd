extends RefCounted
class_name ColorMap
## 读取「色块施工图」，把每个像素翻译成 {surface, level}
## 一张图就是地形的唯一真相源

const VALID_SURFACES := ["grass", "road", "farm", "step", "water", "bridge"]

var w: int = 0
var h: int = 0
var data: Array = []          # data[y][x] = {"surface": String, "level": int}
var unknown: Array[String] = []

static func load_map(png_path: String, json_path: String) -> ColorMap:
	var cm := ColorMap.new()

	if not ResourceLoader.exists(png_path):
		push_error("色块图文件不存在：" + png_path)
		return cm
	var tex := load(png_path) as Texture2D
	if tex == null:
		push_error("色块图加载失败：" + png_path)
		return cm
	var img := tex.get_image()
	if img == null:
		push_error("色块图无法取到 Image：" + png_path)
		return cm
	if img.get_width() <= 0 or img.get_height() <= 0:
		push_error("色块图尺寸无效：%s（%d×%d）" % [png_path, img.get_width(), img.get_height()])
		return cm

	if not FileAccess.file_exists(json_path):
		push_error("调色板 JSON 文件不存在：" + json_path)
		return cm
	var f := FileAccess.open(json_path, FileAccess.READ)
	if f == null:
		push_error("调色板 JSON 无法打开：%s（错误码 %d）" % [json_path, FileAccess.get_open_error()])
		return cm

	var parser := JSON.new()
	var parse_error := parser.parse(f.get_as_text())
	f.close()
	if parse_error != OK:
		push_error("调色板 JSON 解析失败：%s（第 %d 行：%s）" % [
			json_path, parser.get_error_line(), parser.get_error_message()])
		return cm

	var root: Variant = parser.data
	if typeof(root) != TYPE_DICTIONARY:
		push_error("调色板 JSON 顶层必须是对象：" + json_path)
		return cm
	if not root.has("palette") or typeof(root["palette"]) != TYPE_DICTIONARY:
		push_error("调色板 JSON 缺少有效的 palette 对象：" + json_path)
		return cm
	var pal: Dictionary = root["palette"]
	if pal.is_empty():
		push_error("调色板 palette 不能为空：" + json_path)
		return cm

	# palette.size 是可选元数据；存在时必须与实际色块图尺寸一致。
	if root.has("size"):
		var declared_size: Variant = root["size"]
		if typeof(declared_size) != TYPE_ARRAY or declared_size.size() != 2:
			push_error("调色板 size 必须是 [宽, 高]：" + json_path)
			return cm
		if typeof(declared_size[0]) != TYPE_INT or typeof(declared_size[1]) != TYPE_INT:
			push_error("调色板 size 的宽和高必须是整数：" + json_path)
			return cm
		if declared_size[0] != img.get_width() or declared_size[1] != img.get_height():
			push_error("色块图尺寸与调色板不一致：PNG=%d×%d，JSON=%d×%d" % [
				img.get_width(), img.get_height(), declared_size[0], declared_size[1]])
			return cm

	# 先验证整个调色板，避免坏配置在生成到一半时才暴露。
	for key_variant in pal.keys():
		if typeof(key_variant) != TYPE_STRING:
			push_error("调色板颜色键必须是字符串 RGB，例如 60,130,55")
			return cm
		var key := String(key_variant)
		var rgb := key.split(",")
		if rgb.size() != 3:
			push_error("调色板颜色键格式错误：%s（应为 R,G,B）" % key)
			return cm
		for channel in rgb:
			if not channel.is_valid_int() or int(channel) < 0 or int(channel) > 255:
				push_error("调色板颜色键 RGB 数值无效：%s" % key)
				return cm

		var entry: Variant = pal[key_variant]
		if typeof(entry) != TYPE_DICTIONARY:
			push_error("调色板条目必须是对象：%s" % key)
			return cm
		if not entry.has("surface") or typeof(entry["surface"]) != TYPE_STRING:
			push_error("调色板条目缺少字符串 surface：%s" % key)
			return cm
		if not VALID_SURFACES.has(entry["surface"]):
			push_error("调色板条目 surface 不受支持：%s → %s" % [key, str(entry["surface"])])
			return cm
		if not entry.has("level") or typeof(entry["level"]) != TYPE_INT:
			push_error("调色板条目缺少整数 level：%s" % key)
			return cm
		if entry["level"] < 0:
			push_error("调色板 level 不能小于 0：%s → %d" % [key, entry["level"]])
			return cm

	img.convert(Image.FORMAT_RGB8)
	cm.w = img.get_width()
	cm.h = img.get_height()

	cm.data = []
	for y in cm.h:
		var row: Array = []
		for x in cm.w:
			var c := img.get_pixel(x, y)
			var key := "%d,%d,%d" % [roundi(c.r * 255.0), roundi(c.g * 255.0), roundi(c.b * 255.0)]
			if pal.has(key):
				row.append({"surface": pal[key]["surface"], "level": int(pal[key]["level"])})
			else:
				if not cm.unknown.has(key):
					cm.unknown.append(key)
		cm.data.append(row)

	# 未定义颜色不再静默回退成草地：整张地图加载失败，避免错误地形进入场景。
	if not cm.unknown.is_empty():
		for key in cm.unknown:
			push_error("色块图包含调色板未定义的颜色 RGB(%s)，请在 %s 的 palette 中补充" % [key, json_path])
		cm.w = 0
		cm.h = 0
		cm.data.clear()
		return cm

	return cm


func at(x: int, y: int) -> Dictionary:
	if x < 0 or y < 0 or x >= w or y >= h:
		return {"surface": "void", "level": 0}
	return data[y][x]

func surface_at(x: int, y: int) -> String:
	return at(x, y)["surface"]

func level_at(x: int, y: int) -> int:
	return int(at(x, y)["level"])

func is_water(x: int, y: int) -> bool:
	return surface_at(x, y) == "water"

func is_bridge(x: int, y: int) -> bool:
	return surface_at(x, y) == "bridge"

## 找一个可站立的位置（优先草地/土路，避开水和桥）
func find_spawn() -> Vector2i:
	for y in range(h - 1, 0, -1):
		for x in range(w):
			var s := surface_at(x, y)
			if s == "grass" or s == "road":
				return Vector2i(x, y)
	return Vector2i(w / 2, h / 2)
