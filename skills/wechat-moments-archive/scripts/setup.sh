#!/bin/bash
# 微信朋友圈截图归档 Skill —— 一键环境初始化脚本（macOS）
# 功能：
#   1. 检查 macOS 与 Xcode Command Line Tools（swiftc）
#   2. 创建 Skill 私有虚拟环境 scripts/.venv 并安装 Pillow、numpy
#   3. 预编译 native/Moments.swift 为原生助手 scripts/.build/moments-native
#   4. 运行离线中文 OCR 自测（selftest）
#   5. 检查微信窗口与系统「屏幕录制」「辅助功能」权限状态
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SKILL_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
VENV_DIR="$SCRIPT_DIR/.venv"
BUILD_DIR="$SCRIPT_DIR/.build"
NATIVE_SRC="$SCRIPT_DIR/native/Moments.swift"
NATIVE_BIN="$BUILD_DIR/moments-native"

# 清理从浏览器/微信/网盘下载解压后可能附带的 macOS Gatekeeper 隔离属性
xattr -dr com.apple.quarantine "$SKILL_ROOT" 2>/dev/null || true

RECREATE=0
SKIP_SELFTEST=0
for arg in "$@"; do
  case "$arg" in
    --recreate) RECREATE=1 ;;
    --skip-selftest) SKIP_SELFTEST=1 ;;
    -h|--help)
      cat <<'EOF'
用法：bash setup.sh [--recreate] [--skip-selftest]
  --recreate       重新创建 scripts/.venv 虚拟环境
  --skip-selftest  跳过离线中文 OCR 自测
EOF
      exit 0
      ;;
    *)
      echo "未知参数：$arg" >&2
      exit 2
      ;;
  esac
done

echo "=== 1/5 检查操作系统与 Xcode Command Line Tools ==="
if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "错误：本工具仅支持 macOS（依赖 Apple Vision OCR 与 CoreGraphics）。" >&2
  exit 1
fi

if ! xcode-select -p >/dev/null 2>&1 || [[ ! -x /usr/bin/swiftc ]] || ! /usr/bin/swiftc --version >/dev/null 2>&1; then
  echo "错误：未安装可用的 Xcode Command Line Tools（swiftc）。" >&2
  echo "请先在终端执行：xcode-select --install" >&2
  echo "在弹出的系统窗口中点击「安装」，安装完成后再重新运行本脚本。" >&2
  exit 1
fi
echo "已检测到 swiftc：$(/usr/bin/swiftc --version | head -n 1)"

echo ""
echo "=== 2/5 查找 Python 3 并初始化虚拟环境 ==="
pick_python() {
  local cand
  for cand in /opt/homebrew/bin/python3 /usr/local/bin/python3 "$(command -v python3 2>/dev/null || true)" /usr/bin/python3; do
    [[ -n "$cand" && -x "$cand" ]] || continue
    if "$cand" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then
      printf '%s\n' "$cand"
      return 0
    fi
  done
  return 1
}

BASE_PY="$(pick_python || true)"
if [[ -z "$BASE_PY" ]]; then
  echo "错误：未找到 Python 3.9 及以上版本。请先安装 Python 3（例如 brew install python）。" >&2
  exit 1
fi
echo "使用 Python：$BASE_PY ($("$BASE_PY" --version 2>&1))"

if [[ "$RECREATE" -eq 1 && -d "$VENV_DIR" ]]; then
  echo "正在重建虚拟环境：$VENV_DIR"
  rm -rf "$VENV_DIR"
fi

if [[ ! -x "$VENV_DIR/bin/python" ]]; then
  echo "正在创建虚拟环境：$VENV_DIR"
  "$BASE_PY" -m venv "$VENV_DIR"
fi

VENV_PY="$VENV_DIR/bin/python"
echo "正在安装依赖（Pillow、numpy）..."
if ! "$VENV_PY" -m pip install --disable-pip-version-check --timeout 15 -r "$SCRIPT_DIR/requirements.txt"; then
  echo "提示：默认 PyPI 源连接超时或失败，正在自动切换至国内镜像源（清华大学 TUNA）重试..."
  "$VENV_PY" -m pip install --disable-pip-version-check --timeout 30 \
    -i https://pypi.tuna.tsinghua.edu.cn/simple \
    --trusted-host pypi.tuna.tsinghua.edu.cn \
    -r "$SCRIPT_DIR/requirements.txt"
fi
"$VENV_PY" -c "import PIL, numpy; print('Python 依赖校验通过：Pillow', PIL.__version__, '/ numpy', numpy.__version__)"

echo ""
echo "=== 3/5 预编译原生 Swift 助手 ==="
mkdir -p "$BUILD_DIR"
TMP_MOD="$(mktemp -d "$BUILD_DIR/mod.XXXXXX")"
trap 'rm -rf "$TMP_MOD"' EXIT
/usr/bin/swiftc -O -module-cache-path "$TMP_MOD" "$NATIVE_SRC" -o "$BUILD_DIR/moments-native.tmp"
mv -f "$BUILD_DIR/moments-native.tmp" "$NATIVE_BIN"
chmod +x "$NATIVE_BIN"
echo "编译成功：$NATIVE_BIN"

if [[ "$SKIP_SELFTEST" -eq 0 ]]; then
  echo ""
  echo "=== 4/5 离线中文 OCR 自测 ==="
  if "$VENV_PY" "$SCRIPT_DIR/moments.py" selftest; then
    echo "离线 OCR 自测通过。"
  else
    echo "提示：离线 OCR 自测未能通过（如果在非图形登录会话中运行属正常现象，请在 Mac 桌面终端中再试）。" >&2
  fi
else
  echo ""
  echo "=== 4/5 已跳过离线自测 ==="
fi

echo ""
echo "=== 5/5 检查系统权限与微信窗口 ==="
if "$VENV_PY" "$SCRIPT_DIR/moments.py" check; then
  echo ""
  echo "环境与权限全部就绪，可以开始抓取。"
else
  echo ""
  echo "说明：上方提示的权限或微信窗口问题不影响安装本身。"
  echo "开始抓取前，请确认："
  echo "  1. 在「系统设置 → 隐私与安全性」中，给当前终端（Terminal / iTerm）同时开启「屏幕录制」和「辅助功能」，然后完全退出并重开终端；"
  echo "  2. 首次启动抓取时若弹出「“终端”想要控制“微信 / System Events”」，请点击「好 / 允许」；"
  echo "  3. 微信设置 → 通用 → 外观保持「浅色模式」，手动打开目标人的朋友圈相册窗口（保持默认最窄宽度约 560）并滚到顶部。"
fi
