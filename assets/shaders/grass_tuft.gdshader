shader_type spatial;
render_mode cull_disabled, depth_draw_opaque, diffuse_lambert;

// 野草丛 billboard。
// 三个关键点，缺一个就「像纸片」：
//   1. Y 轴 billboard —— 草永远竖直、只绕 Y 转向相机，不会随俯角躺倒
//   2. VERTEX.y 驱风 —— 草尖摆幅大、根部不动，否则整丛平移像果冻
//   3. 穹顶法线 —— 法线朝上偏，斜光下不会整片死黑或整片过曝

// 图集是 128px/种的抗锯齿写实草簇，必须线性采样。
// filter_nearest 会把它重新切回像素尖刺，等于白画。
uniform sampler2D tex : source_color, filter_linear, repeat_disable;
uniform float atlas_cols = 4.0;   // 图集横排 4 种草，INSTANCE_CUSTOM.x 选列
uniform float wind_amp = 0.08;
uniform float wind_speed = 1.7;
uniform vec3 player_pos = vec3(0.0);
uniform float push_radius = 0.8;
uniform float push_strength = 0.30;

varying float v_atlas_col;   // 图集列号（INSTANCE_CUSTOM 只能在 vertex 读）

void vertex() {
	v_atlas_col = floor(INSTANCE_CUSTOM.x);

	// ---- Y 轴 billboard：只保留实例的位置与缩放，丢弃旋转 ----
	vec3 s = vec3(
		length(MODEL_MATRIX[0].xyz),
		length(MODEL_MATRIX[1].xyz),
		length(MODEL_MATRIX[2].xyz));
	vec3 cam_to = CAMERA_POSITION_WORLD - MODEL_MATRIX[3].xyz;
	cam_to.y = 0.0;
	if (length(cam_to) < 0.0001) {
		cam_to = vec3(0.0, 0.0, 1.0);
	}
	vec3 right = normalize(cross(vec3(0.0, 1.0, 0.0), normalize(cam_to)));
	vec3 up = vec3(0.0, 1.0, 0.0);
	vec3 fwd = cross(right, up);
	MODELVIEW_MATRIX = VIEW_MATRIX * mat4(
		vec4(right * s.x, 0.0),
		vec4(up * s.y, 0.0),
		vec4(fwd * s.z, 0.0),
		vec4(MODEL_MATRIX[3].xyz, 1.0));

	// ---- 风摆：k = 0 根部 … 1 草尖 ----
	float k = VERTEX.y;
	float phase = MODEL_MATRIX[3].x * 0.8 + MODEL_MATRIX[3].z * 1.1;
	float sway = sin(TIME * wind_speed + phase) * 0.62
	           + sin(TIME * wind_speed * 2.3 + phase * 1.7) * 0.38;
	VERTEX.x += sway * wind_amp * k * k;

	// ---- 实时分草：角色靠近时把草压开 ----
	vec2 d = MODEL_MATRIX[3].xz - player_pos.xz;
	float dist = length(d);
	if (dist < push_radius) {
		float f = 1.0 - dist / push_radius;
		f *= f;
		vec3 dir = normalize(vec3(d.x, 0.0, d.y));
		VERTEX.x += dot(dir, right) * f * push_strength * k;
		VERTEX.y -= f * 0.24 * k;
	}

	// ---- 穹顶法线：朝上偏 82%，留 18% 朝相机，避免完全平光 ----
	NORMAL = normalize(mix(vec3(0.0, 1.0, 0.0), vec3(0.0, 0.0, 1.0), 0.18));
}

void fragment() {
	// 图集采样：v_atlas_col 是 0~3 的列号
	vec2 uv = vec2((UV.x + v_atlas_col) / atlas_cols, UV.y);
	vec4 c = texture(tex, uv);
	ALBEDO = c.rgb * COLOR.rgb;
	ALPHA = c.a;
	ALPHA_SCISSOR_THRESHOLD = 0.5;
	ROUGHNESS = 1.0;
	SPECULAR = 0.0;
}
