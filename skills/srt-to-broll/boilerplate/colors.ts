export type ThemeVariant = "warm" | "tech";

export type Palette = {
  bgDeep: string;
  bgMid: string;
  bgSoft: string;
  primary: string;
  primaryGlow: string;
  secondary: string;
  secondaryGlow: string;
  accent: string;
  contrast: string;
  textPrimary: string;
  textSecondary: string;
  textMuted: string;
  gridLine: string;
  hairline: string;
};

/**
 * 默认推荐：人文深暖乌木香槟金（适合知识/商业/教育/个人 IP 真人口播穿插，切入时不与实拍暖色温产生割裂感）
 */
export const warmEditorial: Palette = {
  bgDeep: "#11100e",
  bgMid: "#1a1714",
  bgSoft: "#25201b",
  primary: "#e2c68a",
  primaryGlow: "rgba(226, 198, 138, 0.26)",
  secondary: "#8c7a65",
  secondaryGlow: "rgba(140, 122, 101, 0.20)",
  accent: "#f2e4b8",
  contrast: "#d97757",
  textPrimary: "#f7f3eb",
  textSecondary: "#c4baa8",
  textMuted: "#7d7365",
  gridLine: "rgba(226, 198, 138, 0.075)",
  hairline: "rgba(226, 198, 138, 0.32)",
};

/**
 * 可选主题：科技深色（适合硬核 AI / 工程代码 / 数字化产品演示）
 */
export const techDark: Palette = {
  bgDeep: "#070b1f",
  bgMid: "#0e1235",
  bgSoft: "#1a1f4a",
  primary: "#22d3ee",
  primaryGlow: "rgba(34, 211, 238, 0.36)",
  secondary: "#a855f7",
  secondaryGlow: "rgba(168, 85, 247, 0.28)",
  accent: "#fbbf24",
  contrast: "#f43f5e",
  textPrimary: "#eef2ff",
  textSecondary: "#94a3b8",
  textMuted: "#64748b",
  gridLine: "rgba(34, 211, 238, 0.075)",
  hairline: "rgba(34, 211, 238, 0.32)",
};

export const palettes: Record<ThemeVariant, Palette> = {
  warm: warmEditorial,
  tech: techDark,
};

// 默认导出人文深暖色盘；如需科技风可切换为 techDark
export const colors = warmEditorial;
