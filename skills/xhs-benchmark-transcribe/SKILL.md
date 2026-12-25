---
name: xhs-benchmark-transcribe
description: 给一个小红书或抖音对标账号主页链接，通过浏览器抓取全部作品数据（链接、发布日期、标题、标签、点赞、收藏、评论、分享、时长、简介）导出 Excel（.xlsx），并用 M 芯片 Mac 本机离线免费模型把所有视频转成口播文案素材库（每条一个 .md + _合集.md + _数据.jsonl）。
version: 2.0.0
author: 东木 (woshidongmu)
homepage: https://github.com/woshidongmu/dongmu-skill
---

# 对标账号全量数据与文案提取（M 芯片 Mac 本机免费版）

把一个**小红书或抖音主页链接**，变成一份**完整的 Excel 指标表 + 带互动数据的全量口播文案素材库**。

```
主页链接
  │  ① 接管已登录浏览器抓取全量作品与视频地址
  ▼
rows.json ──(scripts/build_workbook.py)──▶ <账号名>.xlsx（数据明细 + 汇总）
  │
  │  ② 本机免费离线转文字（scripts/transcribe.py：ffmpeg + Qwen3-ASR）
  ▼
素材库：文案/<日期>_<标题>.md ×N  +  _合集.md  +  _数据.jsonl
```

## 前置与边界

- **浏览器抓取**：使用当前可用浏览器能力（如 Claude in Chrome、Chrome DevTools MCP 或内置 Browser Agent 等）接管用户**已登录**的浏览器标签页。只做只读操作（导航、滚动、打开详情页、读 DOM / 嵌入状态 / meta 标签），**不点赞/评论/关注/发布，不读取 Cookie 或密码**。遇登录页、验证码或限流时立即停止并说明已抓到的范围。
- **本机免费转文字**：内置脚本使用安装脚本创建的独立环境 `~/.xhs-benchmark-asr/venv/bin/python`（M 芯片 Mac + `ffmpeg` + `mlx-audio` + `Qwen3-ASR-0.6B-8bit`），零 API 费用。
- **不主动扩写选题或改写文案**：默认只交付干净、完整、可追溯的 Excel 数据表和全量口播文案素材库，除非用户额外要求。

## 执行步骤

### 第 1 步：抓取主页全量数据 → 保存 `rows.json`
1. 阅读 [references/platforms.md](references/platforms.md)，按小红书或抖音的专属规则抓取。
2. 确认用户已在浏览器登录目标平台；接管目标主页，慢速滚动直到连续多次无新增作品（用户指定“先抓最近 N 条”时按范围停止）。
3. 按平台最优路径提取每条作品字段并归一化为 JSON 数组，保存到输出目录的 `rows.json`：

```json
[
  {
    "index": 1,
    "platform": "xiaohongshu",
    "publishDate": "2026-03-18",
    "title": "作品标题",
    "videoUrl": "https://...",
    "videoMediaUrl": "https://...（页面 og:video 或视频流直链，供本机提音频转文字）",
    "likeCount": 1240,
    "favoriteCount": 2180,
    "commentCount": 96,
    "shareCount": 145,
    "durationSec": 112,
    "tags": ["标签1", "标签2"],
    "description": "作品正文或简介",
    "postId": "作品ID",
    "sourceProfileUrl": "主页链接",
    "error": ""
  }
]
```

> 无法解析的行不要丢弃，在 `error` 字段记录原因。

### 第 2 步：导出 Excel 指标表（`.xlsx`）
运行纯 Python 标准库脚本（零第三方依赖），生成带「数据明细 + 汇总」两个 sheet 的工作簿：

```bash
python3 scripts/build_workbook.py \
  --input  /absolute/path/输出目录/rows.json \
  --output /absolute/path/输出目录/<账号名>.xlsx \
  --title  "<账号名>"
```

数据明细包含 15 列：`序号`、`平台`、`发布日期`、`标题`、`视频链接`、`点赞`、`收藏`、`评论`、`分享`、`时长秒`、`Tags`、`描述`、`笔记/视频ID`、`来源主页链接`、`错误`；汇总 sheet 自动统计作品数量、日期范围、总点赞/总收藏/总评论/总分享和解析错误数。

### 第 3 步：本机免费批量把视频转成口播文案素材库
直接把 `rows.json` 交给内置转写脚本（支持断点续跑，已转写条目自动跳过）：

```bash
~/.xhs-benchmark-asr/venv/bin/python scripts/transcribe.py \
  --rows   /absolute/path/输出目录/rows.json \
  --author "<账号名>" \
  --output /absolute/path/输出目录 \
  --offline
```

脚本会并发用 `ffmpeg` 从 `videoMediaUrl` 提取 16kHz 原声、调用本机 `Qwen3-ASR-0.6B-8bit` 免费转文字，并自动合并所有互动指标生成：
- `文案/<发布日期>_<标题>.md` ×N：每条独立文件（标题 + 发布日期 + 点赞/收藏/评论/分享 + 时长 + 标签 + 原链接 + 正文 + 口播文案）
- `_合集.md`：按发布日期倒序拼接的全部数据与文案
- `_数据.jsonl`：每行一条完整结构化记录

## 最终回复

保持简洁，汇报：
1. 抓到的作品总数、日期范围、解析错误数；
2. 转文字成功数与失败数（如有失败列出对应作品 ID）；
3. 最终输出路径（`<账号名>.xlsx`、`_合集.md`、`_数据.jsonl`、`文案/`）。

---

## 下一步与工具箱导航

本技能来自 **东木（woshidongmu）** 的短视频与内容研究工具箱 [`dongmu-skill`](https://github.com/woshidongmu/dongmu-skill)。
如需串联上下游环节（例如：口播转字幕 → 加竖屏动态 B-roll → 定制专属配乐混音）或检查工具箱更新，可在对话中输入 `/dongmu`。
