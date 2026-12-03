// 3D 扫描草丛（MultiMesh）：风摆 + 踩踏 + 防黑边。
//
// 全部按《HD-2D 高画质材质避坑手册》第 1 节「3D 扫描草丛避坑」实现。
// 手册列了四条，每一条都对应一个上屏就能看见的故障：
//
// 1. **用 VERTEX.y 而不是 UV.y 驱动风摆**。
//    多行植物扫描图集的 UV.y 不是草高（图集里一丛草可能只占一行像素），
//    拿 UV.y 当高度，风吹时整丛会像一块板一样平移，不是草尖在弯。
//
// 2. **反预乘防黑边**。
//    黑底透贴的树叶/草叶，边缘像素是「半透明 + 纯黑」，mipmap 一平均，
//    边缘就渗出一圈黑。raw / max(a, 0.42) 把颜色除以透明度还原，
//    再配 ALPHA_SCISSOR_THRESHOLD，边缘才是干净的。
//
// 3. **背面法线覆写为朝上的地形法线**。
//    交叉面片的背面在逆光时会整片死黑。把法线按「朝上 + 随风微倾」写死，
//    背面也能吃到环境光；再叠一点 BACKLIGHT 模拟叶片透光。
//
// 4. **踩踏**。角色走过时把草往四周推开并压低，用世界坐标算距离。

shader_type spatial;
render_mode cull_disabled, depth_prepass_alpha;

uniform sampler2D albedo_tex : source_color, filter_linear_mipmap_anisotropic, repeat_disable;
uniform sampler2D normal_tex : hint_normal, filter_linear_mipmap_anisotropic, repeat_disable;

// 这个变体的原始高度（模型空间），用来把 VERTEX.y 归一成 0..1。
// 4 个变体高度不同（0.14~0.32），必须逐个传，否则矮丛会整丛当草尖摆。
uniform float target_h = 0.30;

uniform float sway_strength = 0.055;
uniform float sway_speed = 1.3;
uniform vec3 wind_dir = vec3(0.82, 0.0, 0.57);

uniform vec3 player_pos = vec3(0.0, -999.0, 0.0);
uniform float push_radius = 0.62;
uniform float push_strength = 0.30;

varying float v_h;

void vertex() {
	// 手册第 1 条：局部顶点高度，不是 UV.y。
	float k = clamp(VERTEX.y / target_h, 0.0, 1.0);
	v_h = k;

	vec3 wpos = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	// 相位用世界坐标，整片草才不会「齐步走」
	float phase = wpos.x * 0.73 + wpos.z * 0.91;
	float t = TIME * sway_speed;
	// 两个不同频率叠加：单一正弦看起来像机器摆，叠一层才像风
	float s = sin(t + phase) * 0.68 + sin(t * 1.83 + phase * 1.37) * 0.32;

	// k² 权重：根部不动，越靠梢摆得越多
	float bend = k * k;
	VERTEX.xz += normalize(wind_dir.xz) * sway_strength * bend * s;

	// 踩踏：把草往外推 + 压低
	vec2 d = wpos.xz - player_pos.xz;
	float dist = length(d);
	float push = smoothstep(push_radius, 0.0, dist);
	if (push > 0.001) {
		VERTEX.xz += normalize(d + vec2(0.0001)) * push_strength * push * k;
		VERTEX.y -= 0.09 * push * k;
	}
}

void fragment() {
	vec4 tex = texture(albedo_tex, UV);

	// 手册第 2 条（反预乘）**不适用这个模型**，实测贴图是直通 alpha：
	// alpha 0.2~0.35 的像素 rgb 均值 0.59，比不透明区（0.37）还亮。
	// 再除以 0.42 就是放大 2.4 倍，草穗直接变成荧光黄点撒满草地。
	// 反预乘只对「黑底 + 无 alpha」的透贴有效，这里必须原样采样。
	vec3 c = tex.rgb;

	// 去草穗：图集里抽穗的部分是亮黄（实测 RGB≈205,195,46），
	// 缩到 0.7 单位后变成一颗颗亮黄点，整片草地像撒了油菜籽。
	// 只压红通道没用（R=G 仍然是黄），必须同时把 B 抬起来、再把亮度压下去。
	// yellowness = 「R、G 都明显高于 B」的程度，只命中穗，不动正常草叶。
	float yellowness = clamp((min(c.r, c.g) - c.b) * 2.2, 0.0, 1.0);
	c.r = mix(c.r, c.g * 0.74, yellowness);
	c.b = mix(c.b, c.g * 0.86, yellowness);
	c *= mix(1.0, 0.58, yellowness);

	// 整体往正绿偏：扫描草的黄绿和地面贴图的深橄榄绿不是一个色系，
	// 并排看就是「两批草」。用亮度做基准重组一次色相，绿得更"冷"一点。
	float cl = dot(c, vec3(0.30, 0.59, 0.11));
	c = mix(c, vec3(cl) * vec3(0.82, 1.00, 0.74), 0.34);

	ALBEDO = c * COLOR.rgb;
	ALPHA = tex.a;
	ALPHA_SCISSOR_THRESHOLD = 0.34;

	// 手册第 3 条：法线覆写为朝上 + 随风微倾，背面不吃死黑。
	// 注意 fragment 里的 NORMAL 是**世界空间**，不是切线空间 ——
	// 之前把切线空间的 (0,0,1) 当成世界法线赋进去，等于所有草叶朝北，
	// 光从哪来都不对。这里直接给世界朝上，并按时间微倾。
	float ph = UV.x * 6.2831;
	NORMAL = normalize(vec3(
		sin(TIME * 0.9 + ph) * 0.10,
		1.0,
		cos(TIME * 1.1 + ph) * 0.08));

	// 叶片透光：只给一点点，而且用绿而不是暖黄。
	// 原来给 0.30/0.26/0.10 的暖黄，叶尖的透光叠成一颗颗亮黄点，
	// 缩到 0.7 单位后整片草地看着像撒了油菜籽 —— 黄点是这么来的，
	// 不是贴图里有花（贴图去黄后照样亮，说明亮的是透光不是底色）。
	BACKLIGHT = vec3(0.06, 0.09, 0.03) * (0.3 + 0.7 * v_h);

	ROUGHNESS = 0.92;
	SPECULAR = 0.0;
}
