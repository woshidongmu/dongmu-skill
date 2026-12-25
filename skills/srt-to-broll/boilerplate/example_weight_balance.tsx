import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { colors } from "../theme/colors";
import { fonts } from "../theme/fonts";
import { cueProgress, softSpring } from "../theme/motion";
import { BrollFrame } from "../components/BrollFrame";

/**
 * 基础几何骨架示范（Weight Balance）：严格顺应口播真实语序逐拍触发
 *
 * 对应台词示例（口播先说旧路径，再说新路径，最后下判断）：
 * - 0.35s："很多人毕业后先找一份求稳工作" → 先亮右侧小圆盘「求稳守成」（cue 0.35s）
 * - 3.40s："但她一直在做低成本的小步试错" → 再亮左侧大圆盘「小步试错」（cue 3.40s）
 * - 4.65s："反而攒下了真正的判断力"       → 横梁柔和左倾压下，中轴亮出「＞」（cue 4.65s）
 *
 * 注意：绝不因为「小步试错」在左边就提前在 0 秒亮出——声画语序必须 100% 同步。
 */
export const B02_WeightBalance: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const frameIn = cueProgress(frame, fps, 0.0, 1.1);
  const rightCue = cueProgress(frame, fps, 0.35, 1.45);
  const leftCue = cueProgress(frame, fps, 3.4, 1.55);
  const tiltCue = cueProgress(frame, fps, 4.65, 1.75, softSpring);

  const pivotX = 505;
  const pivotY = 820;
  const tiltDeg = -11 * tiltCue; // 左侧权重更大，横梁向左柔和压下 11 度

  return (
    <BrollFrame variant="warm" eyebrow="两条成长路径">
      <AbsoluteFill>
        {/* 天平钻石底座与支点（y = 820..980，远离底部 y>=1380 字幕区） */}
        <svg
          width="1080"
          height="1920"
          viewBox="0 0 1080 1920"
          style={{ position: "absolute", inset: 0, opacity: frameIn }}
        >
          <line
            x1={pivotX}
            y1={pivotY}
            x2={pivotX}
            y2={985}
            stroke={colors.hairline}
            strokeWidth={3}
          />
          <line
            x1={pivotX - 110}
            y1={985}
            x2={pivotX + 110}
            y2={985}
            stroke={colors.primary}
            strokeWidth={3}
            strokeLinecap="round"
          />
          <polygon
            points={`${pivotX},${pivotY - 14} ${pivotX + 14},${pivotY} ${pivotX},${pivotY + 14} ${pivotX - 14},${pivotY}`}
            fill={colors.primary}
          />
        </svg>

        {/* 可倾转横梁与双侧圆盘 */}
        <div
          style={{
            position: "absolute",
            left: pivotX - 330,
            top: pivotY - 2,
            width: 660,
            height: 4,
            background: colors.primary,
            transformOrigin: "50% 50%",
            transform: `rotate(${tiltDeg}deg)`,
            opacity: frameIn,
          }}
        >
          {/* 左侧主权重圆盘：口播到 3.40s 才点亮 */}
          <div
            style={{
              position: "absolute",
              left: -86,
              top: -228,
              width: 212,
              height: 212,
              borderRadius: "50%",
              background: `radial-gradient(circle at 35% 30%, ${colors.bgSoft}, ${colors.bgDeep})`,
              border: `2.5px solid ${colors.accent}`,
              boxShadow: `0 12px 36px rgba(0, 0, 0, 0.45)`,
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              transform: `rotate(${-tiltDeg}deg) scale(${0.86 + 0.14 * leftCue})`,
              opacity: leftCue,
            }}
          >
            <span
              style={{
                fontFamily: fonts.serif,
                fontSize: 38,
                fontWeight: 700,
                letterSpacing: 4,
                color: colors.textPrimary,
              }}
            >
              小步试错
            </span>
          </div>

          {/* 右侧对照小圆盘：口播 0.35s 率先点亮 */}
          <div
            style={{
              position: "absolute",
              right: -72,
              top: -172,
              width: 156,
              height: 156,
              borderRadius: "50%",
              background: colors.bgMid,
              border: `1.5px solid ${colors.secondary}`,
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              transform: `rotate(${-tiltDeg}deg) scale(${0.88 + 0.12 * rightCue})`,
              opacity: 0.88 * rightCue,
            }}
          >
            <span
              style={{
                fontSize: 28,
                fontWeight: 500,
                letterSpacing: 3,
                color: colors.textSecondary,
              }}
            >
              求稳守成
            </span>
          </div>
        </div>

        {/* 第 3 拍：结论出现时中轴浮现鎏金关系符「＞」 */}
        <div
          style={{
            position: "absolute",
            left: pivotX - 44,
            top: 520,
            width: 88,
            height: 88,
            borderRadius: "50%",
            border: `1.5px solid ${colors.hairline}`,
            background: "rgba(26, 23, 20, 0.85)",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            fontFamily: fonts.serif,
            fontSize: 48,
            fontWeight: 700,
            color: colors.accent,
            opacity: tiltCue,
            transform: `scale(${0.82 + 0.18 * tiltCue})`,
          }}
        >
          ＞
        </div>
      </AbsoluteFill>
    </BrollFrame>
  );
};
