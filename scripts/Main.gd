@tool
extends Node3D
## 入口：读色块图 → 建地形 → 放角色 → 架相机
## 运行方式：直接 F5。想看固定机位截图加命令行参数 --shot
## 编辑器里打开 Main.tscn 也能看到地形（只建地形+灯，不建角色），由 editor_preview 控制。

const MAP_PNG := "res://map/farm.png"
const MAP_JSON := "res://map/palette.json"
var ortho_size := 14.0625         # 总高：900/14.0625/16 = 4.0 倍（贴图像素 : 屏幕像素 = 1:4）
var cam_pitch := -40.0

## 编辑器内预览地形（关掉可让编辑器场景保持空壳）
@export var editor_preview := true
var _walk_dir := Vector3(1, 0, 0)
var _sun_energy := 0.95
var _shot_name := "_shot.png"
var _pixel_block := 0.0           # --pixel=N：N 屏幕像素一块，0 = 关闭
var _pixel_palette := 24
var _grass_detail := -1.0         # --detail=N：草地 detail 强度，-1 = 用 shader 默认值
var _no_grass := false            # --nograss：不生成 3D 草丛（对比用）
const CAM_DIST := 20.0

var map: ColorMap
var terrain: TerrainBuilder
var grass: GrassScatter
var player: Player
var cam: Camera3D

@export var spawn_cell := Vector2i(20, 9)

func _ready() -> void:
	if Engine.is_editor_hint():
		_build_editor_preview()
		return

	for a in OS.get_cmdline_user_args():
		if a.begins_with("--sun="):
			_sun_energy = float(a.split("=")[1])
		if a.begins_with("--size="):
			ortho_size = float(a.split("=")[1])
		if a.begins_with("--out="):
			_shot_name = a.split("=")[1]
		if a.begins_with("--pixel="):
			_pixel_block = float(a.split("=")[1])
		if a.begins_with("--pal="):
			_pixel_palette = int(a.split("=")[1])
		if a.begins_with("--detail="):
			_grass_detail = float(a.split("=")[1])
		if a == "--nograss":
			_no_grass = true
		if a.begins_with("--pitch="):
			cam_pitch = float(a.split("=")[1])
		if a.begins_with("--spawn="):
			var pv := a.split("=")[1].split(",")
			spawn_cell = Vector2i(int(pv[0]), int(pv[1]))
		if a.begins_with("--dir="):
			var v := a.split("=")[1]
			var sgn := -1.0 if v.ends_with("-") else 1.0
			var ax := v.substr(0, 1)
			if ax == "x":
				_walk_dir = Vector3(sgn, 0, 0)
			else:
				_walk_dir = Vector3(0, 0, sgn)
	map = ColorMap.load_map(MAP_PNG, MAP_JSON)
	if map.w == 0:
		push_error("色块图没读到，检查 res://map/farm.png 是否存在")
		return

	terrain = TerrainBuilder.new()
	terrain.name = "Terrain"
	add_child(terrain)
	terrain.build(map)
	if _grass_detail >= 0.0:
		terrain.set_grass_detail(_grass_detail)

	_setup_environment()
	_setup_light()
	_spawn_player()
	_setup_camera()
	_setup_grass()
	_setup_hud()
	if _pixel_block >= 2.0:
		_setup_pixelate(_pixel_block)
	if "--boxtest" in OS.get_cmdline_user_args():
		var mi := MeshInstance3D.new()
		var bm := BoxMesh.new()
		bm.size = Vector3(2, 2, 2)
		mi.mesh = bm
		mi.position = Vector3(15, 4, 10)
		add_child(mi)

	if "--walk" in OS.get_cmdline_user_args():
		_walk_test()
	if "--shot" in OS.get_cmdline_args() or "--shot" in OS.get_cmdline_user_args():
		_take_shot()

## ---------------------------------------------------------------- 编辑器预览
## 地形原本只在运行时的 _ready 里编译，编辑器里打开场景是一片空白。
## 这里在编辑器模式下也建一份（只建地形 + 一盏灯），做到改图即所见。
## 角色、HUD、相机、截图/行走测试一律不建，避免污染编辑器。

func _build_editor_preview() -> void:
	# 脚本保存 / 场景重进都会重跑 _ready，先把上一次的预览清掉，否则会层层叠加
	for c in get_children():
		if c.has_meta("editor_preview"):
			remove_child(c)
			c.free()

	if not editor_preview:
		return

	map = ColorMap.load_map(MAP_PNG, MAP_JSON)
	if map.w == 0:
		push_warning("[Preview] 色块图没读到：" + MAP_PNG)
		return

	var root := Node3D.new()
	root.name = "EditorPreview"
	root.set_meta("editor_preview", true)

	terrain = TerrainBuilder.new()
	terrain.name = "Terrain"
	root.add_child(terrain)
	# root 尚未进树，这里 add_child 不会撞上编辑器的 "busy setting up children"
	terrain.build(map, false)

	var sun := DirectionalLight3D.new()
	sun.name = "Sun"
	sun.rotation_degrees = Vector3(-38, -42, 0)
	sun.light_color = Color(1.0, 0.88, 0.66)
	sun.light_energy = 0.95
	sun.shadow_enabled = true
	root.add_child(sun)

	# 草丛：编辑器里也撒，改图后 F5 前就能判断密度
	var g := GrassScatter.new()
	g.name = "Grass"
	g.set_meta("editor_preview", true)
	root.add_child(g)
	g.build(map, terrain)

	# 角色占位：只显示站位与比例，不可操作。按 F5 运行才是真正可控的角色。
	var ghost := _make_ghost()
	if ghost:
		root.add_child(ghost)

	add_child.call_deferred(root)   # 延迟挂载，避开编辑器建树期
	print("[Preview] 编辑器预览已生成：%d 格，%d 面（人物为占位，按 F5 才能操作）" % [
		map.w * map.h, terrain.face_count()])


## 编辑器里的角色占位：一张 idle 帧的 billboard，参数与 Player.gd 保持一致
func _make_ghost() -> AnimatedSprite3D:
	var tex := load("res://assets/char/zayi/idle_down_0.png") as Texture2D
	if tex == null:
		return null
	var sf := SpriteFrames.new()
	sf.add_frame("default", tex)
	var s := AnimatedSprite3D.new()
	s.name = "PlayerGhost"
	s.sprite_frames = sf
	s.pixel_size = 1.0 / 16.0
	s.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	s.centered = true
	s.offset = Vector2(0, 18.5)   # 与 Player.gd 的 FOOT_SINK_PX 保持一致
	s.texture_filter = BaseMaterial3D.TEXTURE_FILTER_NEAREST
	s.alpha_cut = SpriteBase3D.ALPHA_CUT_DISCARD
	s.shaded = false
	var cell := spawn_cell
	var surf := map.surface_at(cell.x, cell.y)
	if surf == "water" or surf == "void":
		cell = map.find_spawn()
	s.position = Vector3(cell.x + 0.5, terrain.cell_height(cell.x, cell.y), cell.y + 0.5)
	s.play("default")
	return s


func _setup_environment() -> void:
	var we := WorldEnvironment.new()
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color(0.09, 0.10, 0.13)
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	# 环境光偏暖灰而不是冷蓝：冷环境光会把摄影材质压成「阴天水泥地」，
	# 商业 HD-2D 的地面几乎都是暖光下的暖灰。
	# 2026-12-04 进一步压蓝：贴图上 B=45 的暖黄绿，经环境光 B=0.62 一乘，
	# 实机 B 涨到 105，暖色全被冲淡。B 压到 0.55，让草地实机也保持暖。
	env.ambient_light_color = Color(0.66, 0.62, 0.50)
	env.ambient_light_energy = 0.30
	env.ssao_enabled = true
	env.ssao_intensity = 1.6
	# FILMIC 比 LINEAR 更耐压：高光滚降、暗部不死，地面才有「厚涂」感
	env.tonemap_mode = Environment.TONE_MAPPER_FILMIC
	env.tonemap_exposure = 0.82
	# 雾：这是「远景不刺眼、整体成一块」的关键。没有雾，每个色块都跳出来
	env.fog_enabled = true
	env.fog_mode = Environment.FOG_MODE_DEPTH
	env.fog_light_color = Color(0.52, 0.52, 0.46)
	env.fog_light_energy = 0.9
	env.fog_density = 0.012
	env.fog_sky_affect = 0.0
	env.fog_aerial_perspective = 0.0
	we.environment = env
	add_child(we)

func _setup_light() -> void:
	var sun := DirectionalLight3D.new()
	sun.name = "Sun"
	sun.rotation_degrees = Vector3(-38, -42, 0)
	sun.light_color = Color(1.0, 0.88, 0.66)
	sun.light_energy = _sun_energy
	sun.shadow_enabled = true
	sun.directional_shadow_mode = DirectionalLight3D.SHADOW_PARALLEL_4_SPLITS
	sun.directional_shadow_max_distance = 40.0
	sun.shadow_bias = 0.05
	sun.shadow_normal_bias = 1.0
	sun.shadow_opacity = 0.78
	sun.shadow_blur = 1.2
	add_child(sun)
	print("[Light] shadow=%s mode=%d dist=%.1f  atlas=%s  filter=%s" % [sun.shadow_enabled, sun.directional_shadow_mode, sun.directional_shadow_max_distance, ProjectSettings.get_setting("rendering/lights_and_shadows/directional_shadow/size"), ProjectSettings.get_setting("rendering/lights_and_shadows/directional_shadow/soft_shadow_filter_quality")])

func _spawn_player() -> void:
	var cell := spawn_cell
	if map.surface_at(cell.x, cell.y) == "water" or map.surface_at(cell.x, cell.y) == "void":
		cell = map.find_spawn()
	var h := terrain.cell_height(cell.x, cell.y)
	player = Player.new()
	player.name = "Player"
	player.position = Vector3(cell.x + 0.5, h + 0.60, cell.y + 0.5)
	add_child(player)

func _setup_grass() -> void:
	if _no_grass:
		print("[Grass] --nograss：跳过 3D 草丛")
		return
	grass = GrassScatter.new()
	grass.name = "Grass"
	add_child(grass)
	grass.build(map, terrain, player)

func _setup_camera() -> void:
	cam = Camera3D.new()
	cam.name = "Camera"
	cam.projection = Camera3D.PROJECTION_ORTHOGONAL
	cam.size = ortho_size
	cam.near = 0.05
	cam.far = 200.0
	cam.rotation_degrees = Vector3(cam_pitch, 0, 0)
	var fwd := Vector3(0, sin(deg_to_rad(cam_pitch)), -cos(deg_to_rad(cam_pitch)))
	cam.position = player.position - fwd * CAM_DIST
	add_child(cam)
	cam.make_current()

func _process(delta: float) -> void:
	if cam == null or player == null:
		return
	var fwd := Vector3(0, sin(deg_to_rad(cam_pitch)), -cos(deg_to_rad(cam_pitch)))
	var target := player.position - fwd * CAM_DIST
	cam.position = cam.position.lerp(target, clampf(delta * 6.0, 0.0, 1.0))


# ---------------------------------------------------------------- 运行时调试键
## F1 打印玩家与脚下格子信息    F2 改完 farm.png 后热重建地形
## F3 循环机位（40° / 90° / 20°）  F4 开关阴影    F5 保留给编辑器（重跑场景）

func _unhandled_input(e: InputEvent) -> void:
	if not (e is InputEventKey) or not e.pressed or e.echo:
		return
	match (e as InputEventKey).keycode:
		KEY_F1:
			_debug_dump()
		KEY_F2:
			_rebuild_terrain()
		KEY_F3:
			_cycle_pitch()
		KEY_F4:
			_toggle_shadows()
		KEY_F11:
			var w := get_window()
			w.mode = Window.MODE_WINDOWED if w.mode == Window.MODE_FULLSCREEN else Window.MODE_FULLSCREEN
		KEY_ESCAPE:
			get_tree().quit()


func _debug_dump() -> void:
	if player == null or map == null:
		return
	var p := player.position
	var cx := int(floor(p.x))
	var cy := int(floor(p.z))
	print("──────── 调试快照 ────────")
	print("玩家世界坐标 : (%.2f, %.2f, %.2f)" % [p.x, p.y, p.z])
	print("脚下格       : (%d, %d)  surface=%s  level=%d  顶面高=%.2f" % [
		cx, cy, map.surface_at(cx, cy), map.level_at(cx, cy),
		terrain.cell_height(cx, cy)])
	print("落地状态     : floor=%s  velocity=(%.2f, %.2f, %.2f)" % [
		player.is_on_floor(), player.velocity.x, player.velocity.y, player.velocity.z])
	print("地形         : %d 格  %d 三角面" % [map.w * map.h, terrain.face_count()])
	print("相机         : ortho=%.4f  pitch=%.0f°  fps=%d" % [
		cam.size, cam_pitch, Engine.get_frames_per_second()])


func _rebuild_terrain() -> void:
	if terrain == null:
		return
	var p := player.position if player else Vector3.ZERO
	remove_child(terrain)
	terrain.queue_free()
	terrain = TerrainBuilder.new()
	terrain.name = "Terrain"
	add_child(terrain)
	map = ColorMap.load_map(MAP_PNG, MAP_JSON)
	terrain.build(map)
	# 玩家可能站在被删掉的格子上，重新贴地
	if player:
		var cx := int(floor(p.x))
		var cy := int(floor(p.z))
		player.position = Vector3(p.x, terrain.cell_height(cx, cy) + 0.60, p.z)
		player.velocity = Vector3.ZERO
	if grass:
		grass.queue_free()
		grass = null
		_setup_grass()
	print("[F2] 地形已重建：%d 格 %d 面" % [map.w * map.h, terrain.face_count()])


func _cycle_pitch() -> void:
	cam_pitch = -90.0 if is_equal_approx(cam_pitch, -40.0) else (-20.0 if is_equal_approx(cam_pitch, -90.0) else -40.0)
	if cam:
		cam.rotation_degrees = Vector3(cam_pitch, 0, 0)
	print("[F3] 机位俯角 = %.0f°" % cam_pitch)


func _toggle_shadows() -> void:
	var sun := get_node_or_null("Sun") as DirectionalLight3D
	if sun:
		sun.shadow_enabled = not sun.shadow_enabled
		print("[F4] 阴影 = %s" % sun.shadow_enabled)

func _setup_hud() -> void:
	var layer := CanvasLayer.new()
	var label := Label.new()
	label.text = "WASD / 方向键移动    ·    F1 状态  F2 重建地形  F3 机位  F4 阴影  F11 全屏  Esc 退出"
	label.position = Vector2(24, 20)
	label.add_theme_font_size_override("font_size", 20)
	label.add_theme_color_override("font_color", Color(1, 0.93, 0.7))
	label.add_theme_color_override("font_outline_color", Color(0, 0, 0, 0.85))
	label.add_theme_constant_override("outline_size", 6)
	layer.add_child(label)
	add_child(layer)

## ---------------------------------------------------------------- 后处理像素化
## 全屏 ColorRect + 读屏 shader。世界被量化，HUD 在更高的 layer 上，保持清晰。
##
## 块大小必须是 1 texel（这里 = 4 屏幕像素）的整数倍，并且能整除屏幕：
## 1600×900 下可用 4 → 400×225、20 → 80×45、100 → 16×9；
## 12 → 133.33、8 → 112.5 都会切出半行像素，同一张贴图上出现一行粗一行细。
## 不是洁癖 —— 半块行在实测里就是满屏雪花。
##
## 实测结论（2026-12-04）：本工程不适合启用。见 README「后处理像素化实验」。
## 4px 块因屏幕网格与世界 texel 网格不对齐，角色 texel 被切半，反而比原图更糊；
## 20px 块把 16 texel 高的角色压成 3 块，人形消失。中间没有可用档位。

func _setup_pixelate(block_px: float) -> void:
	var sh := load("res://shaders/pixelate_post.gdshader") as Shader
	if sh == null:
		push_warning("[Pixel] shader 没加载到")
		return
	var vp := get_viewport().get_visible_rect().size
	var grid := (vp / block_px).floor()

	var mat := ShaderMaterial.new()
	mat.shader = sh
	mat.set_shader_parameter("grid", grid)
	mat.set_shader_parameter("palette", _pixel_palette)
	mat.set_shader_parameter("strength", 1.0)

	var rect := ColorRect.new()
	rect.name = "PixelateRect"
	rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	rect.material = mat
	rect.position = Vector2.ZERO
	rect.size = vp
	rect.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)

	var layer := CanvasLayer.new()
	layer.name = "Pixelate"
	layer.layer = 0                 # HUD 是 layer 1，所以 UI 不被像素化
	layer.add_child(rect)
	add_child(layer)

	var exact := grid * block_px
	if absf(exact.x - vp.x) > 0.5 or absf(exact.y - vp.y) > 0.5:
		push_warning("[Pixel] 块 %.0fpx 不能整除 %d×%d，会产生半块行（可用 4/20/100）" % [
			block_px, int(vp.x), int(vp.y)])
	print("[Pixel] block=%.0fpx grid=%s palette=%d" % [block_px, str(grid), _pixel_palette])


func _take_shot() -> void:
	await get_tree().create_timer(1.5).timeout
	await RenderingServer.frame_post_draw
	var img := get_viewport().get_texture().get_image()
	var path := ProjectSettings.globalize_path("res://" + _shot_name)
	img.save_png(path)
	print("[Shot] saved ", path)
	get_tree().quit()


func _walk_test() -> void:
	player.auto_dir = _walk_dir
	print("[Walk] start at ", player.position)
	for i in 12:
		await get_tree().create_timer(0.35).timeout
		print("[Walk] t=%.1fs pos=(%.2f, %.2f, %.2f) floor=%s" % [
			(i + 1) * 0.35, player.position.x, player.position.y, player.position.z, player.is_on_floor()])
