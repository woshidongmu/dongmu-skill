import {
  AbsoluteFill,
  interpolate,
  useCurrentFrame,
} from "remotion";
import { colors } from "../theme/colors";
import { fonts } from "../theme/fonts";
import { BrollFrame } from "../components/BrollFrame";

type PipeProps = {
  x: number;
  y: number;
  width: number;
  height: number;
  speed: number;
  color: string;
  particleCount: number;
};

const Pipe: React.FC<PipeProps> = ({
  x,
  y,
  width,
  height,
  speed,
  color,
  particleCount,
}) => {
  const frame = useCurrentFrame();

  return (
    <div
      style={{
        position: "absolute",
        left: x,
        top: y,
        width,
        height,
        borderRadius: height / 2,
        background: `linear-gradient(180deg, ${colors.bgSoft}, ${colors.bgMid})`,
        border: `3px solid ${color}`,
        boxShadow: `0 0 28px ${color}55, inset 0 6px 14px rgba(0,0,0,0.4)`,
        overflow: "hidden",
      }}
    >
      <div
        style={{
          position: "absolute",
          inset: 6,
          borderRadius: height / 2,
          background: `linear-gradient(180deg, ${color}11, transparent 60%)`,
        }}
      />
      {Array.from({ length: particleCount }).map((_, i) => {
        const phase = (frame * speed + i * (width / particleCount)) % (width + 60);
        const dotX = phase - 30;
        return (
          <div
            key={i}
            style={{
              position: "absolute",
              left: dotX,
              top: height / 2 - 6,
              width: 14,
              height: 12,
              borderRadius: "50%",
              background: color,
              boxShadow: `0 0 14px ${color}, 0 0 28px ${color}77`,
              opacity: dotX > 0 && dotX < width - 14 ? 1 : 0,
            }}
          />
        );
      })}
    </div>
  );
};

export const B11_Waterpipe: React.FC = () => {
  const frame = useCurrentFrame();

  const titleOp = interpolate(frame, [0, 18], [0, 1], {
    extrapolateRight: "clamp",
  });

  const topAppear = interpolate(frame, [20, 50], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const bottomAppear = interpolate(frame, [120, 150], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  const verdictOp = interpolate(frame, [240, 280], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  // Vertical canvas: 1080 wide, 1920 tall
  const topPipe = {
    width: 880,
    height: 110,
    x: 100,
    y: 720,
  };
  const bottomPipe = {
    width: 460,
    height: 56,
    x: 310,
    y: 1180,
  };

  return (
    <BrollFrame label="device layer">
      <AbsoluteFill style={{ paddingTop: 220 }}>
        <div
          style={{
            textAlign: "center",
            fontSize: 70,
            fontWeight: 900,
            letterSpacing: 4,
            opacity: titleOp,
            color: colors.textPrimary,
            lineHeight: 1.25,
          }}
        >
          器件层
          <div
            style={{
              fontSize: 38,
              fontWeight: 500,
              color: colors.textSecondary,
              letterSpacing: 6,
              marginTop: 18,
            }}
          >
            信号通路的"水管"类比
          </div>
        </div>

        {/* Top: thick + long */}
        <div style={{ opacity: topAppear }}>
          <div
            style={{
              position: "absolute",
              left: topPipe.x,
              top: topPipe.y - 64,
              width: topPipe.width,
              fontSize: 32,
              color: colors.rose,
              letterSpacing: 4,
              fontWeight: 700,
            }}
          >
            又粗又长
            <span
              style={{
                marginLeft: 16,
                fontFamily: fonts.mono,
                fontSize: 22,
                color: colors.textMuted,
                letterSpacing: 2,
              }}
            >
              · slow
            </span>
          </div>
          <Pipe
            {...topPipe}
            speed={1.5}
            color={colors.rose}
            particleCount={5}
          />
        </div>

        {/* arrow between */}
        <div
          style={{
            position: "absolute",
            left: "50%",
            top: 990,
            transform: "translateX(-50%)",
            color: colors.amber,
            fontSize: 72,
            opacity: bottomAppear,
            textShadow: `0 0 28px ${colors.amber}88`,
          }}
        >
          ↓
        </div>

        {/* Bottom: thin + short */}
        <div style={{ opacity: bottomAppear }}>
          <div
            style={{
              position: "absolute",
              left: bottomPipe.x,
              top: bottomPipe.y - 64,
              width: bottomPipe.width,
              fontSize: 32,
              color: colors.cyan,
              letterSpacing: 4,
              fontWeight: 700,
              textShadow: `0 0 18px ${colors.cyan}66`,
            }}
          >
            又细又短
            <span
              style={{
                marginLeft: 16,
                fontFamily: fonts.mono,
                fontSize: 22,
                color: colors.textMuted,
                letterSpacing: 2,
              }}
            >
              · fast
            </span>
          </div>
          <Pipe
            {...bottomPipe}
            speed={4.5}
            color={colors.cyan}
            particleCount={4}
          />
        </div>

        <div
          style={{
            position: "absolute",
            bottom: 230,
            left: 0,
            right: 0,
            textAlign: "center",
            fontSize: 44,
            color: colors.amber,
            opacity: verdictOp,
            letterSpacing: 4,
            fontWeight: 700,
            textShadow: `0 0 24px ${colors.amber}66`,
          }}
        >
          同样的水压，水流更快
        </div>
      </AbsoluteFill>
    </BrollFrame>
  );
};
