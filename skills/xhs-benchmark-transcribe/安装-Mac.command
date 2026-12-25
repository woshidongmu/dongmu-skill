#!/usr/bin/env bash
set -euo pipefail

SKILL_NAME="xhs-benchmark-transcribe"
ASR_HOME="$HOME/.xhs-benchmark-asr"
ASR_VENV="$ASR_HOME/venv"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

# 补齐 macOS 常见 PATH，避免双击运行时找不到 ffmpeg / brew / python3
for p in "$HOME/.local/bin" /opt/homebrew/bin /usr/local/bin; do
  if [ -d "$p" ] && [[ ":$PATH:" != *":$p:"* ]]; then
    export PATH="$p:$PATH"
  fi
done

AUTO_MODE=0
SKIP_ASR=0
for arg in "$@"; do
  case "$arg" in
    --auto) AUTO_MODE=1 ;;
    --skip-asr) SKIP_ASR=1 ;;
  esac
done

pause_if_interactive() {
  if [ "$AUTO_MODE" -eq 0 ]; then
    read -r -p "$1" _
  fi
}

echo "=========================================================="
echo "  对标账号全量数据与文案提取 · 一键安装（M 芯片 Mac）"
echo "=========================================================="
echo ""

if [ ! -f "$SCRIPT_DIR/SKILL.md" ]; then
  echo "❌ 未在当前文件夹找到 SKILL.md，请先完整解压 ZIP 后再双击运行。"
  pause_if_interactive "按回车键退出..."
  exit 1
fi

ARCH="$(uname -m)"
IS_APPLE_SILICON=0
if [ "$(uname -s)" = "Darwin" ] && [ "${ARCH}" = "arm64" ]; then
  IS_APPLE_SILICON=1
  echo "✅ 检测到 Apple Silicon Mac（${ARCH}），支持本机离线免费转文字。"
else
  echo "⚠️  当前设备为 $(uname -s)/${ARCH}，非 M 芯片 Mac。"
  echo "   • Skill 规则与本地双榜筛选脚本可以正常安装使用；"
  echo "   • 本机免费转文字（MLX Qwen3-ASR）仅支持 M1/M2/M3/M4 芯片 Mac，将自动跳过。"
  SKIP_ASR=1
fi
echo ""

# 1. 检测 AI 工具目录
TOOL_NAMES=("Claude Code" "Codex" "Cursor" "Antigravity")
TOOL_ROOTS=("$HOME/.claude" "$HOME/.codex" "$HOME/.cursor" "$HOME/.gemini/antigravity")
TOOL_SKILLS=("$HOME/.claude/skills" "$HOME/.codex/skills" "$HOME/.cursor/skills" "$HOME/.gemini/antigravity/skills")

DETECTED_INDICES=()
for i in "${!TOOL_ROOTS[@]}"; do
  if [ -d "${TOOL_ROOTS[$i]}" ]; then
    DETECTED_INDICES+=("$i")
  fi
done

TARGET_DIRS=()
if [ "$AUTO_MODE" -eq 1 ]; then
  if [ "${#DETECTED_INDICES[@]}" -gt 0 ]; then
    for idx in "${DETECTED_INDICES[@]}"; do
      TARGET_DIRS+=("${TOOL_SKILLS[$idx]}")
    done
  else
    TARGET_DIRS+=("$HOME/.claude/skills" "$HOME/.codex/skills")
  fi
else
  if [ "${#DETECTED_INDICES[@]}" -gt 0 ]; then
    echo "【第 1 步】已检测到你电脑上安装过以下 AI 工具："
    for idx in "${DETECTED_INDICES[@]}"; do
      echo "  • ${TOOL_NAMES[$idx]}  ->  ${TOOL_SKILLS[$idx]}"
    done
    echo ""
    echo "直接按【回车】安装到以上全部工具；或输入数字单选（1=Claude Code, 2=Codex, 3=Cursor, 4=Antigravity, 5=自定义）："
    read -r -p "你的选择 [回车=全部安装]: " CHOICE
    if [ -z "$CHOICE" ]; then
      for idx in "${DETECTED_INDICES[@]}"; do
        TARGET_DIRS+=("${TOOL_SKILLS[$idx]}")
      done
    fi
  else
    echo "【第 1 步】未自动检测到常用 AI 工具目录，请选择安装位置："
    echo "  0. 同时安装到 Claude Code + Codex（不确定时推荐）"
    echo "  1. Claude Code  (~/.claude/skills)"
    echo "  2. Codex        (~/.codex/skills)"
    echo "  3. Cursor       (~/.cursor/skills)"
    echo "  4. Antigravity  (~/.gemini/antigravity/skills)"
    echo "  5. 手动拖入或粘贴其他文件夹路径"
    read -r -p "请输入编号 [回车默认 0]: " CHOICE
    CHOICE="${CHOICE:-0}"
  fi

  if [ "${#TARGET_DIRS[@]}" -eq 0 ]; then
    case "$CHOICE" in
      0) TARGET_DIRS+=("$HOME/.claude/skills" "$HOME/.codex/skills") ;;
      1) TARGET_DIRS+=("$HOME/.claude/skills") ;;
      2) TARGET_DIRS+=("$HOME/.codex/skills") ;;
      3) TARGET_DIRS+=("$HOME/.cursor/skills") ;;
      4) TARGET_DIRS+=("$HOME/.gemini/antigravity/skills") ;;
      5)
        read -r -p "请拖入或粘贴目标 skills 文件夹路径: " CUSTOM_DIR
        CUSTOM_DIR="${CUSTOM_DIR/#\~/$HOME}"
        CUSTOM_DIR="$(echo "$CUSTOM_DIR" | sed "s/^'//; s/'$//; s/^\"//; s/\"$//")"
        if [ -z "$CUSTOM_DIR" ]; then
          echo "❌ 路径为空，已取消安装。"
          pause_if_interactive "按回车键退出..."
          exit 1
        fi
        TARGET_DIRS+=("$CUSTOM_DIR")
        ;;
      *)
        echo "❌ 无效选项：${CHOICE}，已取消安装。"
        pause_if_interactive "按回车键退出..."
        exit 1
        ;;
    esac
  fi
fi

install_skill() {
  local base_dir="$1"
  local dest="$base_dir/$SKILL_NAME"
  mkdir -p "$base_dir"
  if [ -d "$dest" ]; then
    echo "↻ 检测到旧版本，正在更新：$dest"
    rm -rf "$dest"
  else
    echo "➜ 正在安装 Skill 到：$dest"
  fi
  mkdir -p "$dest"
  cp "$SCRIPT_DIR/SKILL.md" "$SCRIPT_DIR/README.md" "$dest/"
  for sub in agents references scripts examples; do
    if [ -d "$SCRIPT_DIR/$sub" ]; then
      cp -R "$SCRIPT_DIR/$sub" "$dest/$sub"
    fi
  done
  chmod +x "$dest/scripts/build_workbook.py" "$dest/scripts/transcribe.py" 2>/dev/null || true
}

echo ""
for dir in "${TARGET_DIRS[@]}"; do
  install_skill "$dir"
done
FIRST_DEST="${TARGET_DIRS[0]}/$SKILL_NAME"

# 2. 配置本机免费语音转文字环境（ffmpeg + mlx-audio + Qwen3-ASR）
setup_local_asr() {
  echo ""
  echo "----------------------------------------------------------"
  echo "【第 2 步】配置本机免费转文字环境（ffmpeg + Qwen3-ASR 模型）"
  echo "----------------------------------------------------------"

  if ! command -v python3 >/dev/null 2>&1; then
    echo "❌ 未检测到 Python 3，无法配置本地转文字环境。"
    echo "   请先安装 Python 3（https://www.python.org/downloads/）后再双击本脚本。"
    return 1
  fi

  # 检查/安装 ffmpeg
  if command -v ffmpeg >/dev/null 2>&1; then
    echo "✅ 已检测到 ffmpeg：$(command -v ffmpeg)"
  else
    echo "⚠️  未检测到 ffmpeg（用于从视频提取原声）。"
    if command -v brew >/dev/null 2>&1; then
      echo "➜ 正在通过 Homebrew 自动安装 ffmpeg..."
      brew install ffmpeg
    else
      echo "❌ 电脑未安装 Homebrew，无法自动安装 ffmpeg。"
      echo "   你可以先在终端安装 Homebrew，再重新双击本安装脚本："
      echo '   /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"'
      return 1
    fi
  fi

  # 创建独立虚拟环境（不污染系统 Python）
  mkdir -p "$ASR_HOME"
  if [ ! -x "$ASR_VENV/bin/python" ]; then
    echo "➜ 正在创建独立 Python 虚拟环境：$ASR_VENV"
    python3 -m venv "$ASR_VENV"
  else
    echo "✅ 复用已有虚拟环境：$ASR_VENV"
  fi

  echo "➜ 正在安装/检查 mlx-audio（首次约需 1-3 分钟）..."
  "$ASR_VENV/bin/python" -m pip install --upgrade pip -q >/dev/null 2>&1 || true
  if ! "$ASR_VENV/bin/python" -c "import mlx_audio" >/dev/null 2>&1; then
    "$ASR_VENV/bin/pip" install -i https://pypi.tuna.tsinghua.edu.cn/simple mlx-audio \
      || "$ASR_VENV/bin/pip" install mlx-audio
  else
    echo "✅ mlx-audio 已安装。"
  fi

  echo "➜ 正在通过国内镜像预下载 Qwen3-ASR-0.6B-8bit 模型（约 600MB，已下过会秒过）..."
  export HF_ENDPOINT="${HF_ENDPOINT:-https://hf-mirror.com}"
  "$ASR_VENV/bin/python" "$FIRST_DEST/scripts/transcribe.py" --download-model
  echo "✅ 本机免费转文字环境配置完成！"
}

if [ "$SKIP_ASR" -eq 0 ] && [ "$IS_APPLE_SILICON" -eq 1 ]; then
  if [ "$AUTO_MODE" -eq 1 ]; then
    setup_local_asr || echo "⚠️  本机转文字环境未完整配置，可稍后再次运行本脚本补装。"
  else
    echo ""
    echo "是否立即配置【本机离线免费转文字】环境？（自动装 ffmpeg / mlx-audio 并下载约 600MB 模型，以后转文字永久免费）"
    read -r -p "输入 y 安装，输入 n 跳过 [回车默认 y]: " INSTALL_ASR
    INSTALL_ASR="${INSTALL_ASR:-y}"
    if [[ "$INSTALL_ASR" =~ ^[Yy]$ ]]; then
      setup_local_asr || echo "⚠️  本机转文字环境未完整配置，不影响 Skill 主体和筛选脚本，可稍后再次双击补装。"
    else
      echo "已跳过本机转文字环境配置（以后随时可再次双击本脚本补装）。"
    fi
  fi
fi

# 3. 安装自检
echo ""
echo "----------------------------------------------------------"
echo "【第 3 步】正在进行安装自检..."
echo "----------------------------------------------------------"

if command -v python3 >/dev/null 2>&1; then
  TMP_CHECK="$(mktemp -d "${TMPDIR:-/tmp}/xhs-skill-check.XXXXXX")"
  trap 'rm -rf "$TMP_CHECK"' EXIT
  if python3 "$FIRST_DEST/scripts/build_workbook.py" \
    --input "$FIRST_DEST/examples/sample_rows.json" \
    --output "$TMP_CHECK/demo.xlsx" \
    --title "自检示例" >/dev/null 2>&1 && [ -s "$TMP_CHECK/demo.xlsx" ]; then
    echo "✅ Excel 指标表导出脚本（build_workbook.py）自检通过！"
  else
    echo "⚠️  Excel 导出脚本自检未通过，请检查 Python 3 环境。"
  fi
else
  echo "⚠️  未检测到 Python 3。"
fi

if [ -x "$ASR_VENV/bin/python" ]; then
  if "$ASR_VENV/bin/python" "$FIRST_DEST/scripts/transcribe.py" --check --offline >/dev/null 2>&1; then
    echo "✅ 本机离线免费转文字（ffmpeg + mlx-audio + Qwen3-ASR）自检通过！"
  else
    echo "ℹ️  本机转文字环境尚未完全就绪（可再次双击本脚本补装）。"
  fi
fi

echo "----------------------------------------------------------"
echo ""
echo "🎉 安装完成！重启或刷新你的 AI 工具即可生效。"
echo ""
echo "你可以直接复制下面这句话发给 AI（先把主页链接替换掉）："
echo "「请使用 xhs-benchmark-transcribe 技能，抓取这个对标账号的全部作品数据导出 Excel，并把所有视频用本机脚本转成口播文案素材库，账号名「对标账号」，输出到 ~/Downloads/对标账号。我已在 Chrome 登录。链接：<粘贴主页链接>」"
echo ""
pause_if_interactive "按回车键关闭窗口..."
