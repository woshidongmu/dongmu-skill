import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { palettes, ThemeVariant } from "../theme/colors";
import { ambientScale } from "../theme/motion";

type Props = {
  variant?: ThemeVariant;
  cellSize?: number;
};

export const BgGrid: React.FC<Props> = ({ variant = "warm", cellSize = 72 }) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const p = palettes[variant];
  const scale = ambientScale(frame, durationInFrames);
  const drift = (frame * 0.22) % cellSize;

  return (
    <AbsoluteFill
      style={{
        background: `radial-gradient(ellipse at 50% 38%, ${p.bgMid} 0%, ${p.bgDeep} 74%)`,
        overflow: "hidden",
      }}
    >
      <AbsoluteFill style={{ transform: `scale(${scale})` }}>
        {variant === "warm" ? (
          // 人文深暖暗幕：极淡细金同心星轨 + 中轴游丝参考线
          <svg
            width="1080"
            height="1920"
            viewBox="0 0 1080 1920"
            style={{ position: "absolute", inset: 0, opacity: 0.9 }}
          >
            <circle
              cx="540"
              cy="720"
              r="260"
              fill="none"
              stroke={p.gridLine}
              strokeWidth="1"
            />
            <circle
              cx="540"
              cy="720"
              r="416"
              fill="none"
              stroke={p.gridLine}
              strokeWidth="1"
              strokeDasharray="5 10"
            />
            <line
              x1="120"
              y1="720"
              x2="960"
              y2="720"
              stroke={p.gridLine}
              strokeWidth="1"
            />
            <line
              x1="540"
              y1="300"
              x2="540"
              y2="1140"
              stroke={p.gridLine}
              strokeWidth="1"
            />
          </svg>
        ) : (
          // 科技深色暗幕：克制慢漂移网格
          <AbsoluteFill
            style={{
              backgroundImage: `
                linear-gradient(${p.gridLine} 1px, transparent 1px),
                linear-gradient(90deg, ${p.gridLine} 1px, transparent 1px)
              `,
              backgroundSize: `${cellSize}px ${cellSize}px`,
              backgroundPosition: `${drift}px ${drift}px`,
              maskImage:
                "radial-gradient(ellipse at 50% 42%, black 28%, transparent 78%)",
            }}
          />
        )}

        <AbsoluteFill
          style={{
            background: `radial-gradient(circle at 76% 24%, ${p.primaryGlow} 0%, transparent 46%), radial-gradient(circle at 22% 72%, ${p.secondaryGlow} 0%, transparent 48%)`,
            opacity: 0.65,
          }}
        />
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
