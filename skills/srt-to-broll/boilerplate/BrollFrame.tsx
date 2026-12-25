import { AbsoluteFill, interpolate, useCurrentFrame } from "remotion";
import { palettes, ThemeVariant } from "../theme/colors";
import { fonts } from "../theme/fonts";
import { BgGrid } from "./BgGrid";

type Props = {
  /** 视觉底色主题：默认 "warm"（深暖乌木香槟金），科技题材可传 "tech" */
  variant?: ThemeVariant;
  /** 可选顶部细金无框游丝轻标（30px 克制空间/语境锚点，无需求时不传） */
  eyebrow?: string;
  /** 可选底部极淡英文索引角标（默认关闭，避免与原片底部字幕抢视线） */
  label?: string;
  children: React.ReactNode;
};

/**
 * 9:16 竖屏（1080×1920）安全画布外框：
 * - 核心图形区建议控制在 y = 220..1220，x = 72..935（避开右侧平台互动图标栏）
 * - 底部 y = 1380..1920 必须留空，作为原片烧录字幕与人名条的黄金呼吸净空
 */
export const BrollFrame: React.FC<Props> = ({
  variant = "warm",
  eyebrow,
  label,
  children,
}) => {
  const frame = useCurrentFrame();
  const p = palettes[variant];
  const fadeIn = interpolate(frame, [0, 10], [0, 1], {
    extrapolateRight: "clamp",
  });

  return (
    <AbsoluteFill
      style={{
        fontFamily: fonts.sans,
        color: p.textPrimary,
        opacity: fadeIn,
      }}
    >
      <BgGrid variant={variant} />

      {eyebrow ? (
        <div
          style={{
            position: "absolute",
            top: 148,
            left: 80,
            right: 145,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            gap: 16,
            fontFamily: fonts.serif,
            fontSize: 30,
            fontWeight: 500,
            letterSpacing: 6,
            color: p.primary,
            opacity: 0.88,
          }}
        >
          <span
            style={{
              width: 36,
              height: 1,
              background: p.hairline,
              display: "inline-block",
            }}
          />
          <span>{eyebrow}</span>
          <span
            style={{
              width: 36,
              height: 1,
              background: p.hairline,
              display: "inline-block",
            }}
          />
        </div>
      ) : null}

      {children}

      {label ? (
        <div
          style={{
            position: "absolute",
            bottom: 42,
            left: 0,
            right: 0,
            textAlign: "center",
            fontFamily: fonts.mono,
            fontSize: 16,
            letterSpacing: 5,
            color: p.textMuted,
            textTransform: "uppercase",
            opacity: 0.28,
          }}
        >
          {label}
        </div>
      ) : null}
    </AbsoluteFill>
  );
};
