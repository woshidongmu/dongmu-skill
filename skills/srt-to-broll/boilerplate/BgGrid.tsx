import { AbsoluteFill, useCurrentFrame } from "remotion";
import { colors } from "../theme/colors";

export const BgGrid: React.FC<{ cellSize?: number }> = ({ cellSize = 64 }) => {
  const frame = useCurrentFrame();
  const drift = (frame * 0.4) % cellSize;

  return (
    <AbsoluteFill
      style={{
        background: `radial-gradient(ellipse at 50% 40%, ${colors.bgMid} 0%, ${colors.bgDeep} 70%)`,
      }}
    >
      <AbsoluteFill
        style={{
          backgroundImage: `
            linear-gradient(${colors.gridLine} 1px, transparent 1px),
            linear-gradient(90deg, ${colors.gridLine} 1px, transparent 1px)
          `,
          backgroundSize: `${cellSize}px ${cellSize}px`,
          backgroundPosition: `${drift}px ${drift}px`,
          maskImage:
            "radial-gradient(ellipse at center, black 30%, transparent 80%)",
        }}
      />
      <AbsoluteFill
        style={{
          background: `radial-gradient(circle at 80% 20%, ${colors.purpleGlow} 0%, transparent 45%), radial-gradient(circle at 20% 90%, ${colors.cyanGlow} 0%, transparent 45%)`,
          opacity: 0.6,
        }}
      />
    </AbsoluteFill>
  );
};
