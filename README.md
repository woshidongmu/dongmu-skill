# dongmu-skill

[![Version](https://img.shields.io/badge/version-1.2.1-2563EB.svg?style=flat-square)](VERSION)
[![skills.sh](https://img.shields.io/badge/skills.sh-6%20skills-111827.svg?style=flat-square)](https://skills.sh/woshidongmu/dongmu-skill)
[![License](https://img.shields.io/badge/license-All%20Rights%20Reserved-16A34A.svg?style=flat-square)](LICENSE)

**本次更新（v1.2.1）：** 优化 `/dongmu` 国内静默更新检查速度与自动降级机制（支持 `DO_NOT_TRACK=1` 隐私开关），并已完成 `skills.sh` 目录收录；前序 v1.2.0 已升级 [`srt-to-broll`](skills/srt-to-broll/SKILL.md) v2.0 慢呼吸逐句锁拍与 [`subtitle-srt`](skills/subtitle-srt/SKILL.md)「一拍一重音」呼吸断句规范。

## dongmu-skill 是什么

`dongmu-skill` 是 **东木**（全网同名「**我是东木**」）从一线个人 IP 内容操盘与短视频制作中提炼出来的中文 AI Skills 工具箱，当前共 **6 个 Skill**。

安装到 Claude Code、Codex、Antigravity、Cursor、Trae Solo、豆包 Mac App 等支持 Skills 的 Agent 后，你可以直接让 Agent 帮你完成：

- 把一条口播原始音视频，按中文短视频呼吸节奏切出带精准时间轴的 `.srt` 短句字幕
- 从字幕里自动挑出高价值概念节点，用 Remotion 批量生成 `9:16` 竖屏动态信息图 B-roll
- 按单条文案情绪弧线定制满时长零循环纯器乐，并用 `ebur128` 实测 LUFS 对齐、`2600Hz` 人声让位与动态侧链闪避合成成片混音轨
- 给一个小红书或抖音对标账号主页链接，导出全部作品数据 Excel，并用 M 芯片 Mac 本机免费模型离线转写全量口播文案库
- 免 Hook 纯屏幕截图 + 本机 Apple Vision OCR 离线归档微信个人相册图文与原图，自动整理成按月年度回顾素材库

---

## 快速开始

**第 1 步：一行命令安装**

在终端运行：

```bash
npx -y skills add woshidongmu/dongmu-skill -g --all
```

*(使用 Claude Code 插件市场或只装单个 Skill，见下文[安装与更新详情](#安装与更新详情)。)*

**第 2 步：把素材或需求直接交给 `/dongmu`**

不用记每个子工具的英文名，直接在 Agent 对话框输入 `/dongmu` 加上你手头的材料：

```text
/dongmu 我刚录完这条口播视频 /path/to/raw.mp4，帮我出短句字幕、挑 3 个节点做竖屏 B-roll，再配一首不抢人声的钢琴大提琴 BGM 混好音
```

```text
/dongmu 帮我把这个小红书对标账号主页的全部作品数据导成 Excel，并离线转写成文案素材库：<粘贴主页链接>
```

第一次使用也可以直接输入 `/dongmu`，查看新手引导。

**第 3 步：运行东木视频里的三位编号（同款工作流）**

在「我是东木」视频里看到三位编号后，直接在对话框输入：

```text
/dongmu 001
```

把 `001` 换成视频给出的三位编号即可直接复现同款流程。想查看当前所有已公开的编号目录，输入 `/dongmu 隐藏款`。

---

## 工具箱全目录

### 统一入口

| Skill | 做什么 | 文档 |
|---|---|---|
| [`/dongmu`](skills/dongmu/SKILL.md) | **总调度台**。按手头素材自动串联上下游技能、运行视频三位编号同款工作流、静默检查与同步新版本 | [说明](skills/dongmu/README.md) |

### 短视频制作与后期

| Skill | 做什么 | 依赖与运行方式 | 文档 |
|---|---|---|---|
| [`subtitle-srt`](skills/subtitle-srt/SKILL.md) | 音视频按中文口播短句节奏自动断句，生成带时间轴的 `.srt` 字幕，支持缓存重排与词表纠错 | Python + 腾讯云录音文件识别（需自备密钥） | [说明](skills/subtitle-srt/README.md) |
| [`srt-to-broll`](skills/srt-to-broll/SKILL.md) | 分析 `.srt` 筛选真正有信息增量的完整句界节点，按语义隐喻定制慢呼吸逐句锁拍的 `9:16` 竖屏动态 B-roll | Node.js + Remotion | [说明](skills/srt-to-broll/README.md) |
| [`video-bgm`](skills/video-bgm/SKILL.md) | 拒绝流水线通用 BGM：按情绪弧线定制纯器乐（附 8 大题材配器词典），配合 `ebur128` LUFS 实测、`2600Hz` 人声让位与动态侧链闪避一键混音 | Python + `ffmpeg`（混音需 `numpy`/`soundfile`；可选接即梦 SeedMusic） | [说明](skills/video-bgm/README.md) |

### 内容研究与素材归档

| Skill | 做什么 | 依赖与运行方式 | 文档 |
|---|---|---|---|
| [`xhs-benchmark-transcribe`](skills/xhs-benchmark-transcribe/SKILL.md) | 抓取小红书 / 抖音对标主页全部作品数据导 Excel，并用 Apple Silicon Mac 本机免费模型离线转写口播文案库 | 浏览器 + macOS Apple Silicon（离线零 API 费） | [说明](skills/xhs-benchmark-transcribe/README.md) |
| [`wechat-moments-archive`](skills/wechat-moments-archive/SKILL.md) | 纯屏幕截图 + 本机 Apple Vision OCR 离线归档微信个人相册（自己或好友），输出图文 Markdown 与按月年度素材库 | macOS + 微信 4.x（免 Hook、全本机离线） | [说明](skills/wechat-moments-archive/README.md) |

---

## 安装与更新详情

以下命令均在终端运行：

### 1. Skills CLI（推荐，兼容 Codex / Claude Code / Antigravity / Cursor）

```bash
# 安装或更新全部 Skill（安装与更新是同一条命令）
npx -y skills add woshidongmu/dongmu-skill -g --all

# 只安装单个 Skill，例如只装专属配乐混音：
npx -y skills add woshidongmu/dongmu-skill -g --skill video-bgm
```

### 2. Claude Code 插件市场

```bash
claude plugin marketplace add woshidongmu/dongmu-skill
# 安装整套
claude plugin install dongmu-all@dongmu-skill
# 或只装单个
claude plugin install video-bgm@dongmu-skill
```

后续更新：

```bash
claude plugin marketplace update dongmu-skill
claude plugin update dongmu-all@dongmu-skill
```

### 3. 在对话里直接更新

装好后，平时调用 `/dongmu` 时每 24 小时会自动静默检查一次新版；你也可以随时在 Agent 对话里直接说：

```text
更新 dongmu-skill
```

> **更新检查与隐私说明**：静默更新检查优先经国内高速镜像拉取 `UPDATE.json`，仅附带当前工具箱版本号与本机纯随机匿名标识（`~/.dongmu-skill/client_id`）用于跨网络去重统计活跃与版本分布，**绝不采集设备信息，绝不上传任何本地文件、路径、密钥或对话内容**；超时或不可达时自动降级直连 GitHub 源。如需完全关闭匿名统计，设置环境变量 `DO_NOT_TRACK=1`（或 `DONGMU_NO_TELEMETRY=1`）即可不生成标识并直连 GitHub 源。

---

## 维护者本地自检（发版前运行）

```bash
# 1. 新增或修改 prompts/*.md 视频三位编号后，同步重算 SHA-256 索引
python3 tools/sync_prompts.py

# 2. 发布前运行全仓脱敏与结构完整性安检
python3 tools/audit_public.py

# 3. 按需打包独立 Skill ZIP（输出至 dist/，不进 Git）
python3 tools/build_zips.py
```

---

## 关于作者与反馈

- **作者**：东木｜个人 IP 操盘手（**视频号 / 小红书 / 抖音** 同名搜索：**「我是东木」**）
- **问题反馈与建议**：[提交 GitHub Issue](https://github.com/woshidongmu/dongmu-skill/issues)

---

## 版权与使用许可

本项目版权归 **东木（woshidongmu）** 所有，保留所有权利，完整条款见 [LICENSE](LICENSE)。

- **个人与自有业务免费使用**：你可以免费安装和使用本仓库中的 Skill，包括用于个人创作、自营账号，或在为你的客户提供代剪辑/代运营服务时交付由 Skill 生成的产出物，也可在个人设备上修改后自用。
- **禁止二次打包与转售**：未经书面许可，不得转载、镜像或搬运至其他代码库/网盘/社群，不得打包进其他工具合集、课程、训练营或作为引流赠品，不得出售 Skill 文件本身或去除作者署名，亦不得用于训练 AI 模型。**直接分享本仓库链接（`https://github.com/woshidongmu/dongmu-skill`）不受限制。**
- **商业与培训授权联系**：`191566077@qq.com`
