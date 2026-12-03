shader_type canvas_item;
render_mode unshaded;

// 全屏后处理像素化：把已渲染画面按块量化重采样。
//
// 用法
// ----
// CanvasLayer(layer 小于 HUD) > ColorRect(全屏) > 本材质。
// 世界被像素化，HUD 在更高的 layer 上，保持清晰 —— 这是这个方案最实用的地方。
//
// 三个必须知道的约束（不用它们就翻车）
// ------------------------------------
// 1. **block 必须是 PPU 的整数倍**。屏幕 64px/单位、PPU 16 → 1 texel = 4 屏像素。
//    块取 4/8/12… 时理论上角色 texel 能落在块内，但那只在「量化网格和世界 texel
//    网格对齐」时成立 —— 屏幕空间量化默认不对齐，实测 4px 块下角色 texel 被
//    切到两个块里各取一半，边缘出中间色，比不处理更糊。要真对齐必须相机 snap。
//    另外 grid 必须能整除屏幕：1600×900 下 900/8=112.5，8 会切出半行。
// 2. **纯点采样会闪**（每帧取块中心那一个像素，摄像机一动就满屏噪点跳）。
//    所以默认开 block_avg，块内 4×4 平均，先把块内高频抹平再量化。
//    但采样点再多也救不回摄影纹理的高频对比 —— 实测 16 点平均后草地仍是彩噪。
// 3. **平均会让边缘出现中间色**（半像素色），看着「糊」。
//    靠 palette 量化把中间色重新压回离散色阶，硬边才回来。
//    所以 block_avg 和 palette 是一对，不能只用前者。

uniform sampler2D screen_tex : hint_screen_texture, filter_nearest, repeat_disable;

// 目标网格（块数）。GDScript 传 floor(屏幕尺寸 / block_px)。
uniform vec2 grid = vec2(400.0, 225.0);
// 0 = 写实，1 = 完全像素化。做渐变过渡就动这个。
uniform float strength : hint_range(0.0, 1.0) = 1.0;
// 每通道色阶数。0/1 = 不做调色板量化。
uniform int palette : hint_range(0, 64) = 24;
// 块内 3×3 平均。关掉边缘最硬但会闪。
uniform bool block_avg = true;
// 减色后画面会发灰，这里补回来。
uniform float sat_gain : hint_range(0.5, 1.6) = 1.06;

void fragment() {
	vec2 uv = SCREEN_UV;
	vec2 block = 1.0 / (grid * SCREEN_PIXEL_SIZE);   // 每块的屏幕像素数
	// 块中心
	vec2 q = (floor(uv * grid) + 0.5) / grid;

	vec3 c;
	if (block_avg) {
		// 4×4 共 16 点，覆盖块内 3/4 面积。
		// 只采 9 点（3×3）时，一个 12px 块有 144 个像素，采样率不到 7%，
		// 剩下的高频全变成混叠噪点 —— 实测 12px 块满屏雪花就是这么来的。
		vec2 d = block * SCREEN_PIXEL_SIZE * 0.25;
		vec3 acc = vec3(0.0);
		for (int y = 0; y < 4; y++) {
			for (int x = 0; x < 4; x++) {
				vec2 o = (vec2(float(x), float(y)) - 1.5) * d;
				acc += texture(screen_tex, q + o).rgb;
			}
		}
		c = acc / 16.0;
	} else {
		c = texture(screen_tex, q).rgb;
	}

	// 调色板量化。在 gamma 空间做，暗部色阶更细，接近像素画的色阶分布；
	// 直接线性量化会把地面暗部挤成一坨黑。
	if (palette >= 2) {
		float n = float(palette);
		vec3 g = pow(clamp(c, 0.0, 1.0), vec3(1.0 / 2.2));
		g = floor(g * n + 0.5) / n;
		c = pow(g, vec3(2.2));
	}

	if (abs(sat_gain - 1.0) > 0.001) {
		float l = dot(c, vec3(0.299, 0.587, 0.114));
		c = clamp(mix(vec3(l), c, sat_gain), 0.0, 1.0);
	}

	COLOR.rgb = mix(texture(screen_tex, uv).rgb, c, strength);
	COLOR.a = 1.0;
}
