extends Node3D
class_name TerrainBuilder
## 色块施工图 → 3D 地形网格 + 碰撞
##
## 核心：地形拆成「顶面 / 挡土墙 / 护栏」三类面，全部由同一张色块图推导。
## 顶面负责走，墙负责挡，两者共用一份三角面数据 → 碰撞和视觉永远一致。

const LEVEL_H := 1.25      # 每级台地高度（单位 = 1 格）
const WATER_H := -0.12     # 水面高度
const WATER_BED := -0.85   # 河床高度
## 桥面石沿高度。俯视 40° 时，护栏顶部在屏幕上会被抬高 RAIL_H*sin(40°)，
## 0.55 会抬高 0.42 格，正好把站在桥上的角色下半身切掉（穿模）。
## 0.20 时抬高 0.13 格，低于角色脚踝，不再遮人；挡人交给不可见挡板。
const RAIL_H := 0.20
const CURB_H := 0.35        # 河岸矮护栏高度（太高会把水面遮成一条缝）
const SKIRT := 30.0         # 地图外延裙边的宽度
const SKIRT_LEVEL := 0.0    # 裙边统一高度：与地图内低地齐平，避免裙边之间出现台阶空隙

const TEX := {
	"grass": "res://assets/terrain/grass_wild.png",
	"road": "res://assets/terrain/road_lit.png",
	"farm": "res://assets/terrain/soil_plowed.png",
	"bridge": "res://assets/terrain/road_lit.png",
	"wall": "res://assets/terrain/stone_wall.png",
	"rail": "res://assets/terrain/stone_rail.png",
}
const PERIOD := {
	# 贴图尺寸 ÷ 16（PPU）= 覆盖的世界单位数。周期必须严格等于它，
	# 否则像素被拉伸成马赛克块。
	# 顶面 1024×1024 → 16.0（64px/单位，与屏幕 1:1）。
	# 草地原来是 12.0 —— 那是针对「密集竖草叶」贴图压的：16.0 时一根草比
	# 角色还高。换 leafy_grass（压平草皮+落叶，无竖草）后没有高度顾虑，
	# 回到 16.0 与 road/farm 一致，做到 1:1 最清晰。
	# 墙面 4.0（石块放大，否则 0.75 高的墙只有一排石头）；栏杆 32×32 → 2.0。
	"grass": 16.0, "road": 16.0, "farm": 16.0,
	"bridge": 16.0, "wall": 4.0, "rail": 2.0,
}

var map: ColorMap
var _surf := {}                       # name -> SurfaceTool
var _faces := PackedVector3Array()    # 碰撞三角面
var _mat_cache := {}

func build(p_map: ColorMap, p_verbose := true) -> void:
	map = p_map
	_faces = PackedVector3Array()
	_surf = {}
	for n in TEX.keys():
		var st := SurfaceTool.new()
		st.begin(Mesh.PRIMITIVE_TRIANGLES)
		_surf[n] = st
	_surf["water"] = SurfaceTool.new()
	_surf["water"].begin(Mesh.PRIMITIVE_TRIANGLES)

	for y in map.h:
		for x in map.w:
			_build_cell(x, y)

	_skirt()

	# 水面单独一层（不参与碰撞）
	for y in map.h:
		for x in map.w:
			if map.is_water(x, y):
				_add_water_quad(x, y)
				_add_bed_collision(x, y)

	for name in _surf.keys():
		var st: SurfaceTool = _surf[name]
		# 水面法线已手动设为 UP；其余面由三角形绕序重算（手写 set_normal 不生效）
		if name != "water":
			st.generate_normals()
			# 法线贴图需要切线空间；没有切线会退化成屏幕空间导数，边缘会抖
			st.generate_tangents()
		var mesh := st.commit()
		if mesh == null or mesh.get_surface_count() == 0:
			continue
		var mi := MeshInstance3D.new()
		mi.name = "Surface_" + name
		mi.mesh = mesh
		mi.material_override = _material(name)
		mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
		add_child(mi)
		if p_verbose:
			var aabb := mesh.get_aabb()
			print("[Surf] %-6s verts=%d  aabb=%s ~ %s" % [
				name, mesh.surface_get_array_len(0), aabb.position, aabb.end])

	var body := StaticBody3D.new()
	body.name = "Collision"
	var shape := ConcavePolygonShape3D.new()
	shape.backface_collision = true   # 三角面双面碰撞，绕序不再影响可站立性
	shape.set_faces(_faces)
	var cs := CollisionShape3D.new()
	cs.shape = shape
	body.add_child(cs)
	add_child(body)

	if p_verbose:
		print("[Terrain] 格数 %d，三角面 %d" % [map.w * map.h, _faces.size() / 3])


## 三角面总数（编辑器预览 / 调试面板用）
func face_count() -> int:
	return _faces.size() / 3

# ---------------------------------------------------------------- 单格

func _build_cell(x: int, y: int) -> void:
	var s := map.surface_at(x, y)
	if s == "void":
		return
	if s == "water":
		return

	var ch := _corners(x, y)          # [h00, h10, h11, h01]
	var h00: float = ch[0]
	var h10: float = ch[1]
	var h11: float = ch[2]
	var h01: float = ch[3]

	# 顶面
	var rs := "road" if s == "step" else s
	var lift := 0.0
	var a := Vector3(x, h00 + lift, y)
	var b := Vector3(x, h01 + lift, y + 1)
	var c := Vector3(x + 1, h11 + lift, y + 1)
	var d := Vector3(x + 1, h10 + lift, y)
	_quad(a, b, c, d, Vector3.UP, rs)

	# 与四邻的接缝墙
	_wall_dir(x, y, 1, 0, ch, h10, h11)
	_wall_dir(x, y, -1, 0, ch, h00, h01)
	_wall_dir(x, y, 0, 1, ch, h01, h11)
	_wall_dir(x, y, 0, -1, ch, h00, h10)

	# 桥护栏
	if s == "bridge":
		_railings(x, y, h00)

func _corners(x: int, y: int) -> Array:
	var s := map.surface_at(x, y)
	if s == "water":
		return [WATER_H, WATER_H, WATER_H, WATER_H]
	var h := float(map.level_at(x, y)) * LEVEL_H
	if s != "step":
		return [h, h, h, h]
	var lx0 := map.level_at(x - 1, y)
	var lx1 := map.level_at(x + 1, y)
	var lz0 := map.level_at(x, y - 1)
	var lz1 := map.level_at(x, y + 1)
	# 两端高度必须取自实际邻居，不能假设「哪一边低」。
	# 否则台阶方向一反过来（北高南低 → 南高北低），斜坡就朝反了，
	# 低端会凭空长出一堵墙，人爬不上去。
	if absi(lx1 - lx0) >= absi(lz1 - lz0):
		var w := float(lx0) * LEVEL_H
		var e := float(lx1) * LEVEL_H
		return [w, e, e, w]
	var n := float(lz0) * LEVEL_H
	var s2 := float(lz1) * LEVEL_H
	return [n, n, s2, s2]

# ---------------------------------------------------------------- 墙

func _wall_dir(x: int, y: int, dx: int, dy: int, _ch: Array, e0: float, e1: float) -> void:
	var nx := x + dx
	var ny := y + dy
	var outside: bool = nx < 0 or ny < 0 or nx >= map.w or ny >= map.h
	if not outside and map.surface_at(nx, ny) == "void":
		return

	# 共享边的两个世界端点（沿边方向）
	var p0: Vector3
	var p1: Vector3
	if dx == 1:
		p0 = Vector3(x + 1, 0, y)
		p1 = Vector3(x + 1, 0, y + 1)
	elif dx == -1:
		p0 = Vector3(x, 0, y)
		p1 = Vector3(x, 0, y + 1)
	elif dy == 1:
		p0 = Vector3(x, 0, y + 1)
		p1 = Vector3(x + 1, 0, y + 1)
	else:
		p0 = Vector3(x, 0, y)
		p1 = Vector3(x + 1, 0, y)

	# 地图边界：额外补一道向上延伸的「不可见挡板」。
	# 可见的封边墙只砌到地面，墙顶与地面共面时角色会直接从顶上滑出地图；
	# 低地边界高差为 0，连可见墙都不会生成，更需要这块挡板。
	if outside:
		var base: float = maxf(e0, e1)
		_add_blocker(p0, p1, base - 1.0, base + 3.0)

	# 邻居在共享边上的两端高度
	var n0: float
	var n1: float
	if outside:
		# 地图边界：砌一道向下的封边墙，避免俯视时看到世界外的背景
		n0 = SKIRT_LEVEL
		n1 = SKIRT_LEVEL
	else:
		var nch := _corners(nx, ny)
		if dx == 1:
			n0 = nch[0]; n1 = nch[3]
		elif dx == -1:
			n0 = nch[1]; n1 = nch[2]
		elif dy == 1:
			n0 = nch[0]; n1 = nch[1]
		else:
			n0 = nch[3]; n1 = nch[2]
		# 水岸要砌到河床，不然会看到悬空的土
		if map.surface_at(nx, ny) == "water":
			n0 = WATER_BED
			n1 = WATER_BED

	var nrm: Vector3
	if dx == 1:
		nrm = Vector3(1 if e0 > n0 else -1, 0, 0)
	elif dx == -1:
		nrm = Vector3(-1 if e0 > n0 else 1, 0, 0)
	elif dy == 1:
		nrm = Vector3(0, 0, 1 if e0 > n0 else -1)
	else:
		nrm = Vector3(0, 0, -1 if e0 > n0 else 1)

	var hi: float = maxf(maxf(e0, e1), maxf(n0, n1))
	var lo: float = minf(minf(e0, e1), minf(n0, n1))
	if hi - lo < 0.004:
		return

	var surf := "rail" if map.is_bridge(x, y) or map.is_bridge(nx, ny) else "wall"
	var q0 := Vector3(p0.x, e0, p0.z)
	var q1 := Vector3(p1.x, e1, p1.z)
	var q2 := Vector3(p1.x, n1, p1.z)
	var q3 := Vector3(p0.x, n0, p0.z)
	_wall(q0, q1, q2, q3, nrm, surf)

	# 陆地临水：加一道矮护栏，防止直接走进河里（桥面留口）
	var self_s := map.surface_at(x, y)
	if not outside and map.surface_at(nx, ny) == "water" and self_s != "bridge":
		var top := maxf(e0, e1)
		_wall(Vector3(p0.x, top, p0.z), Vector3(p1.x, top, p1.z),
			  Vector3(p1.x, top + CURB_H, p1.z), Vector3(p0.x, top + CURB_H, p0.z),
			  nrm, "wall")


## 只进碰撞、不进视觉的挡板（地图边界专用）
func _add_blocker(p0: Vector3, p1: Vector3, y0: float, y1: float) -> void:
	var a := Vector3(p0.x, y0, p0.z)
	var b := Vector3(p1.x, y0, p1.z)
	var c := Vector3(p1.x, y1, p1.z)
	var d := Vector3(p0.x, y1, p0.z)
	_faces.append(a); _faces.append(b); _faces.append(c)
	_faces.append(a); _faces.append(c); _faces.append(d)

func _railings(x: int, y: int, h: float) -> void:
	for d in [Vector2i(1, 0), Vector2i(-1, 0), Vector2i(0, 1), Vector2i(0, -1)]:
		var nx: int = x + d.x
		var ny: int = y + d.y
		if map.is_bridge(nx, ny):
			continue
		if not map.is_water(nx, ny):
			continue
		var p0: Vector3
		var p1: Vector3
		var nrm: Vector3
		if d.x != 0:
			p0 = Vector3(x + (1 if d.x > 0 else 0), 0, y)
			p1 = Vector3(p0.x, 0, y + 1)
			nrm = Vector3(d.x, 0, 0)
		else:
			p0 = Vector3(x, 0, y + (1 if d.y > 0 else 0))
			p1 = Vector3(x + 1, 0, p0.z)
			nrm = Vector3(0, 0, d.y)
		_wall(
			Vector3(p0.x, h, p0.z),
			Vector3(p1.x, h, p1.z),
			Vector3(p1.x, h + RAIL_H, p1.z),
			Vector3(p0.x, h + RAIL_H, p0.z),
			nrm, "rail")
		# 石沿只有 0.2 高，胶囊底部圆角会直接滚上去 → 补一道不可见挡板兜住，
		# 视觉上「矮石沿」，手感上「掉不下去」。
		_add_blocker(p0, p1, h, h + 0.75)

# ---------------------------------------------------------------- 水面

func _add_water_quad(x: int, y: int) -> void:
	_water_quad(
		Vector3(x, WATER_H, y),
		Vector3(x, WATER_H, y + 1),
		Vector3(x + 1, WATER_H, y + 1),
		Vector3(x + 1, WATER_H, y))

## 水面统一入口：绕序自动翻转，保证法线朝上。
## 之前裙边直接拼顶点，横向延伸的 quad 绕序反了 → 法线朝下 → 背光全黑。
func _water_quad(a: Vector3, b: Vector3, c: Vector3, d: Vector3) -> void:
	var st: SurfaceTool = _surf["water"]
	var p: float = PERIOD["grass"]
	if (b - a).cross(c - a).y < 0.0:
		var t := b
		b = d
		d = t
	for v in [a, b, c, a, c, d]:
		st.set_normal(Vector3.UP)
		st.set_uv(Vector2(v.x / p, v.z / p))
		st.add_vertex(v)

func _add_bed_collision(x: int, y: int) -> void:
	var a := Vector3(x, WATER_BED, y)
	var b := Vector3(x, WATER_BED, y + 1)
	var c := Vector3(x + 1, WATER_BED, y + 1)
	var d := Vector3(x + 1, WATER_BED, y)
	_faces.append(a); _faces.append(b); _faces.append(c)
	_faces.append(a); _faces.append(c); _faces.append(d)

# ---------------------------------------------------------------- 面

func _quad(a: Vector3, b: Vector3, c: Vector3, d: Vector3, n: Vector3, surf: String) -> void:
	var st: SurfaceTool = _surf.get(surf)
	if st == null:
		return
	var p: float = PERIOD.get(surf, 16.0)
	var gn := (b - a).cross(c - a)
	if gn.dot(n) < 0.0:
		var t := b
		b = d
		d = t
	# 每格一个极轻的亮度扰动（±4%）：打散「整片草地是同一张贴图」的平板感。
	# 幅度再大就会读成棋盘格，这个值刚好读成「草长得不匀」。
	var tint := 0.96 + float(absi(int(a.x) * 73856093 ^ int(a.z) * 19349663) % 1000) / 1000.0 * 0.08
	var col := Color(tint, tint, tint)
	for v in [a, b, c, a, c, d]:
		st.set_normal(n)
		st.set_color(col)
		st.set_uv(Vector2(v.x / p, v.z / p))
		st.add_vertex(v)
	_faces.append(a); _faces.append(b); _faces.append(c)
	_faces.append(a); _faces.append(c); _faces.append(d)

func _wall(p0: Vector3, p1: Vector3, p2: Vector3, p3: Vector3, n: Vector3, surf: String) -> void:
	var st: SurfaceTool = _surf.get(surf)
	if st == null:
		return
	var p: float = PERIOD.get(surf, 8.0)
	var horiz: bool = absf(n.x) > 0.5
	var gn := (p1 - p0).cross(p2 - p0)
	if gn.dot(n) < 0.0:
		var t := p1
		p1 = p3
		p3 = t
	# 墙脚压暗：越靠近墙底越暗，读成「落地」而不是一块贴纸浮在草地上。
	# 用顶点世界高度插值，不受绕序翻转影响。
	var hmax: float = maxf(maxf(p0.y, p1.y), maxf(p2.y, p3.y))
	var hmin: float = minf(minf(p0.y, p1.y), minf(p2.y, p3.y))
	var span: float = maxf(hmax - hmin, 0.001)
	for v in [p0, p1, p2, p0, p2, p3]:
		st.set_normal(n)
		var shade := lerpf(0.82, 1.0, clampf((v.y - hmin) / span, 0.0, 1.0))
		st.set_color(Color(shade, shade, shade))
		var u: float = (v.z if horiz else v.x) / p
		st.set_uv(Vector2(u, v.y / p))
		st.add_vertex(v)
	_faces.append(p0); _faces.append(p1); _faces.append(p2)
	_faces.append(p0); _faces.append(p2); _faces.append(p3)

# ---------------------------------------------------------------- 材质

func _material(name: String) -> Material:
	if _mat_cache.has(name):
		return _mat_cache[name]

	# 草地走专用 shader：双尺度 + 37° 旋转去平铺。
	# 单套 UV 平铺在 12 单位周期下，1080 宽能看到 1.4 个周期，
	# 静止画面里能认出「这簇草刚才在那边出现过」。
	if name == "grass":
		var sm := ShaderMaterial.new()
		sm.shader = load("res://assets/shaders/grass_ground.gdshader")
		sm.set_shader_parameter("albedo_tex", load(TEX[name]))
		var gn: String = String(TEX[name]).replace(".png", "_n.png")
		if ResourceLoader.exists(gn):
			sm.set_shader_parameter("normal_tex", load(gn))
		else:
			sm.set_shader_parameter("normal_strength", 0.0)
		_mat_cache[name] = sm
		return sm

	var m := StandardMaterial3D.new()
	# 地面贴图是 1024px 摄影材质，1:1 映射屏幕像素。
	# NEAREST 在 40° 斜面上会采样到亚像素位置，高频细节直接变锯齿闪烁；
	# LINEAR + Mipmap 才是视频里那种「厚涂、柔和、不扎眼」的读法。
	# 像素感交给角色和草面片，地面不需要靠硬采样维持像素味。
	# ANISOTROPIC：40° 俯视时贴图长轴被压缩约 0.77 倍，各向同性采样会
	# 按最差方向整体模糊，远处地面糊成一片。手册把这条列为「必开」，
	# 效果是「近处依然清楚、远处不过度糊」。
	m.texture_filter = BaseMaterial3D.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS_ANISOTROPIC
	m.cull_mode = BaseMaterial3D.CULL_DISABLED
	m.roughness = 1.0
	m.specular_mode = BaseMaterial3D.SPECULAR_DISABLED
	m.vertex_color_use_as_albedo = true   # 顶点色承担「每格微差 + 墙脚 AO」
	if name == "water":
		# 水面走专用 shader：受光 + 波纹法线 + 高光 + 岸边渐深 + 流动。
		# 之前是 UNSHADED 贴图（完全不受光），是一块死气沉沉的青色贴片。
		var wm := ShaderMaterial.new()
		wm.shader = load("res://assets/shaders/water.gdshader")
		_mat_cache[name] = wm
		return wm
	elif name == "wall" or name == "rail":
		m.albedo_texture = load(TEX[name])
		m.uv1_scale = Vector3(1, 1, 1)
	else:
		m.albedo_texture = load(TEX[name])

	# 法线贴图：把「平涂」变成「有凹凸」。石板缝凹下去、草叶凸起来，
	# 斜射光扫过时边缘会亮一条，这是 HD-2D 地面体积感的主要来源。
	if name != "water":
		# 法线文件名要跟着 albedo 的真实文件名走（grass_wild_n.png），
		# 不能用材质键名拼（grass_n.png）—— 之前就是这里拼错，
		# 导致所有地块的 normal_texture 都 load 失败，法线从没生效过。
		var np: String = String(TEX[name]).replace(".png", "_n.png")
		if ResourceLoader.exists(np):
			m.normal_enabled = true
			m.normal_texture = load(np)
			m.normal_scale = 1.0

	_mat_cache[name] = m
	return m


## 设置草地 shader 的 detail 强度（--detail=N 用）。
## 必须在地形 build 之后调用 —— 此时 _mat_cache 里才有草地材质。
func set_grass_detail(strength: float) -> void:
	if not _mat_cache.has("grass"):
		return
	var sm: ShaderMaterial = _mat_cache["grass"]
	sm.set_shader_parameter("detail_strength", strength)
	print("[Grass] detail_strength = %.2f" % strength)

# ---------------------------------------------------------------- 查询

func cell_height(x: int, y: int) -> float:
	var ch := _corners(x, y)
	return (float(ch[0]) + float(ch[1]) + float(ch[2]) + float(ch[3])) * 0.25


# ---------------------------------------------------------------- 外延裙边
## 裙边统一铺在 SKIRT_LEVEL，与地图内低地齐平：
## 这样裙边彼此之间没有高度差，不会出现"草地裙边 2.5 / 水面裙边 -0.12"之间的空洞。
## 与地图内的高差由 _wall_dir 的边界墙封住。

func _skirt() -> void:
	for x in map.w:
		_skirt_edge(x, 0, Vector2i(0, -1))
		_skirt_edge(x, map.h - 1, Vector2i(0, 1))
	for y in map.h:
		_skirt_edge(0, y, Vector2i(-1, 0))
		_skirt_edge(map.w - 1, y, Vector2i(1, 0))
	_corner_skirt(0, 0, -1, -1)
	_corner_skirt(map.w - 1, 0, 1, -1)
	_corner_skirt(0, map.h - 1, -1, 1)
	_corner_skirt(map.w - 1, map.h - 1, 1, 1)

func _skirt_edge(x: int, y: int, d: Vector2i) -> void:
	if map.surface_at(x, y) == "void":
		return
	var h := SKIRT_LEVEL
	var quad: Array
	if d.x == -1:
		quad = [Vector3(0, h, y), Vector3(-SKIRT, h, y),
				Vector3(-SKIRT, h, y + 1), Vector3(0, h, y + 1)]
	elif d.x == 1:
		quad = [Vector3(map.w, h, y), Vector3(map.w + SKIRT, h, y),
				Vector3(map.w + SKIRT, h, y + 1), Vector3(map.w, h, y + 1)]
	elif d.y == -1:
		quad = [Vector3(x, h, 0), Vector3(x + 1, h, 0),
				Vector3(x + 1, h, -SKIRT), Vector3(x, h, -SKIRT)]
	else:
		quad = [Vector3(x, h, map.h), Vector3(x + 1, h, map.h),
				Vector3(x + 1, h, map.h + SKIRT), Vector3(x, h, map.h + SKIRT)]
	_quad(quad[0], quad[1], quad[2], quad[3], Vector3.UP, "grass")

func _corner_skirt(x: int, y: int, sx: int, sy: int) -> void:
	if map.surface_at(x, y) == "void":
		return
	var h := SKIRT_LEVEL
	var x0: float = -SKIRT if sx < 0 else float(map.w)
	var x1: float = 0.0 if sx < 0 else float(map.w) + SKIRT
	var z0: float = -SKIRT if sy < 0 else float(map.h)
	var z1: float = 0.0 if sy < 0 else float(map.h) + SKIRT
	var pts := [Vector3(x0, h, z0), Vector3(x1, h, z0), Vector3(x1, h, z1), Vector3(x0, h, z1)]
	_quad(pts[0], pts[1], pts[2], pts[3], Vector3.UP, "grass")
