---
name: video-bgm
description: >-
  为口播、人物故事、Vlog 与深度短视频匹配、AI 原创定制并混音专属背景音乐（BGM）。拒绝多条视频机械套用同一首“通用 BGM”，根据单条文案的情绪弧线、题材气场与成片精确时长，执行「AI 满时长零循环纯器乐定制 + 本地纯器乐备选配对 + ebur128 真实 LUFS 响度对齐 + 2600Hz 人声让位与动态侧链闪避混音」完整闭环。当用户说“配 BGM / 换配乐 / 做专属配乐 / BGM 太单一 / 给这几条视频配音乐 / AI 原创配乐”时使用。
author: 东木 (woshidongmu)
homepage: https://github.com/woshidongmu/dongmu-skill
---

# video-bgm：短视频内容原生配乐与响度闪避工作流

核心原则：**配乐是内容的情绪底色，不是流水线背景噪音。** 严禁在同一批多条视频上机械套用同一首合成器通用曲；每条视频按其题材、叙事转折与讲述人语速独立定调，做到**一题一曲、纯器乐零抢词、满时长零硬切循环、响度实测对齐**。

依赖说明与命令行示例见 [README.md](README.md)。

---

## 标准 6 步工作流

### 第 1 步：剖析单条视频的情绪弧线与精确时长
在选曲或生成前，先读取该条视频的定稿文案/字幕时间轴与总时长 `T`（秒）：
1. **定情绪底色与叙事转折**：识别题材象限（人文故事 / 岁末独白 / 户外松弛 / 商业决策 / 亲子治愈 / 科技视野 / 悬念排雷 / 东方哲思）以及中后段是否有情绪升华点（例如前半段平静铺陈、后半段进入人物故事或金句收束）。
2. **锁目标时长**：目标配乐时长设为 `ceil(T) + 2` 秒（使用 `SeedMusic 1.0` 等支持 `30–360s` 的模型时，常规 1–3.5 分钟短视频均可 **1:1 满时长一镜到底生成**，彻底消灭短曲硬循环接缝）。
3. **同批防撞检查**：同一批次多条视频的主奏乐器、BPM 区间与调式应错开（例如：第 1 条大提琴+钢琴 72BPM、第 2 条毛毡独奏钢琴 66BPM、第 3 条原声指弹木吉他 94BPM）。

### 第 2 步：确定配器方案（查配器词典）
按题材查阅 [references/mood-instrumentation-guide.md](references/mood-instrumentation-guide.md) 锁定：
- **主奏与协奏乐器**（口播优先原声乐器：毛毡钢琴 Felt Piano、独奏大提琴 Solo Cello、原声指弹木吉他 Fingerstyle Acoustic Guitar、室内暖弦乐 Warm Chamber Strings）；
- **BPM 呼吸区间**（匹配讲述人语速，避免快节奏电子鼓点、Trap Hi-hat 或刺耳高频合成器与人声打架）；
- **硬性负向约束**：口播视频配乐必须 **100% 纯器乐（Pure Instrumental, strictly no vocals, no singing, no humming, no spoken words）**。

### 第 3 步：双轨供给（AI 满时长原创主轨 + 本地纯器乐库备选）

#### A. 主轨：即梦 `SeedMusic 1.0` 原创 1:1 满时长配乐（可选，已装 `dreamina-canvas` 时启用）
1. **三段式动态叙事提示词公式**：
   > `[纯器乐声明] + [风格与情绪定调 + 精确 BPM] + [分段编曲演进：前段留白铺陈 -> 中后段乐器温暖加入 -> 尾段自然舒缓收束] + [混音让位要求：中频温润留白不抢人声、无鼓点轰鸣、无任何人声哼唱]`
2. **独立画布提交、等待与下载**（新建或复用专属配乐画布时不覆盖用户默认画布，通过 `--project-id` 定向提交）：
   ```bash
   dreamina-canvas node create audio \
     --project-id '<配乐画布ID>' \
     --mode music \
     --model seed_music_1.0 \
     --duration <ceil(T)+2> \
     --title '<视频简称>_专属配乐' \
     --prompt '<完整音乐提示词>' \
     --run --non-interactive --format json
   ```
   受理后等待任务完成并下载 `.mp3`，下载后确保权限可读（`chmod 644 <file>`，避免部分 CLI 默认 `0600` 权限导致本地预览服务无法读取）。

#### B. 副轨：检索用户本地纯器乐曲库配 2–3 首备选
从技能目录运行 `scripts/bgm_tool.py` 扫描用户指定的本地纯器乐目录或已有 `bgm_catalog.json`（自动跳过 `歌/`、`vocals/` 等人声曲目目录）：
```bash
python3 scripts/bgm_tool.py scan \
  --bgm-dir "<用户本地纯器乐目录>" \
  --mood "<情绪或乐器关键词，可留空>"
```
为每条视频搭配 2–3 首不同层次的纯器乐备选，方便切换对比。

### 第 4 步：听审门禁（必做，禁止盲挂）
对生成的 AI 配乐或新选音频，须抽听前段与中后段高潮区（如宿主支持音频读取工具则直接听审，否则请用户快速试听确认），核验三项：
1. **100% 无人声/无哼唱/无伪人声采样**；
2. **中频（`1kHz–3.5kHz`）干净克制**，无刺耳高频或密集鼓点抢夺口播注意力；
3. **分段情绪转折与文稿内容贴合**。不合格则调整配器提示词重出或更换备选。

### 第 5 步：实测 LUFS 响度对齐与人声让位混音
不同音频原始响度相差可达 `10+ dB`（AI 生成音乐通常在 `-11 ~ -13 LUFS`，古典独奏钢琴常在 `-18 ~ -24 LUFS`），不要凭感觉硬调百分比音量，统一通过 `scripts/bgm_tool.py` 实测对齐：

1. **单曲实测（查时长 / Integrated LUFS / True Peak / 基准补偿值）**：
   ```bash
   python3 scripts/bgm_tool.py measure "<音频路径>"
   ```
2. **注册到项目曲库清单（自动 `chmod 644` + 实测 `ref_lufs` + 幂等更新 `bgm_catalog.json`）**：
   ```bash
   python3 scripts/bgm_tool.py register \
     --file "<音频路径>" \
     --id "<唯一英文ID>" \
     --group "AI原创配乐" \
     --name "<展示名称>" \
     --desc "<配器与BPM简述>" \
     --catalog "<项目 bgm_catalog.json 路径>"
   ```
3. **一键合成「2600Hz 人声让位 EQ + 动态侧链闪避 + -16 LUFS 终混母带」**：
   ```bash
   python3 scripts/bgm_tool.py mix-preview \
     --voice "<人声干声.wav>" \
     --bgm "<配乐文件>" \
     --gain-db -8.5 \
     --out "<输出混音.wav>"
   ```

### 第 6 步：响度定标参数与交付清单
- **响度计算基准**：
  - 混音端按 `target_lufs = -19.5 + gain_db` 对齐 BGM 基底，并在 `2600Hz` 做 `-2.5 dB`（`Q=1.2`）人声清晰度让位，讲话段叠加 `0.72x`（约 `-2.85 dB`）平滑包络闪避，最终整轨母带定标至 `-16.0 LUFS / -1.8 dBTP`；
  - 预览播放端如需与后端混音同构，使用 `offset_db = -35.5 - ref_lufs`、`total_db = offset_db + gain_db + 16.0`。
- **推荐初始 `gain_db`**：
  - 清透木吉他 / 温暖室内弦乐：**`-8.5 dB`**（未闪避 `-28.0 LUFS`，讲话段闪避后约 `-30.8 LUFS`）；
  - 深夜复盘 / 极简独白毛毡钢琴：**`-9.5 ~ -10.0 dB`**（更内敛，气口处自然托底）；
  - 户外无口播空镜或情绪留白片段：包络会自动回升至 `1.0x` 不闪避。
- **交付必带信息**：说明每条视频的主配乐配器、BPM、时长、`gain_db` 设定、实测 LUFS 与备选曲目；若使用了 AI 音乐画布生成，一并附上画布链接便于复用与微调。

---

## 下一步与工具箱导航

本技能来自 **东木（woshidongmu）** 的短视频与内容研究工具箱 [`dongmu-skill`](https://github.com/woshidongmu/dongmu-skill)。
如需串联上下游环节（例如：口播转字幕 → 加竖屏动态 B-roll → 定制专属配乐混音）或检查工具箱更新，可在对话中输入 `/dongmu`。
