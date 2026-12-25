#!/bin/bash
# 微信朋友圈 deep 守护续跑脚本。
# 安全策略：仅当 deep.py 因「OCR 后画面发生变化，已取消输入。」（瞬时画面渲染波动，未发送任何输入）
# 异常退出时自动等待 6 秒后 --resume；正常完成（含到达起始日期 before_start）或其他任何暂停一律立即停下。
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
export LANG=zh_CN.UTF-8 LC_ALL=zh_CN.UTF-8

if [[ -n "${MOMENTS_PYTHON:-}" && -x "${MOMENTS_PYTHON}" ]]; then
  PY="$MOMENTS_PYTHON"
elif [[ -x "$SCRIPT_DIR/.venv/bin/python" ]]; then
  PY="$SCRIPT_DIR/.venv/bin/python"
else
  echo "错误：未找到虚拟环境 $SCRIPT_DIR/.venv/bin/python，请先运行 bash \"$SCRIPT_DIR/setup.sh\"" >&2
  exit 1
fi

MAX_RETRIES=30
NO_WAIT=0
OUT_DIR=""
HAS_OUT_ARG=0
PASS_ARGS=()
ARGS=("$@")
i=0
while [[ $i -lt ${#ARGS[@]} ]]; do
  arg="${ARGS[$i]}"
  case "$arg" in
    -h|--help)
      cat <<'EOF'
用法：bash supervise.sh [--max-retries N] [--no-wait] [透传给 run_deep.sh / deep.py 的参数...]
示例：
  bash supervise.sh --owner 张三 --mode self --start 2026-01-01 --end 2026-12-31 --out ~/Documents/moments-2026
说明：
  仅在出现「OCR 后画面发生变化，已取消输入。」瞬时退出时自动重试 --resume；
  到达起始日期（before_start）、手动中断或其他异常暂停时立即停止，不会盲目续跑。
  默认同步等待守护任务结束并返回真实退出码；加 --no-wait 可在转交 Terminal 后立即返回。
EOF
      exit 0
      ;;
    --no-wait)
      NO_WAIT=1
      ;;
    --max-retries)
      if [[ $((i + 1)) -ge ${#ARGS[@]} ]]; then
        echo "错误：参数 --max-retries 缺少正整数值。" >&2
        exit 2
      fi
      MAX_RETRIES="${ARGS[$((i + 1))]}"
      i=$((i + 2))
      continue
      ;;
    --max-retries=*)
      MAX_RETRIES="${arg#--max-retries=}"
      ;;
    --resume)
      # 内部每轮都会附加 --resume，避免重复传参
      ;;
    --out|--output)
      if [[ $((i + 1)) -ge ${#ARGS[@]} ]]; then
        echo "错误：参数 $arg 缺少目录值。" >&2
        exit 2
      fi
      OUT_DIR="${ARGS[$((i + 1))]}"
      HAS_OUT_ARG=1
      PASS_ARGS+=("$arg" "$OUT_DIR")
      i=$((i + 2))
      continue
      ;;
    --out=*|--output=*)
      OUT_DIR="${arg#*=}"
      HAS_OUT_ARG=1
      PASS_ARGS+=("$arg")
      ;;
    *)
      PASS_ARGS+=("$arg")
      ;;
  esac
  i=$((i + 1))
done

if [[ -z "$OUT_DIR" ]]; then
  if [[ -n "${MOMENTS_OUT:-}" ]]; then
    OUT_DIR="$MOMENTS_OUT"
  else
    OUT_DIR="$PWD/moments-archive"
  fi
fi

OUT_DIR="$("$PY" -c 'import os, sys; print(os.path.abspath(os.path.expanduser(sys.argv[1])))' "$OUT_DIR")"
if [[ "$HAS_OUT_ARG" -eq 0 ]]; then
  PASS_ARGS+=("--out" "$OUT_DIR")
else
  REWRITTEN=()
  i=0
  while [[ $i -lt ${#PASS_ARGS[@]} ]]; do
    arg="${PASS_ARGS[$i]}"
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
  PASS_ARGS=("${REWRITTEN[@]}")
fi

if [[ ! -f "$OUT_DIR/deep_state.json" ]]; then
  echo "错误：未在 $OUT_DIR 找到 deep_state.json。" >&2
  echo "请先用 run_deep.sh 试跑（例如 --max-posts 3）建立断点并核验无误后，再使用 supervise.sh 守护续跑。" >&2
  exit 2
fi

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
  prev_run_lines="$(wc -l < "$RUN_LOG" | tr -d ' ')"

  work_tmp="$(mktemp -d "${TMPDIR:-/tmp}/moments_supervise.XXXXXX")"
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
    printf 'MOMENTS_IN_TERMINAL=1 bash %q --max-retries %q' "$SCRIPT_DIR/supervise.sh" "$MAX_RETRIES"
    for a in "${PASS_ARGS[@]}"; do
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
    printf '     MOMENTS_IN_TERMINAL=1 bash %q --max-retries %q' "$SCRIPT_DIR/supervise.sh" "$MAX_RETRIES" >&2
    for a in "${PASS_ARGS[@]}"; do
      printf ' %q' "$a" >&2
    done
    printf '\n' >&2
    exit 1
  fi

  if [[ "$NO_WAIT" -eq 1 ]]; then
    echo "已在 Terminal 新窗口异步启动守护续跑；日志：$OUT_DIR/deep_raw/supervise.log"
    exit 0
  fi

  echo "已在 Terminal 窗口启动守护续跑，正在同步等待完成（日志：$OUT_DIR/deep_raw/supervise.log）..."
  printed="$prev_run_lines"
  ticks=0
  while [[ ! -f "$rc_file" ]]; do
    sleep 1
    ticks=$((ticks + 1))
    total_lines="$(wc -l < "$RUN_LOG" | tr -d ' ')"
    if [[ "$total_lines" -gt "$printed" ]]; then
      sed -n "$((printed + 1)),${total_lines}p" "$RUN_LOG"
      printed="$total_lines"
    fi
    if [[ "$ticks" -ge 6 ]] && (( ticks % 5 == 0 )) && [[ ! -f "$rc_file" ]]; then
      if ! pgrep -f "$launcher" >/dev/null 2>&1; then
        sleep 1
        [[ -f "$rc_file" ]] && break
        rm -rf "$work_tmp"
        echo "错误：Terminal 中的守护续跑进程已意外终止，请查看 $OUT_DIR/deep_raw/supervise.log" >&2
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
RUN_LOG="$OUT_DIR/deep_raw/run.log"
SUP_LOG="$OUT_DIR/deep_raw/supervise.log"
touch "$RUN_LOG"

FINAL_RC=0
for n in $(seq 1 "$MAX_RETRIES"); do
  prev_lines="$(wc -l < "$RUN_LOG" | tr -d ' ')"
  set +e
  MOMENTS_IN_TERMINAL=1 bash "$SCRIPT_DIR/run_deep.sh" --resume "${PASS_ARGS[@]}"
  rc=$?
  set -e

  last="$(tail -n +"$((prev_lines + 1))" "$RUN_LOG" | grep -v '^[[:space:]]*$' | tail -1 || true)"
  echo "[supervise $(date +%H:%M:%S)] round=$n rc=$rc last=$last" >> "$SUP_LOG"

  if [[ "$rc" -eq 0 ]]; then
    FINAL_RC=0
    break
  fi

  case "$last" in
    *"OCR 后画面发生变化，已取消输入。"*)
      echo "[supervise $(date +%H:%M:%S)] 瞬时画面变化，6 秒后自动续跑（第 $n/$MAX_RETRIES 次）..." | tee -a "$SUP_LOG"
      sleep 6
      ;;
    *)
      FINAL_RC="$rc"
      break
      ;;
  esac
done

echo "[supervise $(date +%H:%M:%S)] done rc=$FINAL_RC" >> "$SUP_LOG"
exit "$FINAL_RC"
