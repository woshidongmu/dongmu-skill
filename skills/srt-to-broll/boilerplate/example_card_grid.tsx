import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { colors } from "../theme/colors";
import { fonts } from "../theme/fonts";
import { BrollFrame } from "../components/BrollFrame";

type Stat = {
  prefix?: string;
  value: number;
  suffix: string;
  unit?: string;
  label: string;
  color: string;
  appearAt: number;
  format?: "decimal1" | "int";
};

const stats: Stat[] = [
  {
    value: 1.4,
    suffix: "万亿",
    unit: "元",
    label: "累计研发投入",
    color: colors.cyan,
    appearAt: 24,
    format: "decimal1",
  },
  {
    value: 381,
    suffix: "款",
    label: "量产芯片",
    color: colors.purple,
    appearAt: 124,
    format: "int",
  },
  {
    prefix: "$",
    value: 300,
    suffix: "亿",
    label: "海思 2024 年预计收入",
    color: colors.amber,
    appearAt: 224,
    format: "int",
  },
  {
    prefix: "× ",
    value: 3,
    suffix: "",
    label: "对比 2018 翻了近",
    color: colors.rose,
    appearAt: 324,
    format: "int",
  },
];

const StatCard: React.FC<{ stat: Stat; index: number }> = ({ stat, index }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const local = frame - stat.appearAt;

  const enter = spring({
    frame: local,
    fps,
    config: { damping: 16, stiffness: 100 },
  });

  if (local < -10) return null;

  const countProgress = interpolate(local, [0, 50], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const currentValue = stat.value * countProgress;
  const display =
    stat.format === "decimal1"
      ? currentValue.toFixed(1)
      : Math.round(currentValue).toString();

  const cardW = 900;
  const cardH = 260;
  const startY = 480;
  const gap = 40;

  return (
    <div
      style={{
        position: "absolute",
        left: (1080 - cardW) / 2,
        top: startY + index * (cardH + gap),
        width: cardW,
        height: cardH,
        opacity: enter,
        transform: `translateX(${(1 - enter) * 60}px)`,
        background: `linear-gradient(135deg, ${stat.color}1f 0%, ${colors.bgSoft}99 100%)`,
        border: `1px solid ${stat.color}66`,
        borderRadius: 24,
        padding: "32px 48px",
        boxShadow: `0 0 60px ${stat.color}33, inset 0 0 40px ${stat.color}11`,
        backdropFilter: "blur(6px)",
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
      }}
    >
      <div
        style={{
          fontSize: 26,
          color: colors.textSecondary,
          letterSpacing: 4,
        }}
      >
        {stat.label}
      </div>
      <div
        style={{
          display: "flex",
          alignItems: "baseline",
          gap: 12,
          fontFamily: fonts.mono,
        }}
      >
        {stat.prefix ? (
          <span
            style={{
              fontSize: 76,
              color: stat.color,
              fontWeight: 700,
              textShadow: `0 0 24px ${stat.color}88`,
            }}
          >
            {stat.prefix}
          </span>
        ) : null}
        <span
          style={{
            fontSize: 160,
            color: stat.color,
            fontWeight: 900,
            letterSpacing: 2,
            textShadow: `0 0 32px ${stat.color}88`,
            lineHeight: 1,
          }}
        >
          {display}
        </span>
        <span
          style={{
            fontSize: 54,
            color: stat.color,
            fontWeight: 700,
            marginLeft: 4,
          }}
        >
          {stat.suffix}
        </span>
        {stat.unit ? (
          <span
            style={{
              fontSize: 38,
              color: colors.textSecondary,
              marginLeft: 4,
            }}
          >
            {stat.unit}
          </span>
        ) : null}
      </div>
    </div>
  );
};

export const B14_DataPoints: React.FC = () => {
  const frame = useCurrentFrame();

  const titleOp = interpolate(frame, [0, 18], [0, 1], {
    extrapolateRight: "clamp",
  });

  return (
    <BrollFrame label="huawei · 7 years">
      <AbsoluteFill>
        <div
          style={{
            textAlign: "center",
            paddingTop: 230,
            opacity: titleOp,
          }}
        >
          <div
            style={{
              fontSize: 64,
              fontWeight: 900,
              letterSpacing: 4,
              color: colors.textPrimary,
            }}
          >
            7 年成绩单
          </div>
          <div
            style={{
              marginTop: 16,
              fontSize: 26,
              color: colors.textSecondary,
              letterSpacing: 8,
            }}
          >
            真刀真枪 · 不是 ppt
          </div>
        </div>

        {stats.map((stat, i) => (
          <StatCard key={stat.label} stat={stat} index={i} />
        ))}
      </AbsoluteFill>
    </BrollFrame>
  );
};
