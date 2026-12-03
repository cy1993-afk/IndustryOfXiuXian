extends Node3D
class_name GrassScatter
## 野草丛散布：用 Poly Haven 的 3D 扫描草簇（`grass_medium_01`）而不是平面 billboard。
##
## 为什么换掉 billboard
## --------------------
## 上一版是 16px 像素草尖贴图贴在 QuadMesh 上，在 1024px 摄影材质的地面上
## 就像「草坪里插了一排排绿色麦穗」：尺度、清晰度、颜色三者全对不上，
## 而且面片没有厚度，斜光下从侧面看是一条纸。
##
## 《HD-2D 高画质材质避坑手册》第 1 节给的做法是「3D 扫描草丛避坑（MultiMesh）」：
##   · 用局部顶点高度 VERTEX.y 驱动风摆与踩踏，**不能用 UV.y**
##     （多行扫描图集的 UV.y 不是草高，直接拿它当高度，风一吹整丛会平移）
##   · 黑底透贴 + mipmap 会在边缘渗黑 → 反预乘 + ALPHA_SCISSOR
##   · 背面发黑 → 法线覆写为朝上的地形法线 + 暖色 backlight
##   · 性能 → 单簇精简、不投阴影、分块 MultiMesh
##
## 这个模型一套 17 个 mesh，实际是 4 种形态 × 3 个尺寸 + 几根零碎杂草。
## 只取 tall_a / mid_a / small_a / tall_b 四种（290~2287 面），
## 其余 large_a 是 6422 面，400 多格撒下去就是几十万面，太贵。

const ENABLED := false
## 2026-12-04 彻底关闭：用户要的草地是「手绘晕染色块」风格（参考暖雪/手绘 HD-2D），
## 草地上不要任何立体小草。这 670 丛 3D 扫描草（grass_medium_01）在画面上是
## 「一撮撮竖起来的小草」，正是用户反复说的「不希望草地上有多的小草」的来源。
## 地表贴图已换成手绘色块 + 平缓法线，草的立体感完全不需要。
## 文件保留（含风摆/踩踏/去草穗那套已验证的 shader），将来若要「草地长草」随时可开回。

const GLTF := "res://assets/models/grass_medium_01/grass_medium_01_1k.gltf"
const SHADER := "res://assets/shaders/grass_tuft3d.gdshader"

# 取哪几个 mesh 做变体。注释里是实测尺寸与面数。
## tall_a / tall_b 是「高瘦 + 抽穗」的野草，在缩放到 0.7 单位后，
## 草穗变成一颗颗均匀撒开的黄点，像在草地上撒了油菜籽，非常扎眼。
## 改用不带穗的中矮变体，草穗另外单独做点缀。
const VARIANTS := [
	"grass_medium_01_mid_a_LOD0",     # 0.22×0.22×0.22  2287 面  中等
	"grass_medium_01_mid_b_LOD0",     # 0.19×0.18×0.20  1257 面
	"grass_medium_01_small_a_LOD0",   # 0.18×0.14×0.16   833 面  矮小
	"grass_medium_01_small_b_LOD0",   # 0.17×0.10×0.19   653 面
]

const DENSITY := 1.8          # 每格平均丛数。2.4 时草穗截面积太多，整片发花
const SCALE_MIN := 1.9        # 模型本身 0.32 高，×2 到角色小腿，×2.6 到膝盖
const SCALE_MAX := 2.9

var player: Node3D = null
var _mats: Array[ShaderMaterial] = []


func build(map: ColorMap, terrain: TerrainBuilder, p_player: Node3D = null) -> void:
	player = p_player
	if not ENABLED:
		print("[Grass] 已关闭（ENABLED = false），地面只用贴图出草")
		return

	var variants := _load_variants()
	if variants.is_empty():
		push_error("[Grass] 加载 %s 失败" % GLTF)
		return

	var rng := RandomNumberGenerator.new()
	rng.seed = 20261204

	# 每个变体一份 transform/color 列表，撒完再一次性建 MultiMesh。
	var buckets: Array = []
	for _v in variants.size():
		buckets.append({"xf": [], "col": []})

	for y in map.h:
		for x in map.w:
			if map.surface_at(x, y) != "grass":
				continue
			var h := terrain.cell_height(x, y)
			# 疏密：三个不同方向的正弦叠加，产生「成团」而不是「斜条纹」。
			# sin(x+y) 这类斜向单频是有方向性的，上屏就是一排排斜向密草带。
			var low := 0.5 \
				+ 0.20 * sin(float(x) * 0.41) \
				+ 0.20 * sin(float(y) * 0.53) \
				+ 0.16 * sin(float(x) * 0.77) * sin(float(y) * 0.31)
			var hi := float(absi(hash(Vector2i(x, y))) % 1000) / 1000.0
			var nz := clampf(low * 0.62 + hi * 0.38, 0.0, 1.0)
			var target := DENSITY * (0.55 + 0.90 * nz)
			# 田边加密：田块与草地是硬切边，靠草长过去把直线打散
			for d in [Vector2i(1, 0), Vector2i(-1, 0), Vector2i(0, 1), Vector2i(0, -1)]:
				if map.surface_at(x + d.x, y + d.y) == "farm":
					target *= 1.35
					break
			var n := int(target)
			if rng.randf() < target - float(n):
				n += 1

			for _i in n:
				var vi := rng.randi_range(0, variants.size() - 1)
				var v: Dictionary = variants[vi]
				var sc := rng.randf_range(SCALE_MIN, SCALE_MAX)
				# mesh 的原点不一定在底部中心，用 aabb 偏移修正，
				# 否则草丛会「陷进地里」或「浮在半空」。
				var off: Vector3 = v["offset"]
				var t := Transform3D()
				t = t.rotated(Vector3.UP, rng.randf_range(0.0, TAU))
				t = t.scaled(Vector3(sc, sc, sc))
				t.origin = Vector3(
					x + rng.randf_range(0.1, 0.9),
					h - 0.02,
					y + rng.randf_range(0.1, 0.9)) - off * sc
				buckets[vi]["xf"].append(t)
				# 每丛一点明暗差，打散「一片草一个色」。压暗是必须的：
				# 草比地面亮就会「跳」出来，一片绿色补丁感就是这么来的。
				# 压暗到地面亮度以下。3D 草的受光面比贴图地面亮，
				# 不压就会浮在地表上，一片"绿色补丁"感就是这么来的。
				var b := rng.randf_range(0.58, 0.78)
				buckets[vi]["col"].append(Color(b, b, b))

	var total := 0
	for vi in variants.size():
		var v: Dictionary = variants[vi]
		var xfs: Array = buckets[vi]["xf"]
		if xfs.is_empty():
			continue
		total += xfs.size()

		var mm := MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.use_colors = true
		mm.mesh = v["mesh"]
		mm.instance_count = xfs.size()
		for i in xfs.size():
			mm.set_instance_transform(i, xfs[i])
			mm.set_instance_color(i, buckets[vi]["col"][i])

		var mmi := MultiMeshInstance3D.new()
		mmi.name = "Grass%d" % vi
		mmi.multimesh = mm
		# 草丛不投阴影：几百丛的阴影视锥开销很大，手册也明确写了这一条。
		mmi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF

		var mat := ShaderMaterial.new()
		mat.shader = load(SHADER)
		mat.set_shader_parameter("albedo_tex", v["albedo"])
		mat.set_shader_parameter("normal_tex", v["normal"])
		# 每个变体高度不同，归一化草高必须逐个传，否则矮丛会被整丛当草尖摆
		mat.set_shader_parameter("target_h", v["height"])
		_mats.append(mat)
		mmi.material_override = mat
		add_child(mmi)

	print("[Grass] 3D 扫描草 %d 丛 / %d 种变体（%d 格草地）" % [total, variants.size(), _grass_cells(map)])


## 从 gltf 里挑出需要的 mesh，并算出「原点归到底部中心」所需的偏移。
func _load_variants() -> Array:
	var ps: PackedScene = load(GLTF)
	if ps == null:
		return []
	var root: Node = ps.instantiate()
	var out: Array = []
	for vname in VARIANTS:
		var mi := root.find_child(vname, true, false) as MeshInstance3D
		if mi == null:
			push_warning("[Grass] 找不到 mesh " + vname)
			continue
		var aabb: AABB = mi.mesh.get_aabb()
		var off := Vector3(aabb.get_center().x, aabb.position.y, aabb.get_center().z)
		var base := mi.get_active_material(0) as BaseMaterial3D
		out.append({
			"mesh": mi.mesh,
			"offset": off,
			"height": aabb.size.y,
			"albedo": base.albedo_texture if base else null,
			"normal": base.normal_texture if base else null,
		})
	root.free()
	return out


func _grass_cells(map: ColorMap) -> int:
	var n := 0
	for y in map.h:
		for x in map.w:
			if map.surface_at(x, y) == "grass":
				n += 1
	return n


func _process(_delta: float) -> void:
	if player == null:
		return
	for m in _mats:
		m.set_shader_parameter("player_pos", player.global_position)
