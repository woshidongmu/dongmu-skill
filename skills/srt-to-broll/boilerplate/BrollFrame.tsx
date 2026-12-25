import { AbsoluteFill, interpolate, useCurrentFrame } from "remotion";
import { colors } from "../theme/colors";
import { fonts } from "../theme/fonts";
import { BgGrid } from "./BgGrid";

type Props = {
  label?: string;
  children: React.ReactNode;
};

export const BrollFrame: React.FC<Props> = ({ label, children }) => {
  const frame = useCurrentFrame();
  const fadeIn = interpolate(frame, [0, 12], [0, 1], {
    extrapolateRight: "clamp",
  });

  return (
    <AbsoluteFill
      style={{
        fontFamily: fonts.sans,
        color: colors.textPrimary,
        opacity: fadeIn,
      }}
    >
      <BgGrid />
      {label ? (
        <div
          style={{
            position: "absolute",
            bottom: 36,
            left: 0,
            right: 0,
            textAlign: "center",
            fontFamily: fonts.mono,
            fontSize: 18,
            letterSpacing: 5,
            color: colors.cyan,
            textTransform: "uppercase",
            opacity: 0.55,
          }}
        >
          <span style={{ marginRight: 12, color: colors.textMuted }}>//</span>
          {label}
        </div>
      ) : null}
      {children}
    </AbsoluteFill>
  );
};
