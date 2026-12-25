#!/bin/bash
# 一条命令启动微信朋友圈 deep 深度抓取。
# 支持参数（透传给 deep.py）：
#   --owner 姓名       目标人微信显示名（抓自己相册时填本人微信昵称）
#   --mode self|friend 相册模式：self（自己相册）或 friend（好友相册）
#   --start YYYY-MM-DD 起始日期（含）
#   --end YYYY-MM-DD   结束日期（含）
#   --out 目录         输出目录（所有归档与日志写到这里，不污染 Skill 目录）
#   --max-posts N      本次最多抓 N 条（推荐首次试跑 --max-posts 3）
#   --resume           从断点续抓
#   --rebuild          离线重建全文 Markdown 与年度回顾素材（无需打开微信）
# 附加调度参数（仅本脚本使用）：
#   --no-wait          转交 Terminal.app 后立即返回（默认会同步等待抓取结束并返回真实退出码）
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

# 选择 Python：优先环境变量 MOMENTS_PYTHON，其次 Skill 私有 .venv
if [[ -n "${MOMENTS_PYTHON:-}" && -x "${MOMENTS_PYTHON}" ]]; then
  PY="$MOMENTS_PYTHON"
elif [[ -x "$SCRIPT_DIR/.venv/bin/python" ]]; then
  PY="$SCRIPT_DIR/.venv/bin/python"
else
  echo "错误：未找到虚拟环境 $SCRIPT_DIR/.venv/bin/python。" >&2
  echo "请先执行：bash \"$SCRIPT_DIR/setup.sh\"" >&2
  exit 1
fi

# 解析脚本自身参数（--no-wait）、--mode 与 --out，并过滤掉不透传给 deep.py 的参数
OUT_DIR=""
HAS_OUT_ARG=0
NO_WAIT=0
TARGET_MODE="${MOMENTS_MODE:-}"
if [[ -z "$TARGET_MODE" && -n "${MOMENTS_SELF:-}" ]]; then
  case "${MOMENTS_SELF}" in
    1|true|yes|self|own|me) TARGET_MODE="self" ;;
    *) TARGET_MODE="friend" ;;
  esac
fi

CLEAN_ARGS=()
ARGS=("$@")
i=0
while [[ $i -lt ${#ARGS[@]} ]]; do
  arg="${ARGS[$i]}"
  case "$arg" in
    --no-wait)
      NO_WAIT=1
      i=$((i + 1))
      continue
      ;;
    --self-album)
      TARGET_MODE="self"
      CLEAN_ARGS+=("$arg")
      ;;
    --mode)
      if [[ $((i + 1)) -ge ${#ARGS[@]} ]]; then
        echo "错误：参数 --mode 缺少值（self 或 friend）。" >&2
        exit 2
      fi
      TARGET_MODE="${ARGS[$((i + 1))]}"
      CLEAN_ARGS+=("$arg" "$TARGET_MODE")
      i=$((i + 2))
      continue
      ;;
    --mode=*)
      TARGET_MODE="${arg#--mode=}"
      CLEAN_ARGS+=("$arg")
      ;;
    --out|--output)
      if [[ $((i + 1)) -ge ${#ARGS[@]} ]]; then
        echo "错误：参数 $arg 缺少目录值。" >&2
        exit 2
      fi
      OUT_DIR="${ARGS[$((i + 1))]}"
      HAS_OUT_ARG=1
      CLEAN_ARGS+=("$arg" "$OUT_DIR")
      i=$((i + 2))
      continue
      ;;
    --out=*)
      OUT_DIR="${arg#--out=}"
      HAS_OUT_ARG=1
      CLEAN_ARGS+=("$arg")
      ;;
    --output=*)
      OUT_DIR="${arg#--output=}"
      HAS_OUT_ARG=1
      CLEAN_ARGS+=("$arg")
      ;;
    *)
      CLEAN_ARGS+=("$arg")
      ;;
  esac
  i=$((i + 1))
done

# --rebuild / --help 纯离线执行，直接运行不弹 Terminal
for arg in "${CLEAN_ARGS[@]+"${CLEAN_ARGS[@]}"}"; do
  if [[ "$arg" == "--rebuild" || "$arg" == "-h" || "$arg" == "--help" ]]; then
    exec "$PY" "$SCRIPT_DIR/deep.py" "${CLEAN_ARGS[@]}"
  fi
done

if [[ -z "$OUT_DIR" ]]; then
  if [[ -n "${MOMENTS_OUT:-}" ]]; then
    OUT_DIR="$MOMENTS_OUT"
  else
    OUT_DIR="$PWD/moments-archive"
  fi
fi

# 将 OUT_DIR 规范化为绝对路径（兼容 ~、中文与空格）
OUT_DIR="$("$PY" -c 'import os, sys; print(os.path.abspath(os.path.expanduser(sys.argv[1])))' "$OUT_DIR")"

# 若用户未显式传 --out，则补充绝对路径参数，防止转交 Terminal 后相对路径偏移
FORWARD_ARGS=()
if [[ "$HAS_OUT_ARG" -eq 0 ]]; then
  FORWARD_ARGS=("${CLEAN_ARGS[@]+"${CLEAN_ARGS[@]}"}" "--out" "$OUT_DIR")
else
  REWRITTEN=()
  i=0
  while [[ $i -lt ${#CLEAN_ARGS[@]} ]]; do
    arg="${CLEAN_ARGS[$i]}"
    case "$arg" in
      --out|--output)
        REWRITTEN+=("$arg" "$OUT_DIR")
        i=$((i + 2))
        continue
        ;;
      --out=*|--output=*)
        REWRITTEN+=("--out=$OUT_DIR")
        ;;
      *)
        REWRITTEN+=("$arg")
        ;;
    esac
    i=$((i + 1))
  done
  FORWARD_ARGS=("${REWRITTEN[@]}")
fi

# 检测当前进程是否已具备「屏幕录制 + 辅助功能」双权限：
# 若用户在已授权的 Terminal / iTerm2 / Warp 中直接运行，则原地执行，无需再新弹 Terminal.app。
has_local_permissions() {
  local native_bin="$SCRIPT_DIR/.build/moments-native"
  [[ -x "$native_bin" ]] || return 1
  local info
  info="$("$native_bin" check 2>/dev/null || true)"
  [[ "$info" == *'"screen_recording":true'* && "$info" == *'"accessibility":true'* && "$info" == *'"window_server":true'* ]]
}

if [[ "${MOMENTS_IN_TERMINAL:-}" != "1" ]] && has_local_permissions; then
  MOMENTS_IN_TERMINAL=1
fi

if [[ "${MOMENTS_IN_TERMINAL:-}" != "1" ]]; then
  mkdir -p "$OUT_DIR/deep_raw"
  RUN_LOG="$OUT_DIR/deep_raw/run.log"
  touch "$RUN_LOG"
  prev_lines="$(wc -l < "$RUN_LOG" | tr -d ' ')"

  # macOS BSD mktemp 要求模板以 XXXXXX 结尾（不可带 .sh 后缀），使用临时目录存放启动脚本与退出码
  work_tmp="$(mktemp -d "${TMPDIR:-/tmp}/moments_deep.XXXXXX")"
  launcher="$work_tmp/launch"
  rc_file="$work_tmp/rc"
  {
    printf '#!/bin/bash\n'
    printf 'rc=1\n'
    printf 'finish_launcher() {\n'
    printf '  local code=$?\n'
    printf '  if [[ ! -f %q ]]; then\n' "$rc_file"
    printf '    printf "%%s\\n" "${rc:-$code}" > %q && mv -f %q %q\n' "$rc_file.tmp" "$rc_file.tmp" "$rc_file"
    printf '  fi\n'
    printf '  rm -f %q\n' "$launcher"
    printf '}\n'
    printf 'trap '\''rc=130; exit 130'\'' INT TERM HUP\n'
    printf 'trap finish_launcher EXIT\n'
    printf 'export LANG=zh_CN.UTF-8 LC_ALL=zh_CN.UTF-8\n'
    for var in MOMENTS_OWNER MOMENTS_MODE MOMENTS_SELF MOMENTS_START MOMENTS_END MOMENTS_OUT MOMENTS_PYTHON; do
      if [[ -n "${!var:-}" ]]; then
        printf 'export %s=%q\n' "$var" "${!var}"
      fi
    done
    printf 'MOMENTS_IN_TERMINAL=1 bash %q' "$SCRIPT_DIR/run_deep.sh"
    for a in "${FORWARD_ARGS[@]}"; do
      printf ' %q' "$a"
    done
    printf '\nrc=$?\nexit "$rc"\n'
  } > "$launcher"
  chmod +x "$launcher"

  if ! osascript \
    -e "tell application \"Terminal\" to do script \"bash $launcher\"" \
    -e 'tell application "Terminal" to activate' >/dev/null; then
    rm -rf "$work_tmp"
    echo "错误：无法通过 AppleScript 唤起 Terminal.app（可能当前 AI 工具处于沙盒限制中，或尚未允许控制 Terminal）。" >&2
    echo "解决方法：" >&2
    echo "  1. 若在 Codex / Claude Code 等 AI 工具中运行，请授权脱离沙盒后重试；" >&2
    echo "  2. 或直接复制以下命令到已授权的 Mac「终端」窗口中运行：" >&2
    printf '     MOMENTS_IN_TERMINAL=1 bash %q' "$SCRIPT_DIR/run_deep.sh" >&2
    for a in "${FORWARD_ARGS[@]}"; do
      printf ' %q' "$a" >&2
    done
    printf '\n' >&2
    exit 1
  fi

  if [[ "$NO_WAIT" -eq 1 ]]; then
    echo "已在 Terminal 新窗口异步启动抓取；进度请查看 Terminal 窗口，运行日志：$RUN_LOG"
    exit 0
  fi

  echo "已在 Terminal 窗口启动抓取，正在同步等待本轮完成（日志：$RUN_LOG）..."
  printed="$prev_lines"
  ticks=0
  while [[ ! -f "$rc_file" ]]; do
    sleep 1
    ticks=$((ticks + 1))
    total_lines="$(wc -l < "$RUN_LOG" | tr -d ' ')"
    if [[ "$total_lines" -gt "$printed" ]]; then
      sed -n "$((printed + 1)),${total_lines}p" "$RUN_LOG"
      printed="$total_lines"
    fi
    # 兜底防护：若启动满 6 秒后 launcher 进程已意外消失（如被 kill -9）且未写 rc_file，避免死等
    if [[ "$ticks" -ge 6 ]] && (( ticks % 5 == 0 )) && [[ ! -f "$rc_file" ]]; then
      if ! pgrep -f "$launcher" >/dev/null 2>&1; then
        sleep 1
        [[ -f "$rc_file" ]] && break
        rm -rf "$work_tmp"
        echo "错误：Terminal 中的抓取进程已意外终止，请查看 $RUN_LOG" >&2
        exit 1
      fi
    fi
  done

  total_lines="$(wc -l < "$RUN_LOG" | tr -d ' ')"
  if [[ "$total_lines" -gt "$printed" ]]; then
    sed -n "$((printed + 1)),${total_lines}p" "$RUN_LOG"
  fi
  final_rc="$(cat "$rc_file" 2>/dev/null || echo 1)"
  rm -rf "$work_tmp"
  exit "$final_rc"
fi

mkdir -p "$OUT_DIR/deep_raw"

raise_moments() {
  TARGET_MODE_ENV="$TARGET_MODE" osascript <<'OSA' || return 1
set modeHint to system attribute "TARGET_MODE_ENV"
tell application id "com.tencent.xinWeChat" to activate
delay 0.6
tell application "System Events"
  set p to first process whose bundle identifier is "com.tencent.xinWeChat"
  set frontmost of p to true
  set targetWin to missing value
  if modeHint is "self" then
    set wsSelf to (windows of p whose name is "微信 (窗口)")
    if (count of wsSelf) > 0 then set targetWin to item 1 of wsSelf
  else if modeHint is "friend" then
    set wsFriend to (windows of p whose name is "朋友圈")
    if (count of wsFriend) > 0 then set targetWin to item 1 of wsFriend
  end if
  if targetWin is missing value then
    set wsAll to (windows of p whose name is "朋友圈" or name is "微信 (窗口)")
    if (count of wsAll) is 0 then error "找不到名为「朋友圈」或「微信 (窗口)」的微信窗口"
    set targetWin to item 1 of wsAll
  end if
  perform action "AXRaise" of targetWin
  try
    set curSize to size of targetWin
    set curW to item 1 of curSize
    set curH to item 2 of curSize
    if curW < 545 or curW > 580 then
      if curH < 720 then
        set targetH to 900
      else
        set targetH to curH
      end if
      set size of targetWin to {560, targetH}
    end if
  end try
end tell
OSA
}

for attempt in 1 2 3; do
  raise_moments && break
  sleep 1
  if [[ "$attempt" -eq 3 ]]; then
    echo "无法把微信朋友圈窗口置前。请确认：" >&2
    echo "  1. 已在 Mac 微信中手动打开目标人的个人朋友圈相册窗口（未最小化）；" >&2
    echo "  2. 若系统弹出「“终端”想要控制“微信 / System Events”」，请点击「好 / 允许」后重试。" >&2
    exit 2
  fi
done

sleep 1.5
"$PY" "$SCRIPT_DIR/deep.py" "${FORWARD_ARGS[@]}" 2>&1 | tee -a "$OUT_DIR/deep_raw/run.log"
exit "${PIPESTATUS[0]}"
