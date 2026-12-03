extends CharacterBody3D
class_name Player
## 杂役：八方向移动 + 四向动画，3D 碰撞体 + 2D billboard 精灵（HD-2D 标准做法）

const PIXEL := 1.0 / 16.0
const SPEED := 4.2
const GRAVITY := 26.0
const WALK_FRAMES := 6
const FPS := 10.0
## billboard 是一张竖直面片。俯视 40° 时，它前方（靠相机一侧）的地面、
## 矮石沿会在屏幕上抬高，把脚部像素盖掉 —— 这就是「穿模」的来源。
## 每帧把精灵沿相机方向前推一点，脚就永远压在遮挡物前面；碰撞体不动。
const SPRITE_PUSH := 0.12
## 脚底下沉 1 像素，让人物像是「踩」在地里，而不是悬在地面之上。
const FOOT_SINK_PX := 1.0

var sprite: AnimatedSprite3D
var _facing := "down"
var auto_dir := Vector3.ZERO      # 自动行走测试用

func _ready() -> void:
	up_direction = Vector3.UP
	floor_snap_length = 0.35
	floor_max_angle = deg_to_rad(55.0)
	floor_stop_on_slope = true
	slide_on_ceiling = false

	var col := CollisionShape3D.new()
	var cap := CapsuleShape3D.new()
	cap.radius = 0.26
	cap.height = 1.30
	col.shape = cap
	col.position = Vector3(0, 0.65, 0)
	add_child(col)

	sprite = AnimatedSprite3D.new()
	sprite.sprite_frames = _build_frames()
	sprite.pixel_size = PIXEL
	sprite.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	sprite.centered = true
	sprite.offset = Vector2(0, 19.5 - FOOT_SINK_PX)   # 38~39px 高，脚底贴原点
	sprite.texture_filter = BaseMaterial3D.TEXTURE_FILTER_NEAREST
	sprite.alpha_cut = SpriteBase3D.ALPHA_CUT_DISCARD
	sprite.shaded = false
	# 面片投影是一整块纯黑剪影，俯视下会像一团黑怪趴在角色旁边。
	# 关掉，改用脚下的柔和接触阴影。
	sprite.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	sprite.render_priority = 1
	add_child(sprite)
	sprite.play("idle_down")
	_make_contact_shadow()


## 脚下的软阴影：一张程序生成的径向渐变贴图贴在 y≈0 的地面上。
## 不用真实投影，是为了避开「面片投影 = 黑色剪影」的问题，同时补上接地感。
func _make_contact_shadow() -> void:
	var n := 32
	var img := Image.create_empty(n, n, false, Image.FORMAT_RGBA8)
	for y in n:
		for x in n:
			var u := ((x + 0.5) / n) * 2.0 - 1.0
			var v := ((y + 0.5) / n) * 2.0 - 1.0
			var d := sqrt(u * u + v * v)
			var a := clampf(1.0 - d, 0.0, 1.0)
			a = pow(a, 1.7) * 0.72
			img.set_pixel(x, y, Color(0, 0, 0, a))

	var m := StandardMaterial3D.new()
	m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	m.albedo_texture = ImageTexture.create_from_image(img)
	m.albedo_color = Color(1, 1, 1, 0.85)
	m.texture_filter = BaseMaterial3D.TEXTURE_FILTER_LINEAR
	m.cull_mode = BaseMaterial3D.CULL_DISABLED
	m.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED

	var q := QuadMesh.new()
	q.size = Vector2(0.92, 0.58)
	var mi := MeshInstance3D.new()
	mi.name = "ContactShadow"
	mi.mesh = q
	mi.material_override = m
	mi.rotation_degrees = Vector3(-90, 0, 0)
	mi.position = Vector3(0, 0.012, 0)
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(mi)


## 精灵前推：始终朝相机方向（水平分量）挪 SPRITE_PUSH。
## 相机切到正俯视（F3 → -90°）时水平分量退化为 0，退回 +Z 兜底。
func _process(_delta: float) -> void:
	if sprite == null:
		return
	var push := Vector3(0, 0, 1)
	var c := get_viewport().get_camera_3d()
	if c:
		var f := -c.global_transform.basis.z
		f.y = 0.0
		if f.length_squared() > 0.0001:
			push = -f.normalized()
	sprite.position = push * SPRITE_PUSH

func _build_frames() -> SpriteFrames:
	var sf := SpriteFrames.new()
	sf.remove_animation("default")
	for d in ["down", "left", "right", "up"]:
		sf.add_animation("walk_" + d)
		sf.set_animation_speed("walk_" + d, FPS)
		sf.set_animation_loop("walk_" + d, true)
		for i in WALK_FRAMES:
			var p := "res://assets/char/zayi/walk_%s_%d.png" % [d, i]
			var t := load(p) as Texture2D
			if t:
				sf.add_frame("walk_" + d, t)
		sf.add_animation("idle_" + d)
		sf.set_animation_speed("idle_" + d, 1.0)
		var it := load("res://assets/char/zayi/idle_%s_0.png" % d) as Texture2D
		if it:
			sf.add_frame("idle_" + d, it)
	return sf

func _physics_process(delta: float) -> void:
	var ix := 0.0
	var iz := 0.0
	if Input.is_physical_key_pressed(KEY_A) or Input.is_physical_key_pressed(KEY_LEFT):
		ix -= 1.0
	if Input.is_physical_key_pressed(KEY_D) or Input.is_physical_key_pressed(KEY_RIGHT):
		ix += 1.0
	if Input.is_physical_key_pressed(KEY_W) or Input.is_physical_key_pressed(KEY_UP):
		iz -= 1.0
	if Input.is_physical_key_pressed(KEY_S) or Input.is_physical_key_pressed(KEY_DOWN):
		iz += 1.0

	var dir := Vector3(ix, 0, iz)
	if auto_dir != Vector3.ZERO:
		dir = auto_dir
	if dir.length() > 0.01:
		dir = dir.normalized()
		velocity.x = dir.x * SPEED
		velocity.z = dir.z * SPEED
		if absf(dir.x) > absf(dir.z):
			_facing = "right" if dir.x > 0 else "left"
		else:
			_facing = "down" if dir.z > 0 else "up"
		_play("walk_" + _facing)
	else:
		velocity.x = move_toward(velocity.x, 0, SPEED * 8.0 * delta)
		velocity.z = move_toward(velocity.z, 0, SPEED * 8.0 * delta)
		_play("idle_" + _facing)

	if not is_on_floor():
		velocity.y -= GRAVITY * delta
	elif velocity.y < 0.0:
		velocity.y = -0.5

	move_and_slide()

func _play(anim: String) -> void:
	if sprite.animation != anim:
		sprite.play(anim)
