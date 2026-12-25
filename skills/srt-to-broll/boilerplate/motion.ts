/**
 * 慢呼吸长缓动与逐句吐字锁拍工具（Narrative Motion & Cue Locking）
 *
 * 核心原则：
 * 1. 停用 0.4~0.7s 的急促过冲弹簧，改用 1.3s~2.4s 慢呼吸缓动，匹配真人娓娓道来的语速。
 * 2. 所有画面元素的生长时刻（cueSec）严格绑定 SRT 台词中对应词汇真实开口的秒数——话没说到，绝不提前亮出结论。
 */

export const clamp01 = (v: number): number => Math.max(0, Math.min(1, v));

/** 三次缓出慢呼吸曲线：起步从容、收尾温润无机械顿挫 */
export const narrativeEase = (t: number): number => {
  const x = clamp01(t);
  return 1 - Math.pow(1 - x, 3);
};

/** 对称三次缓入缓出：适合天平倾角、轨迹生长与空间位移 */
export const gentleInOut = (t: number): number => {
  const x = clamp01(t);
  return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
};

/** 二阶高阻尼柔和物理微弹簧（自然重力落位，无刺眼抖动） */
export const softSpring = (t: number): number => {
  const x = clamp01(t);
  if (x <= 0) return 0;
  if (x >= 1) return 1;
  return 1 - Math.exp(-6.2 * x) * Math.cos(7.5 * x);
};

/**
 * 逐句吐字锁拍器：将动画 0→1 进度锁死在口播开口秒数 cueSec
 * @param frame 当前帧（useCurrentFrame）
 * @param fps 帧率（默认 30）
 * @param cueSec 该视觉元素对应台词在本段 B-roll 内的相对开口秒数（如 0.35、3.60）
 * @param durationSec 慢呼吸展开时长（推荐 1.3 ~ 2.4 秒）
 * @param curve 缓动函数（默认 narrativeEase）
 */
export const cueProgress = (
  frame: number,
  fps: number,
  cueSec: number,
  durationSec = 1.45,
  curve: (t: number) => number = narrativeEase
): number => {
  const startFrame = cueSec * fps;
  const spanFrames = Math.max(1, durationSec * fps);
  return curve((frame - startFrame) / spanFrames);
};

/** 全片背景 1.000 → 1.026 浮点呼吸慢推（避免静态死板，同时不制造眩晕） */
export const ambientScale = (frame: number, durationInFrames: number): number => {
  const p = clamp01(frame / Math.max(1, durationInFrames));
  return 1 + 0.026 * gentleInOut(p);
};
