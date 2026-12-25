import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { colors } from "../theme/colors";
import { fonts } from "../theme/fonts";
import { cueProgress, gentleInOut } from "../theme/motion";
import { BrollFrame } from "../components/BrollFrame";

/**
 * 原生语义隐喻示范（Bespoke Visual Metaphor）：光学狭缝滤噪出「真问题」
 *
 * 对应台词示例（总长 7.5s）：
 * - 0.20s："面对每天涌过来的海量噪音"  → 左侧多股杂散暗线浮现（cue 0.20s）
 * - 2.10s："只有用深度思考去过滤"      → 中轴细金光学狭缝从容合拢（cue 2.10s）
 * - 4.15s："才能穿透出真正的真问题"    → 右侧唯一纯粹暖金光束刺出并落槌锚词（cue 4.15s）
 *
 * 单屏总字数：9 字（海量噪音 / 深度思考 / 真问题），图形严格收在 y = 260..1180，底部字幕净空 100% 留白。
 */
export const B01_PrismFilter: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  // 每一拍严格锁在对应台词真实开口秒数，采用 1.4s~1.8s 慢呼吸缓动
  const noiseIn = cueProgress(frame, fps, 0.2, 1.45);
  const slitClose = cueProgress(frame, fps, 2.1, 1.65, gentleInOut);
  const beamOut = cueProgress(frame, fps, 4.15, 1.55);

  const slitGap = 190 - 146 * slitClose; // 狭缝从宽 190px 缓缓收束至 44px
  const centerY = 720;
  const slitX = 485;

  const noiseOffsets = [-210, -145, -85, -32, 28, 92, 155, 215];

  return (
    <BrollFrame variant="warm">
      <AbsoluteFill>
        <svg
          width="1080"
          height="1920"
          viewBox="0 0 1080 1920"
          style={{ position: "absolute", inset: 0 }}
        >
          {/* 第 1 拍：左侧纷杂信息噪点流 */}
          {noiseOffsets.map((dy, idx) => {
            const drift = Math.sin(frame * 0.04 + idx * 1.1) * 8;
            const endY = centerY + dy * (1 - 0.55 * slitClose) + drift;
            const x2 = 110 + (slitX - 126) * noiseIn;
            return (
              <line
                key={idx}
                x1={110}
                y1={centerY + dy}
                x2={x2}
                y2={endY}
                stroke={colors.secondary}
                strokeWidth={idx % 2 === 0 ? 2.2 : 1.5}
                strokeDasharray={idx % 3 === 0 ? "7 7" : undefined}
                opacity={0.52 * noiseIn}
              />
            );
          })}

          {/* 第 2 拍：中轴光学滤噪狭缝合拢 */}
          <g opacity={slitClose}>
            <line
              x1={slitX}
              y1={centerY - 290}
              x2={slitX}
              y2={centerY - slitGap / 2}
              stroke={colors.primary}
              strokeWidth={4}
              strokeLinecap="round"
            />
            <line
              x1={slitX}
              y1={centerY + slitGap / 2}
              x2={slitX}
              y2={centerY + 290}
              stroke={colors.primary}
              strokeWidth={4}
              strokeLinecap="round"
            />
            <circle
              cx={slitX}
              cy={centerY}
              r={10 + 8 * beamOut}
              fill={colors.accent}
              opacity={0.35 + 0.55 * beamOut}
            />
          </g>

          {/* 第 3 拍：穿透狭缝的唯一纯粹金束 */}
          {beamOut > 0.01 ? (
            <g opacity={beamOut}>
              <line
                x1={slitX + 8}
                y1={centerY}
                x2={slitX + 8 + 350 * beamOut}
                y2={centerY}
                stroke={colors.accent}
                strokeWidth={6}
                strokeLinecap="round"
              />
              <circle
                cx={slitX + 8 + 350 * beamOut}
                cy={centerY}
                r={11}
                fill={colors.accent}
              />
            </g>
          ) : null}
        </svg>

        {/* 极简锚词 1：海量噪音 */}
        <div
          style={{
            position: "absolute",
            left: 112,
            top: 430,
            fontSize: 30,
            letterSpacing: 4,
            color: colors.textMuted,
            opacity: noiseIn,
          }}
        >
          海量噪音
        </div>

        {/* 极简锚词 2：深度思考 */}
        <div
          style={{
            position: "absolute",
            left: slitX - 90,
            top: 365,
            width: 180,
            textAlign: "center",
            fontFamily: fonts.serif,
            fontSize: 32,
            fontWeight: 600,
            letterSpacing: 5,
            color: colors.primary,
            opacity: slitClose,
          }}
        >
          深度思考
        </div>

        {/* 极简锚词 3：真问题（话说到第 4.15 秒才落槌） */}
        <div
          style={{
            position: "absolute",
            left: 650,
            top: centerY + 42,
            fontFamily: fonts.serif,
            fontSize: 54,
            fontWeight: 700,
            letterSpacing: 6,
            color: colors.textPrimary,
            textShadow: `0 2px 8px rgba(0, 0, 0, 0.55)`,
            opacity: beamOut,
            transform: `translateY(${(1 - beamOut) * 16}px)`,
          }}
        >
          真问题
        </div>
      </AbsoluteFill>
    </BrollFrame>
  );
};
