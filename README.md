# dongmu-skill

东木一线实战沉淀的开源 **Agent Skills** 工具箱。

把日常跑通的短视频剪辑、配乐混音、对标研究与素材归档流程，拆成相互独立的原子技能。每一个 Skill 都可以单独拿走、直接装进你正在用的 AI Agent（Claude Code、Codex、Antigravity、Cursor、Trae Solo、豆包 Mac App 等）运行。

**当前版本**：`v1.0.0`

---

## 已开源 Skills 清单

### 短视频制作与后期

| Skill | 解决什么问题 | 依赖与运行方式 | 文档 |
|---|---|---|---|
| `subtitle-srt` | 音视频按中文短视频口播短句节奏自动断句，生成带精准时间轴的 `.srt` 字幕，支持缓存重排与词表纠错 | Python + 腾讯云录音文件识别（需自备密钥） | [查看说明](skills/subtitle-srt/README.md) |
| `srt-to-broll` | 分析 `.srt` 字幕自动识别高价值可视化节点，用 Remotion 批量生成 `9:16` 竖屏动态信息图 B-roll | Node.js + Remotion | [查看说明](skills/srt-to-broll/README.md) |
| `video-bgm` | 告别流水线通用 BGM：按情绪弧线与时长定制纯器乐（附 8 大题材配器词典），配合 `ebur128` 实测 LUFS 对齐、2600Hz 人声让位与动态侧链闪避一键混音 | Python + `ffmpeg`（混音需 `numpy`/`soundfile`；可选接即梦 SeedMusic） | [查看说明](skills/video-bgm/README.md) |

### 内容研究与素材归档

| Skill | 解决什么问题 | 依赖与运行方式 | 文档 |
|---|---|---|---|
| `xhs-benchmark-transcribe` | 抓取小红书 / 抖音对标账号全部作品数据导 Excel，并调用 Apple Silicon Mac 本机免费模型离线转写口播文案库 | 浏览器 + macOS Apple Silicon（离线零 API 费） | [查看说明](skills/xhs-benchmark-transcribe/README.md) |
| `wechat-moments-archive` | 纯屏幕截图 + 本机 Apple Vision OCR 离线归档微信个人相册（自己或好友），输出图文 Markdown 与按月年度素材库 | macOS + 微信 4.x（免 Hook、全本机离线） | [查看说明](skills/wechat-moments-archive/README.md) |

---

## 如何安装

### 方式一：通用一行命令（推荐，适用于 Codex / Claude Code / Antigravity / Cursor）

安装全部 Skill：

```bash
npx -y skills add woshidongmu/dongmu-skill -g --all
```

只安装单个 Skill（例如只装专属配乐混音）：

```bash
npx -y skills add woshidongmu/dongmu-skill -g --skill video-bgm
```

### 方式二：Claude Code 插件市场安装

```bash
claude plugin marketplace add woshidongmu/dongmu-skill
# 安装全部
claude plugin install dongmu-all@dongmu-skill
# 或按需只装单个，例如：
claude plugin install video-bgm@dongmu-skill
```

### 方式三：手动放入 Agent 技能目录

克隆或下载本仓库后，把 `skills/` 下任意一个包含 `SKILL.md` 的子文件夹复制到对应工具的技能目录即可：

- 通用目录（Antigravity / Codex / Trae Solo / 豆包 Mac App）：`~/.agents/skills/`
- Claude Code：`~/.claude/skills/`

---

## 目录结构

```text
dongmu-skill/
├── .claude-plugin/marketplace.json   # Claude Code 插件市场声明
├── skills/                           # 所有独立开源 Skill（每个子目录自包含 SKILL.md 与脚本）
│   ├── subtitle-srt/
│   ├── srt-to-broll/
│   ├── video-bgm/
│   ├── xhs-benchmark-transcribe/
│   └── wechat-moments-archive/
└── tools/
    ├── audit_public.py               # 发布前脱敏安检（扫描路径、私有词与疑似密钥）
    └── build_zips.py                 # 将每个 Skill 打包为独立 ZIP（供 Releases 分发）
```

---

## 本地校验与打包（维护者自用）

每次新增或修改 Skill 后、推送前先运行一次脱敏安检：

```bash
python3 tools/audit_public.py
```

如需构建各 Skill 独立 ZIP 包（输出到 `dist/`，不进 Git 版本库）：

```bash
python3 tools/build_zips.py
```

---

## 许可协议

本项目采用 [MIT License](LICENSE) 开源，可自由使用、修改与再分发。
