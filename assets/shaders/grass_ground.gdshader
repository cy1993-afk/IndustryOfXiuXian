// 草地地面：双尺度 37° 旋转去平铺。
//
// 来源：《HD-2D 高画质材质避坑手册》第 1 节。原话是
//   「30m 宽草坪只用单套 UV 平铺，远看全是重复网格」，
// 解法是两层不同尺度、其中一层旋转 37°，再用低频噪声掩码混合。
//
// 为什么是 37° 而不是 45°/90°：旋转 90° 只换方向不换相位，人眼依然能对上
// 同一批草叶；37° 是不可公度的角度，两层纹理的条纹永远对不齐，重复感才真正消失。
// 这也是它被反复引用的原因。
//
// 为什么用 UV 而不是 world：TerrainBuilder 已经把 UV 算成 world / PERIOD，
// 所以 UV 的单位就是「一个平铺周期」。用 UV 免去在 shader 里再除一次周期，
// 也和 mesh 的切线方向天然一致（法线贴图不会错位）。

shader_type spatial;
render_mode cull_disabled, diffuse_burley;

// filter_linear_mipmap_anisotropic：斜视角下的关键。
// 40° 俯视时长轴被压缩 ~0.77 倍，各向同性采样会过度模糊整张图；
// anisotropic 按长轴方向多采几个样本，远处草地才不会糊成一片绿。
uniform sampler2D albedo_tex : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D normal_tex : hint_normal, filter_linear_mipmap_anisotropic, repeat_enable;

// 第二层的尺度倍数。手册原文是 0.36 和 0.21（≈1.7 倍），
// 这里换算成 UV 倍数就是 1.7。差太大两层草叶粗细不一，差太小去不掉重复。
uniform float scale_b : hint_range(1.0, 3.0) = 1.7;

// 第二层的 UV 偏移。必须给一个非整数、和尺度不成比例的值，
// 否则两层在某个尺度上会重新对齐。
uniform vec2 offset_b = vec2(4.7, 2.3);

// 混合掩码的低频尺度（单位：UV 周期）。0.16 对应手册的 world * 0.16。
uniform float mask_scale : hint_range(0.02, 1.0) = 0.16;

// 掩码切换的宽度。手册用 mix(..., anti_tile * 0.55) 做「平均混合」，
// 但平均 = 两层不同相位的草叶各占一半，对比度直接掉一半，
// 上屏就是一片灰绿，草叶的立体感全没了（和直方图匹配同一个病）。
// 正确做法是「分区切换」：A 区整块用 A 层、B 区整块用 B 层，
// 只在交界处做窄过渡。绝大多数像素只采一层，细节原样保留。
uniform float mask_edge : hint_range(0.01, 0.40) = 0.085;

// 过渡带内的混合强度（1.0 = 交界处可以是两层各半）。
uniform float blend_amount : hint_range(0.0, 1.0) = 1.0;

uniform float normal_strength : hint_range(0.0, 2.0) = 1.0;

// ------------------------------------------------------------------ detail 层
// 「去照片感」用的。不是像素化（减高频），是加高频 —— 方向相反。
//
// 为什么叠在 ALBEDO 上、而不是叠进贴图：
//   叠进贴图的噪点会跟着贴图一起缩放（贴脸看时草叶被拉大，噪点也被拉大，
//   变成块状砂纸，见 map/_grass_detail_zoom.png 里 T=512 那一格）。
//   叠在 shader 里，噪点坐标可以选世界空间或屏幕空间，颗粒始终是
//   「像素级细颗粒」，不随贴图放大而变粗。
//
// 为什么只调制明度、不动色相：
//   草地的绿色纪律（橄榄绿、低饱和）是 gen_grass.py 里调好的。
//   彩色噪点 = 迷彩斑（v2 的教训）。detail 只做「这里亮一点、那里暗一点」
//   的微抖动，打散「贴图是一张平滑照片」的塑料感，不破坏色相。
//
// 为什么是「方向性碎屑」而不是均匀白噪：
//   均匀白噪是所有频段平均，视觉上就是砂纸。真实草地的细节是
//   草屑、土粒这些「有方向、有形状」的小块。用一层高频值噪声
//   在亮度上做小幅抖动，配合少量碎屑短线，最接近手绘笔触。

// detail 总强度。0 = 关（默认）。
// 这层是上一轮「给草叶加颗粒感」的遗留，方向已被推翻：地面换 leafy_grass 后
// 本身就是「细碎草皮+落叶」的斑驳纹理，再叠高频颗粒是画蛇添足，
// 还会把落叶碎屑打花。默认关闭，保留 uniform 以备将来需要。
uniform float detail_strength : hint_range(0.0, 1.0) = 0.0;

// detail 的 UV 频率：值越大，噪点越细。频率太高会闪烁，太低变「块」。
uniform float detail_scale : hint_range(20.0, 400.0) = 120.0;

// 碎屑短线的强度（在 detail 里的占比）。碎屑给方向感，纯噪点只给均匀颗粒。
uniform float debris_amount : hint_range(0.0, 1.0) = 0.35;

varying vec3 v_col;

vec2 rot37(vec2 uv) {
	// cos37° = 0.7986, sin37° = 0.6018
	return vec2(uv.x * 0.7986 - uv.y * 0.6018,
				uv.x * 0.6018 + uv.y * 0.7986);
}

float hash21(vec2 p) {
	p = fract(p * vec2(123.34, 456.21));
	p += dot(p, p + 45.32);
	return fract(p.x * p.y);
}

// 值噪声。手册用的是 noise()，Godot 没有内置，这里给一个 2D 值噪声。
// 只用来做「这一片用 A 层、那一片用 B 层」的区块划分，不需要多好的频谱。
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

// detail 层：高频值噪声。关键在「高频」两个字。
//
// 上一版的 octave 权重是 0.62/0.31/0.155 从低频往高频递减，结果是
// 低频分量主导，detail 变成「一片亮一片暗」的大尺度起伏 —— 那根本不是颗粒，
// 而且会重新引入 flatten() 已经压掉的整体明暗（gen_grass.py 里 flatten 就是为了
// 去掉照片的方向光渐变，这里又把它加回来，方向就错了）。
//
// 所以改成「低频的差」：拿两个相邻尺度的噪声相减，把低频抵消掉，
// 只留下高频抖动。这样 detail 才是均匀颗粒，不是明暗斑。
float detail_noise(vec2 p) {
	float n = 0.0;
	float a = 1.0;
	// 三个 octave，但每个都取「和上一 octave 的差」，低频相消，只剩高频
	float prev = vnoise(p);
	for (int i = 0; i < 3; i++) {
		p *= 2.0;
		float cur = vnoise(p);
		n += a * (cur - prev);   // 高频增量
		prev = cur;
		a *= 0.6;
	}
	return n * 0.5 + 0.5;   // 归一化回 0..1 附近
}

// 碎屑短线：把噪声压成「有方向、有形状」的小块，而不是均匀颗粒。
// 做法：沿一个随机方向取两处噪声之差，得到方向性的高频条纹。
float debris(vec2 p) {
	vec2 dir = vec2(0.71, 0.71);   // 碎屑大致朝向，配合 37° 主方向错开
	// 让方向在每个 cell 里轻微抖动，避免所有碎屑同向（那又变成梳子纹）
	float jitter = vnoise(p * 3.7) * 2.0 - 1.0;
	dir = vec2(dir.x + jitter * 0.4, dir.y - jitter * 0.3);
	dir = normalize(dir);
	float g1 = vnoise(p);
	float g2 = vnoise(p + dir * 0.06);
	return abs(g1 - g2);   // 0..1，沿 dir 变化快的区域高
}

void vertex() {
	// 顶点色承担「每格微差 + 墙脚 AO」，和之前 StandardMaterial3D 的行为一致。
	v_col = COLOR.rgb;
}

void fragment() {
	vec2 uv_a = UV;
	vec2 uv_b = rot37(UV * scale_b) + offset_b;

	// 掩码：把噪声切成「成片的 A 区 / 成片的 B 区」，
	// 过渡带宽度由 mask_edge 控制。窄过渡带 = 细节保住，宽过渡带 = 叠影发灰。
	float n = vnoise(UV * mask_scale + vec2(9.4, 3.1));
	float k = smoothstep(0.5 - mask_edge, 0.5 + mask_edge, n) * blend_amount;

	vec3 c_a = texture(albedo_tex, uv_a).rgb;
	vec3 c_b = texture(albedo_tex, uv_b).rgb;
	ALBEDO = mix(c_a, c_b, k) * v_col;

	// detail 层：只调制明度，打散「照片感」。
	// 用世界空间坐标（避免 UV 在 37° 层上被旋转、颗粒方向跟着转）。
	// ALBEDO × 光照 = 屏幕亮度，乘法关系下抖动比例不衰减，
	// 所以系数直接就是屏幕上的亮度抖动幅度。1.0 时约 ±6%（std 0.12 × 一半）。
	if (detail_strength > 0.001) {
		vec2 dp = VERTEX.xz * detail_scale + vec2(3.1, 7.7);
		float dn = detail_noise(dp);
		float db = debris(dp * 0.5);
		float d = mix(dn, db, debris_amount);   // 0..1
		float f = 1.0 + (d - 0.5) * detail_strength * 1.0;
		ALBEDO *= f;
	}

	// 法线必须跟着 albedo 一起混，否则凹凸和草叶对不上，光扫过去像贴图在滑。
	vec3 nm_a = texture(normal_tex, uv_a).rgb * 2.0 - 1.0;
	vec3 nm_b = texture(normal_tex, uv_b).rgb * 2.0 - 1.0;
	NORMAL_MAP = normalize(mix(nm_a, nm_b, k)) * 0.5 + 0.5;
	NORMAL_MAP_DEPTH = normal_strength;

	// 草地是漫反射体，没有镜面高光；开高光会变成「塑料地毯」。
	ROUGHNESS = 0.95;
	SPECULAR = 0.0;
}
