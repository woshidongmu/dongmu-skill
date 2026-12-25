# 音视频转 SRT（subtitle-srt）

把本地录音或视频转换为带时间轴的 SRT。默认用腾讯云普通话录音文件识别，再按中文短视频口播「一拍一重音」习惯断句，并支持从本地识别缓存零成本重新排字幕。

## 准备

- Python 3.9 或以上。
- 用于视频或音频转换的 FFmpeg，安装后用 `ffmpeg -version` 检查能否在终端调用。
- 开通腾讯云语音识别：进入 [语音识别控制台](https://console.cloud.tencent.com/asr) 开通服务，再到 [API 密钥管理](https://console.cloud.tencent.com/cam/capi) 准备用于录音文件识别和查询任务的 `SecretId`、`SecretKey`。计费以账号的资源包和服务页面为准。

解压后进入包含 `SKILL.md` 的目录（macOS / Linux Bash & Zsh 示例）：

```bash
python3 -m venv "$HOME/.local/share/subtitle-srt-venv"
source "$HOME/.local/share/subtitle-srt-venv/bin/activate"
python -m pip install -r requirements.txt
```

Windows 可用 `py -m venv .venv` 创建虚拟环境，运行 `.venv\Scripts\python.exe -m pip install -r requirements.txt`，后续使用同一个虚拟环境的 Python。

向当前终端进程注入 `TENCENTCLOUD_SECRET_ID` 和 `TENCENTCLOUD_SECRET_KEY`（推荐隐藏输入）：

```bash
printf 'SecretId '
read -rs TENCENTCLOUD_SECRET_ID
printf '\nSecretKey '
read -rs TENCENTCLOUD_SECRET_KEY
printf '\n'
export TENCENTCLOUD_SECRET_ID TENCENTCLOUD_SECRET_KEY
```

## 运行

```bash
python transcribe.py "/path/to/example.mp4" -o "/path/to/example.srt"
```

脚本在目标位置写入 `.srt`，并在同目录 `.cache/` 保存识别 JSON。转换后 5 MB 内的音频可直接提交；更长音频可传入已获授权的短期 HTTPS 音频链接（接口说明见 [腾讯云录音文件识别](https://cloud.tencent.com/document/api/1093/37823)）。

利用缓存零费用重排断句：

```bash
python transcribe.py --from-cache "/path/to/.cache/example.json" -o "/path/to/revised.srt"
```

### 常用参数与词表配置

- `--target-len`：调整每条字幕的目标可见字宽（断句与呼吸节奏细则见 [SKILL.md](SKILL.md)）。
- `--keep-raw`：额外保留一份句级原始识别对照稿。
- `--no-correct` / `--no-substitute`：关闭默认常见术语纠错（`config/corrections.json`）或自定义替换（`config/substitutions.json`）。
- **按需配置敏感词轻量脱敏**：`config/substitutions.json` **默认为空数组 `[]`**，100% 保留你原本的口播用词；如果你的特定赛道在短视频平台需要对个别高敏词做缩写（例如 `[["高风险词", "缩写"]]`），按需编辑该文件即可，每次运行自动热加载。

---

> **出处**：东木开源工具箱 [`woshidongmu/dongmu-skill`](https://github.com/woshidongmu/dongmu-skill)（全网同名「**我是东木**」）｜安装整套工具或串联上下游工作流可在 Agent 中输入 `/dongmu`｜使用条款见仓库根目录 [LICENSE](../../LICENSE)。
