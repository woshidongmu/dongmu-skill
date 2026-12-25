# 音视频转 SRT

把本地录音或视频转换为带时间轴的 SRT。默认用腾讯云普通话录音文件识别，再按短视频口播习惯断句。可以从识别缓存重新排字幕。

## 准备

- Python 3.9 或以上。
- 用于视频或音频转换的 FFmpeg，安装后用 `ffmpeg -version` 检查能否在终端调用。
- 开通腾讯云语音识别。进入 [语音识别控制台](https://console.cloud.tencent.com/asr) 开通服务，再到 [API 密钥管理](https://console.cloud.tencent.com/cam/capi) 准备用于录音文件识别和查询任务的 SecretId、SecretKey。计费以账号的资源包和服务页面为准。

解压后进入包含 `SKILL.md` 的目录。以下示例适用于 macOS 和 Linux 的 Bash／Zsh。

```bash
python3 -m venv "$HOME/.local/share/subtitle-srt-venv"
source "$HOME/.local/share/subtitle-srt-venv/bin/activate"
python -m pip install -r requirements.txt
```

Windows 可用 `py -m venv .venv` 创建虚拟环境，运行 `.venv\Scripts\python.exe -m pip install -r requirements.txt`，后续使用同一个虚拟环境的 Python。

用已有的密钥管理工具向进程注入 `TENCENTCLOUD_SECRET_ID` 和 `TENCENTCLOUD_SECRET_KEY`。也可以在当前终端隐藏输入。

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
python transcribe.py "/path/to/example.mp3" -o "/path/to/example.srt"
```

脚本在目标位置写入 SRT，在同目录的 `.cache/` 保存识别 JSON。支持的音频在 5 MB 内可直接提交。否则可传入已获授权的短期 HTTPS 音频链接。使用 URL 时可通过 `-o` 指定文件名。接口要求见 [腾讯云录音文件识别](https://cloud.tencent.com/document/api/1093/37823)。

```bash
python transcribe.py --from-cache "/path/to/.cache/example.json" -o "/path/to/revised.srt"
```

- `--keep-raw` 保留句级识别对照稿。
- `--no-correct --no-substitute` 关闭默认纠错和词语替换。
- `--target-len` 可调整每条字幕的目标字宽。断句与时长规则见 [SKILL.md](SKILL.md)。
- 终端提示找不到凭证时，检查两个变量是否对当前 Python 进程可见。服务返回错误码时，按控制台回执检查权限、引擎或源文件。

让 AI 代跑时，可以说「用 `$subtitle-srt` 把这段录音转成 SRT，保持原词，把最长和读起来过快的字幕标出来」。音频、字幕和缓存由使用者保存和删除。

---

> **出处**：东木开源工具箱 [`woshidongmu/dongmu-skill`](https://github.com/woshidongmu/dongmu-skill)（全网同名「**我是东木**」）｜安装整套工具或串联上下游工作流可在 Agent 中输入 `/dongmu`｜使用条款见仓库根目录 [LICENSE](../../LICENSE)。
