# video-bgm：短视频专属配乐定制与人声让位混音

拒绝多条口播视频机械套用同一首“通用背景音乐”。本 Skill 根据单条视频文案的情绪弧线与精确时长，提供从**配器选型 → AI 满时长纯器乐生成（或本机纯器乐库筛选）→ Agent 听审门禁 → `ebur128` 真实 LUFS 响度对齐 → 2600Hz 人声让位与动态侧链闪避混音**的完整工作流。

## 适合谁用

- 口播短视频、人物故事、Vlog、深度访谈创作者与剪辑师
- 希望告别短 BGM 硬切循环、解决音乐盖过人声或不同曲目音量忽大忽小的人

## 环境准备

1. **必需依赖**：
   - Python 3.9+
   - `ffmpeg` / `ffprobe`（macOS 可通过 `brew install ffmpeg` 安装）
2. **混音命令额外依赖**（仅运行 `mix-preview` 时需要；`measure` / `scan` / `register` 零第三方 Python 依赖）：
   ```bash
   pip install -r requirements.txt
   ```
3. **可选：AI 满时长原创纯器乐生成**
   - 如需通过命令行调用即梦（Dreamina）`SeedMusic 1.0` 按成片时长 1:1 定制原创纯器乐，安装并登录 `dreamina-canvas` CLI 即可；不调用 AI 生曲时，也可直接搭配你自己的本地纯器乐曲库使用。

## 配套脚本速查（`scripts/bgm_tool.py`）

```bash
# 1. 实测任意音频的真实时长、Integrated LUFS、True Peak 与响度补偿值
python3 scripts/bgm_tool.py measure /path/to/track.mp3

# 2. 检索本地纯器乐曲库（自动跳过带人声目录，支持按情绪/乐器筛选）
python3 scripts/bgm_tool.py scan --bgm-dir /path/to/your-bgm-folder --mood "钢琴"

# 3. 将新生成的配乐自动修正 0644 权限、实测 LUFS 并幂等注册进曲库清单 JSON
python3 scripts/bgm_tool.py register \
  --file /path/to/new_bgm.mp3 \
  --id "ai_01_felt_piano" \
  --group "AI原创配乐" \
  --name "深夜毛毡钢琴" \
  --desc "毛毡钢琴+暖弦 66BPM" \
  --catalog /path/to/bgm_catalog.json

# 4. 一键合成广播级成片混音轨（2600Hz 人声让位 EQ + 讲话段动态闪避 + -16 LUFS 母带）
python3 scripts/bgm_tool.py mix-preview \
  --voice /path/to/voice.wav \
  --bgm /path/to/track.mp3 \
  --gain-db -8.5 \
  --out /path/to/final_mix.wav
```

> 也支持通过环境变量 `VIDEO_BGM_DIR`（本地纯器乐文件夹）与 `VIDEO_BGM_CATALOG`（默认 `bgm_catalog.json` 路径）省去每次手传路径参数。

---

> **出处**：东木开源工具箱 [`woshidongmu/dongmu-skill`](https://github.com/woshidongmu/dongmu-skill)（全网同名「**我是东木**」）｜安装整套工具或串联上下游工作流可在 Agent 中输入 `/dongmu`｜使用条款见仓库根目录 [LICENSE](../../LICENSE)。
