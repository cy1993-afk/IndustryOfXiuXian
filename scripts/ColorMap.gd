extends RefCounted
class_name ColorMap
## 读取「色块施工图」，把每个像素翻译成 {surface, level}
## 一张图就是地形的唯一真相源

var w: int = 0
var h: int = 0
var data: Array = []          # data[y][x] = {"surface": String, "level": int}
var unknown: Array[String] = []

static func load_map(png_path: String, json_path: String) -> ColorMap:
	var cm := ColorMap.new()
	var tex := load(png_path) as Texture2D
	if tex == null:
		push_error("色块图加载失败：" + png_path)
		return cm
	var img := tex.get_image()
	if img == null:
		push_error("色块图无法取到 Image：" + png_path)
		return cm
	img.convert(Image.FORMAT_RGB8)
	cm.w = img.get_width()
	cm.h = img.get_height()

	var f := FileAccess.open(json_path, FileAccess.READ)
	var pal: Dictionary = JSON.parse_string(f.get_as_text())["palette"]

	cm.data = []
	for y in cm.h:
		var row: Array = []
		for x in cm.w:
			var c := img.get_pixel(x, y)
			var key := "%d,%d,%d" % [roundi(c.r * 255.0), roundi(c.g * 255.0), roundi(c.b * 255.0)]
			if pal.has(key):
				row.append({"surface": pal[key]["surface"], "level": int(pal[key]["level"])})
			else:
				row.append({"surface": "grass", "level": 0})
				if not cm.unknown.has(key):
					cm.unknown.append(key)
		cm.data.append(row)

	for k in cm.unknown:
		push_warning("色块图里有未定义的颜色 RGB(%s)，已按草地处理" % k)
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
