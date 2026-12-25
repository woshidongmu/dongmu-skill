# 微信朋友圈截图归档（Agent Skill）

这是一个开箱即用的 **macOS 微信朋友圈归档 Skill**，兼容 **Claude Code / Codex / Antigravity / Cursor / Grok Bot** 等支持标准 Agent Skill 的 AI 工具。

它通过**纯屏幕截图 + macOS 本机 Apple Vision OCR + 受保护窗口点击**，自动逐条打开你的微信个人相册（或好友的个人相册），把完整配文、发布时间、原图和视频封面归档到本地，并生成：
- 全文 Markdown 文档（图文混排）
- 结构化 `posts_full.json`
- 按月份整理好的「年度回顾素材」文件夹与 `总目录.md`、`全年配文.txt`

> **隐私与安全**：全程**只截屏、不读微信数据库、不注入、不 Hook**；所有 OCR 识别均在你自己的 Mac 本机离线完成；绝不点赞、评论、转发、点链接，抓自己相册时绝不碰删除/`...`/发圈按钮。

---

## 一、环境要求

- **macOS**（Apple Silicon 或 Intel Mac 均可，需支持 Apple Vision OCR）
- **Mac 微信桌面端**（推荐微信 4.x，需在微信「设置 → 通用 → 外观」中保持**浅色模式**）
- **Xcode Command Line Tools**（含 `swiftc`，如未安装可在终端执行 `xcode-select --install`）
- **Python 3.9+**（`setup.sh` 会自动检测并创建独立虚拟环境，国内网络不通时自动切换清华镜像源，不污染系统 Python）

---

## 二、安装方法

1. 解压 `wechat-moments-archive-skill.zip`，得到 `wechat-moments-archive/` 文件夹。
2. 将整个 `wechat-moments-archive/` 目录放到你所用 AI 工具的 Skills 目录中（按需选择其一或软链到多个）：
   - **通用 Agents / Codex**：`~/.agents/skills/wechat-moments-archive` 或 `~/.codex/skills/wechat-moments-archive`
   - **Claude Code**：`~/.claude/skills/wechat-moments-archive`
   - **Cursor / Antigravity / 其他工具**：放入对应的项目或全局 `skills/` 目录即可。
3. 在终端执行一次初始化脚本（只需做一次，会创建 `.venv`、安装 `Pillow` 和 `numpy`、并编译原生 Swift 助手）：

```bash
bash /你的Skill路径/wechat-moments-archive/scripts/setup.sh
```

---

## 三、授予 macOS 必要权限（非常关键）

打开 **系统设置 → 隐私与安全性**，为你使用的终端（系统自带 **终端 Terminal**，或 **iTerm2** 等；若主要通过 AI 助手自动唤起抓取，请务必给系统自带 **Terminal** 开启）开启以下两项权限：

1. **屏幕录制**（Screen Recording）
2. **辅助功能**（Accessibility）

开启后，**完全退出（`Command + Q`）并重新打开该终端**，然后运行检查命令确认两项均为「已开启」：

```bash
/你的Skill路径/wechat-moments-archive/scripts/.venv/bin/python \
  /你的Skill路径/wechat-moments-archive/scripts/moments.py check
```

> 首次启动抓取脚本时，系统还会弹出一次 **「“终端”想要控制“微信 / System Events”」** 的自动化权限确认框，点击 **「好 / 允许」** 即可。

---

## 四、怎么发给你的 AI 助手使用

安装好 Skill 后，先把微信外观切为**浅色模式**，在 Mac 微信中打开目标人的个人朋友圈相册（保持默认最窄窗口宽度约 `560`，不要手动拉宽），然后直接对你的 AI 助手说：

- **归档自己的朋友圈**：
  > 「帮我用 wechat-moments-archive 归档我自己的 2026 年朋友圈，我的微信昵称叫「张三」，日期 2026-01-01 到 2026-12-31，输出保存到 `~/Documents/朋友圈归档/2026`。」
- **归档某位好友的朋友圈**：
  > 「帮我用 wechat-moments-archive 归档好友「李四」2026 年的朋友圈，输出到 `~/Documents/李四朋友圈2026`。」

AI 会先带你确认参数、提示你在微信里滚到相册顶部，接着先试跑 3 条核验无误后再全量抓取，并在结束后帮你检查验收。

---

## 五、手动命令行用法（也可直接自己跑）

```bash
SKILL="/你的Skill路径/wechat-moments-archive"

# 1. 试跑 3 条（抓自己相册）
bash "$SKILL/scripts/run_deep.sh" \
  --owner "张三" \
  --mode self \
  --start 2026-01-01 \
  --end 2026-12-31 \
  --out "$HOME/Documents/朋友圈归档/2026" \
  --max-posts 3

# 2. 确认无误后全量续抓（带瞬时抖动自动续跑）
bash "$SKILL/scripts/supervise.sh" \
  --owner "张三" \
  --mode self \
  --start 2026-01-01 \
  --end 2026-12-31 \
  --out "$HOME/Documents/朋友圈归档/2026"

# 3. 纯离线重建全文与年度回顾素材（不操作微信）
bash "$SKILL/scripts/run_deep.sh" --rebuild --out "$HOME/Documents/朋友圈归档/2026"
```

> 抓好友朋友圈时，只需把 `--mode self` 改为 `--mode friend`，并把 `--owner` 改为好友在微信里的显示名/备注名。

---

## 六、输出目录一览

所有数据都保存在你指定的 `--out` 目录中（绝不会污染 Skill 目录）：

| 文件 / 目录 | 说明 |
| --- | --- |
| `<联系人>_朋友圈_<范围>_全文.md` | 日期倒序的图文全文，可直接预览或导入笔记软件 |
| `posts_full.json` | 完整结构化数据，方便二次分析或写年终总结 |
| `images/` | 大图查看器裁边保存的原图，以及视频封面图 |
| `年度回顾素材/总目录.md` | 按月整理的条目索引与每月条数/图片统计 |
| `年度回顾素材/全年配文.txt` | 按时间正序串联的全部配文，适合做年度回顾写稿素材 |
| `deep_raw/` | 过程截图与运行日志（`run.log` / `supervise.log`） |

遇到暂停或异常情况，请查阅 [references/troubleshooting.md](references/troubleshooting.md)。

---

> **出处**：东木开源工具箱 [`woshidongmu/dongmu-skill`](https://github.com/woshidongmu/dongmu-skill)（全网同名「**我是东木**」）｜安装整套工具或串联上下游工作流可在 Agent 中输入 `/dongmu`｜使用条款见仓库根目录 [LICENSE](../../LICENSE)。
