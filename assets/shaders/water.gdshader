shader_type spatial;
render_mode specular_schlick_ggx, cull_disabled;

// HD-2D 水面：受光 + 程序波纹法线 + 高光 + 岸边渐深 + 轻微流动。
// 之前水面走 UNSHADED（完全不受光），是一块死气沉沉的青色贴片。
// 这里改回受光（PBR），用两层波纹叠加出「活水」的法线扰动，
// 斜射阳光扫过时高光会随波纹闪动 —— 这是参考图里「水塘有反光」的来源。

// 基础水色（深青绿，暖调场景里纯蓝最跳，压成闷青）
uniform vec3 deep_color : source_color = vec3(0.16, 0.30, 0.30);
uniform vec3 shallow_color : source_color = vec3(0.26, 0.46, 0.42);
uniform float depth_falloff : hint_range(0.0, 2.0) = 0.5;

// 波纹参数
uniform float wave_scale : hint_range(0.0, 40.0) = 9.0;
uniform float wave_strength : hint_range(0.0, 2.0) = 0.6;
uniform float wave_speed : hint_range(0.0, 2.0) = 0.35;

uniform float specular_strength : hint_range(0.0, 2.0) = 1.2;
uniform float roughness : hint_range(0.0, 1.0) = 0.15;

// 岸边渐深：用世界坐标算到岸边的距离很复杂，这里用「离地图边缘的距离」
// 做一个近似的渐深 —— 让水面中央略亮、四周略深，读成「水体有深度」。

varying vec3 v_world;

void vertex() {
	v_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

// 简易 2D 值噪声
float hash21(vec2 p) {
	p = fract(p * vec2(123.34, 456.21));
	p += dot(p, p + 45.32);
	return fract(p.x * p.y);
}

float vnoise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	float a = hash21(i);
	float b = hash21(i + vec2(1.0, 0.0));
	float c = hash21(i + vec2(0.0, 1.0));
	float d = hash21(i + vec2(1.0, 1.0));
	return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
}

// fbm：多 octave 值噪声，输出 0..1。octave 越多、persistence 越高，纹理越碎。
float fbm(vec2 p) {
	float n = 0.0;
	float a = 0.5;
	for (int i = 0; i < 4; i++) {
		n += a * vnoise(p);
		p = p * 2.0 + vec2(1.7, 9.2);
		a *= 0.5;
	}
	return n;
}

void fragment() {
	vec2 w = v_world.xz;
	float t = TIME * wave_speed;

	// 波纹：fbm 多 octave，得到有层次的碎波。两个方向错开采样做交叉波纹。
	float n1 = fbm(w * wave_scale + vec2(t, t * 0.6));
	float n2 = fbm(w * wave_scale * 1.9 - vec2(t * 0.5, t));
	float n = (n1 + n2) * 0.5;

	// 法线扰动：从 fbm 梯度估算，保证 y 恒为正
	float e = 0.18;
	float gx = (fbm(w * wave_scale + vec2(e, 0.0) + vec2(t, 0.0)) - fbm(w * wave_scale - vec2(e, 0.0) + vec2(t, 0.0)));
	float gz = (fbm(w * wave_scale + vec2(0.0, e) + vec2(t, 0.0)) - fbm(w * wave_scale - vec2(0.0, e) + vec2(t, 0.0)));
	vec3 N = normalize(vec3(-gx * wave_strength, 1.0, -gz * wave_strength));
	NORMAL = N;

	// 岸边渐深：离地图中心越远越深
	float dist = length(w - vec2(16.5, 9.0));
	float depth = smoothstep(2.0, 14.0, dist) * depth_falloff;
	vec3 col = mix(shallow_color, deep_color, depth);

	// 波纹明暗：fbm 输出已较分散，直接做较强的调制，让波峰亮、波谷暗
	col *= 0.80 + n * 0.45;

	// 波光（阳光反射）：沿一个固定方向（近 -Z 偏 +X，呼应太阳 -42° 方位）的
	// 细碎高光条。取 fbm 的高值做锐化，模拟阳光在水面拉出的亮斑。
	float glitter = fbm(w * 14.0 + vec2(t * 1.4, t));
	glitter = smoothstep(0.62, 0.95, glitter);
	col += vec3(0.30, 0.34, 0.28) * glitter * 0.55;

	ALBEDO = col;
	ROUGHNESS = roughness;
	SPECULAR = specular_strength;
	METALLIC = 0.0;
}
