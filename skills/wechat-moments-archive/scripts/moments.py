#!/usr/bin/env python3
"""微信朋友圈截图归档工具。默认只显示帮助，只有 run / deep 会操作窗口。"""
import argparse
import fcntl
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from timeline import CFG, MARK, Frame, Timeline, align, configure, matching_words

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / ".build"
NATIVE = BUILD / "moments-native"
SOURCE = ROOT / "native" / "Moments.swift"
FIXTURE_SOURCE = ROOT / "native" / "Fixture.swift"
TERMINAL = {"before_start", "unchanged"}


class Problem(Exception):
    pass


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".pending-", delete=False) as tmp:
        try:
            tmp.write(data.encode("utf-8"))
            tmp.flush()
            os.fsync(tmp.fileno())
            tmp.close()
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def save(path, value):
    write_atomic(path, json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def execute(args):
    result = subprocess.run(args, capture_output=True, text=True)
    if result.returncode:
        raise Problem(result.stderr.strip() or f"{Path(args[0]).name} 返回 {result.returncode}")
    return result.stdout


def swift_tool(source, binary):
    BUILD.mkdir(parents=True, exist_ok=True)
    if not binary.exists() or binary.stat().st_mtime_ns < source.stat().st_mtime_ns:
        with (BUILD / "compile.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if not binary.exists() or binary.stat().st_mtime_ns < source.stat().st_mtime_ns:
                with tempfile.TemporaryDirectory(dir=BUILD) as tmp:
                    built = Path(tmp) / binary.name
                    execute(["/usr/bin/swiftc", "-O", "-module-cache-path", str(Path(tmp) / "modules"),
                             str(source), "-o", str(built)])
                    os.replace(built, binary)
    return binary


def native(*args):
    return execute([str(swift_tool(SOURCE, NATIVE)), *map(str, args)])


def fixture_tool():
    return swift_tool(FIXTURE_SOURCE, BUILD / "make-fixture")


def recognize(path, *, detail=False):
    # 列表缩略图里可能嵌着拼图，只有详情页用浅色外框补全媒体网格。
    options = () if detail else ("--list",)
    return json.loads(native("ocr", path, *options))


def pick(report, window_id):
    for window in report["windows"]:
        if window_id is None or window["id"] == window_id:
            return window
    return None


def check(window_id=None, verbose=True):
    report = json.loads(native("check"))
    window = pick(report, window_id)
    messages = []
    for key, label in [("screen_recording", "屏幕录制"), ("accessibility", "辅助功能")]:
        if verbose:
            print(f"{label}　{'已开启' if report[key] else '当前进程未获授权'}")
        if not report[key]:
            messages.append(f"在系统设置 → 隐私与安全性中给运行命令的终端（Terminal / iTerm）开启「{label}」，再重开终端。")
    if not report["window_server"]:
        messages.append("当前进程无法查看图形桌面的窗口列表，请在已登录的 Mac 桌面终端运行。")
    elif not report["windows"]:
        messages.append("当前桌面未找到普通微信窗口。请手动打开目标联系人的朋友圈相册窗口，并取消最小化。")
    elif window is None:
        messages.append("指定窗口编号已失效，请使用下列当前窗口编号。")
    if verbose:
        for w in report["windows"]:
            x, y, width, height = w["bounds"]
            selected = " ← 选定" if w == window else ""
            print(f"窗口 {w['id']}　{w['title'] or '（无标题）'}　{x:g},{y:g}　{width:g}×{height:g}{selected}")
    if messages:
        raise Problem("\n".join(messages))
    return window


@contextmanager
def session_lock(folder):
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / ".moments.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as e:
            raise Problem("此目录已有抓取或重建进程。") from e
        yield


def paths(folder, n):
    return folder / "raw" / f"{n:04}.png", folder / "ocr" / f"{n:04}.json"


def state_file(folder):
    return folder / "session.json"


def default_output_dir():
    env_out = os.environ.get("MOMENTS_OUT", "").strip()
    if env_out:
        return Path(env_out).expanduser()
    return Path.cwd() / "moments-archive"


def current_md_name():
    return CFG.md_filename(full=False)


def new_state(folder, layout):
    md_name = current_md_name()
    if any((folder / name).exists() for name in (md_name, "posts.json")) or any(
            (folder / sub).exists() and any((folder / sub).iterdir()) for sub in ("raw", "ocr")):
        raise Problem("目录含既有归档但无会话记录。请指定其他 --out 目录，以保留原件。")
    for sub in ("raw", "ocr"):
        (folder / sub).mkdir(exist_ok=True)
    state = dict(
        version=1,
        started_at=now(),
        owner=CFG.owner,
        mode=CFG.mode_name(),
        start=CFG.start.isoformat(),
        end=CFG.end.isoformat(),
        layout=layout or "auto",
        pages=[],
        pending=None,
        wheel_pending=False,
        target=None,
        stop={"code": "running", "detail": "正在抓取"},
    )
    save(state_file(folder), state)
    return state


def read_state(folder):
    s = load(state_file(folder))
    if s.get("version") != 1:
        raise Problem("此会话的记录格式无法识别，原文件已保留。")
    return s


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stored_page(folder, n, meta):
    png, result = paths(folder, n)
    if not png.is_file():
        raise Problem(f"缺少原图 {png}，请恢复原件后重建。")
    digest = sha(png)
    if meta.get("sha256", digest) != digest:
        raise Problem(f"{png.name} 与断点记录的校验值不同，请恢复对应原图。")
    if result.is_file():
        page = load(result)
        if (page.get("screen"), page.get("captured_at"), page.get("sha256")) != (n, meta["captured_at"], digest):
            raise Problem(f"{result.name} 与原图或抓取时间不匹配，请核对文件配对。")
        return page
    page = recognize(png)
    page.update(screen=n, captured_at=meta["captured_at"], sha256=digest, window=meta["window"])
    save(result, page)
    return page


def replay(folder, state):
    timeline = Timeline()
    for n, meta in enumerate(state["pages"], 1):
        timeline.add(Frame(stored_page(folder, n, meta)))
    return timeline


def finish_pending(folder, state, known_ocr=None):
    """仅把编号成对、时间已落盘的原图和 OCR 登记为已完成，中途退出可重复执行。"""
    meta = state["pending"]
    if not meta:
        return None
    n = len(state["pages"]) + 1
    png, result = paths(folder, n)
    if not png.exists():
        state["pending"] = None
        save(state_file(folder), state)
        return None
    if known_ocr is not None:
        page = dict(known_ocr, screen=n, captured_at=meta["captured_at"], sha256=sha(png), window=meta["window"])
        save(result, page)
    else:
        page = stored_page(folder, n, meta)
    next_state = dict(state, pages=state["pages"] + [dict(meta, sha256=page["sha256"])],
                      pending=None, wheel_pending=False)
    save(state_file(folder), next_state)
    state.update(next_state)
    return Frame(page)


def guard_args(window):
    return (window["id"], window["pid"], *window["bounds"][2:], window["title"])


def grab(window, temp_png):
    captured_at = now()
    current = json.loads(native("capture", *guard_args(window), temp_png))
    return dict(captured_at=captured_at, window=current)


def accept(folder, state, temp_png, meta, known_ocr=None):
    n = len(state["pages"]) + 1
    png, result = paths(folder, n)
    if png.exists() or result.exists():
        raise Problem(f"编号 {n:04} 已有文件且未登记为待恢复。请核对原件。")
    state["pending"] = meta
    save(state_file(folder), state)
    temp_png.chmod(0o600)
    os.replace(temp_png, png)
    return finish_pending(folder, state, known_ocr)


def stop_for(timeline, layout):
    _, _, boundary = timeline.result(layout)
    if boundary:
        return {"code": "before_start",
                "detail": f"第 {boundary['screen']:04} 屏出现早于 {CFG.start.isoformat()} 的日期（{boundary['label']}）。",
                "boundary": boundary}
    if timeline.streak >= 3:
        return {"code": "unchanged", "detail": "连续三张截图的列表画面相同，已停止滚动。"}
    return None


def markdown(result):
    def literal(text):
        return re.sub(r"([\\`*_{}\[\]()<>#!|])", r"\\\1", text)

    stat = result["capture"]
    lines = [f"# {CFG.owner_label()} · {CFG.range_title()}朋友圈", "",
             f"目标日期　{CFG.start.isoformat()} 至 {stat['through']}",
             f"已存截图　{stat['screens']} 屏　｜　整理条目　{len(result['posts'])} 条",
             f"停止原因　{stat['stop']['detail']}", ""]
    if stat["gaps_before"]:
        lines.extend(["衔接待核的截图　" + "、".join(f"{n:04}" for n in stat["gaps_before"]), ""])
    if stat["unread_screens"]:
        lines.extend(["未能辨出正文或媒体的截图　" + "、".join(f"{n:04}" for n in stat["unread_screens"]), ""])
    for notice in stat["visibility_text"]:
        lines.extend(["界面可见范围提示　" + literal(notice), ""])
    if stat["stop"]["code"] not in TERMINAL and stat["screens"]:
        lines.extend(["当前为部分归档，末屏底部条目可能还有后文。", ""])
    for post in result["posts"]:
        title = post["date"] or ("日期待核" + MARK)
        if post["time"]:
            title += " " + post["time"]
        lines.extend(["## " + title, ""])
        if post["body"]:
            length = max([2] + [len(x) for x in re.findall(r"`+", post["body"])]) + 1
            fence = "`" * length
            lines.extend([fence, post["body"], fence, ""])
        else:
            lines.extend(["（本条未识别到可见正文）", ""])
        media = post["media"]
        kinds = "、".join(media["types"]) or "无可确认的媒体标记"
        count = str(media["visible_image_count"]) + " 张" if media["visible_image_count"] is not None else "待核" + MARK
        lines.append(f"配图说明　{kinds}。可见配图 {count}，辨出缩略图 {media['visible_thumbnail_count']} 个。")
        if media["visible_image_count"]:
            lines.append("图中内容　" + "、".join(f"图{i}〔待补说明〕" for i in range(1, media["visible_image_count"] + 1)))
        elif media["types"] or media["visible_thumbnail_count"]:
            lines.append("媒体内容　〔待对照原图补记〕")
        if media["screen_labels"]:
            lines.append("媒体内文字或标记　" + " / ".join(map(literal, media["screen_labels"])))
        if post["date_label"]:
            lines.append("画面日期　" + post["date_label"])
        lines.extend(post["notes"])
        lines.extend(["来源截图　" + "、".join(f"[{n:04}](raw/{n:04}.png)" for n in post["screens"]), ""])
    return "\n".join(s + ("  " if s.startswith(("配图说明", "画面日期", "媒体内文字", "目标日期", "已存截图")) else "")
                     for s in lines).rstrip() + "\n"


def export(folder, state, timeline, reason):
    posts, notices, _ = timeline.result(state["layout"])
    last = state["pages"][-1]["captured_at"] if state["pages"] else state["started_at"]
    info = {
        "owner": CFG.owner_label(),
        "mode": CFG.mode_name(),
        "from": CFG.start.isoformat(),
        "through": min(CFG.end, datetime.fromisoformat(last).date()).isoformat(),
        "started_at": state["started_at"],
        "screens": len(state["pages"]),
        "layout": state["layout"],
        "stop": reason,
        "gaps_before": timeline.gaps,
        "unread_screens": timeline.empty,
        "visibility_text": notices,
    }
    result = {"capture": info, "posts": posts}
    md_path = folder / current_md_name()
    save(folder / "posts.json", result)
    write_atomic(md_path, markdown(result))
    return len(posts), md_path


def close_session(folder, state, timeline, reason):
    state["stop"] = reason
    save(state_file(folder), state)
    count, md_path = export(folder, state, timeline, reason)
    print(f"{reason['detail']} 已存 {len(state['pages'])} 屏，整理 {count} 条。\n{md_path}", flush=True)


def verify_resume(folder, state, window, timeline, probe):
    meta = grab(window, probe)
    previous = timeline.previous
    if sha(probe) == previous.page["sha256"]:
        return None
    ocr = recognize(probe)
    new = Frame(dict(ocr, screen=len(state["pages"]) + 1, captured_at=meta["captured_at"]))
    match = align(previous, new)
    if match and match.same:
        return None
    if (match and match.strong and match.shift < .012 and matching_words(previous, new)
            and previous.pixels and new.pixels):
        change = sum(abs(a - b) > 18 for a, b in zip(previous.pixels, new.pixels))
        if change < .014 * len(new.pixels):
            return None
    if state["wheel_pending"] and match and match.strong and .012 < match.shift <= .72:
        return accept(folder, state, probe, meta, ocr)
    raise Problem(f"当前位置未与 raw/{len(state['pages']):04}.png 对上。请对照该图恢复窗口大小和滚动位置，再执行 --resume。")


def _apply_common_config(args, stored=None):
    owner = args.owner if getattr(args, "owner", None) is not None else (
        os.environ.get("MOMENTS_OWNER", "").strip() or (stored or {}).get("owner") or ""
    )
    mode = args.mode if getattr(args, "mode", None) is not None else (
        os.environ.get("MOMENTS_MODE", "").strip() or (stored or {}).get("mode") or None
    )
    start = args.start if getattr(args, "start", None) is not None else (
        os.environ.get("MOMENTS_START", "").strip() or (stored or {}).get("start") or None
    )
    end = args.end if getattr(args, "end", None) is not None else (
        os.environ.get("MOMENTS_END", "").strip() or (stored or {}).get("end") or None
    )
    configure(owner=owner, mode=mode, start=start, end=end)


def run(args):
    folder = (args.output or default_output_dir()).expanduser().resolve()
    with session_lock(folder), tempfile.TemporaryDirectory(dir=folder, prefix=".pending-") as tmp:
        probe = Path(tmp) / "window.png"
        state = None
        timeline = Timeline()
        if state_file(folder).exists():
            if not args.resume:
                raise Problem("目录中已有会话。继续同一批请加 --resume，新批次可用 --out 指向空目录。")
            state = read_state(folder)
            _apply_common_config(args, stored=state)
            if args.layout and args.layout != state["layout"]:
                raise Problem("续抓使用会话中登记的版式。需要调整版式可运行 rebuild --layout。")
            finish_pending(folder, state)
            timeline = replay(folder, state)
            reason = stop_for(timeline, state["layout"])
            if reason:
                close_session(folder, state, timeline, reason)
                return
        elif args.resume:
            raise Problem("此目录没有 session.json。首次抓取请运行 run。")
        else:
            _apply_common_config(args)
        try:
            print(f"5 秒后读取选定窗口，请手动将「{CFG.owner_label()}」朋友圈窗口置于最前，并保持窗口中心可见。", flush=True)
            time.sleep(5)
            requested = args.window_id
            if requested is None and state and state.get("target"):
                requested = state["target"]["id"]
            window = check(requested, verbose=False)
            if state is None:
                state = new_state(folder, args.layout)
            added = 0
            if timeline.previous:
                frame = verify_resume(folder, state, window, timeline, probe)
                if frame:
                    timeline.add(frame)
                    added += 1
            state.update(target=window, wheel_pending=False, stop={"code": "running", "detail": "正在抓取"})
            save(state_file(folder), state)
            while True:
                reason = stop_for(timeline, state["layout"])
                if reason:
                    break
                if args.max_screens and added >= args.max_screens:
                    reason = {"code": "max_screens", "detail": f"达到本次上限 {args.max_screens} 屏，可续抓。"}
                    break
                if timeline.previous:
                    state["wheel_pending"] = True
                    save(state_file(folder), state)
                    native("scroll", *guard_args(window))
                    time.sleep(random.uniform(1.5, 3.0))
                meta = grab(window, probe)
                frame = accept(folder, state, probe, meta)
                timeline.add(frame)
                added += 1
                print(f"第 {len(state['pages']):04} 屏已保存，OCR {len(frame.page['lines'])} 行。", flush=True)
            close_session(folder, state, timeline, reason)
        except (KeyboardInterrupt, Problem, OSError, ValueError) as e:
            if state is not None:
                state = read_state(folder)
                timeline = replay(folder, state)
                stopped = isinstance(e, KeyboardInterrupt)
                reason = {"code": "interrupted" if stopped else "paused",
                          "detail": "手动中断，可从最后一屏续抓。" if stopped else f"已暂停。{e}"}
                close_session(folder, state, timeline, reason)
            raise


def rebuild(args):
    folder = (args.output or default_output_dir()).expanduser().resolve()
    if not state_file(folder).exists():
        raise Problem("此目录没有 session.json。")
    with session_lock(folder):
        state = read_state(folder)
        _apply_common_config(args, stored=state)
        if args.layout:
            state["layout"] = args.layout
        finish_pending(folder, state)
        timeline = replay(folder, state)
        reason = stop_for(timeline, state["layout"])
        if not reason:
            reason = state["stop"]
            if reason["code"] in TERMINAL or reason["code"] == "running":
                reason = {"code": "checkpoint", "detail": "已从本地断点重建，可续抓。"}
        close_session(folder, state, timeline, reason)


def selftest():
    # 只生成并识别离线样图，不触发窗口捕获或权限弹窗。
    BUILD.mkdir(parents=True, exist_ok=True)
    png = BUILD / "中文样图.png"
    execute([str(fixture_tool()), str(png)])
    geometry = json.loads(native("pixels", png))
    if len(geometry["tiles"]) != 2:
        raise Problem("样图缩略图几何检测未通过。")
    print("样图的两个缩略图已核验。", flush=True)
    page = recognize(png)
    save(BUILD / "样图识别.json", page)
    words = "".join(re.sub(r"\s+", "", r["text"]) for r in page["lines"])
    if "公园散步" not in words or "读书笔记" not in words:
        raise Problem("样图 OCR 未命中两段预期中文，请查看 .build/样图识别.json。")
    if not all(len(r["box"]) == 4 for r in page["lines"]) or len(page["tiles"]) != 2:
        raise Problem("样图的文字框或两个缩略图未通过核验。")
    print("中文 OCR 通过，识别出「公园散步」「读书笔记」，两块可见缩略图及文字坐标已核验。")


def positive(s):
    n = int(s)
    if n < 1:
        raise argparse.ArgumentTypeError("须为正整数")
    return n


def _deep_python():
    env_py = os.environ.get("MOMENTS_PYTHON", "").strip()
    if env_py and Path(env_py).is_file():
        return Path(env_py)
    venv_py = ROOT / ".venv" / "bin" / "python"
    if venv_py.is_file():
        return venv_py
    return Path(sys.executable)


def _add_common_args(cmd):
    cmd.add_argument("--out", "--output", dest="output", type=Path, default=None, metavar="目录",
                     help="输出目录（也可通过环境变量 MOMENTS_OUT 指定，默认当前目录下 moments-archive）")
    cmd.add_argument("--owner", type=str, default=None, help="目标人微信显示名（抓自己时为本人微信昵称）")
    cmd.add_argument("--mode", choices=["self", "friend"], default=None, help="相册类型：self（自己）或 friend（好友）")
    cmd.add_argument("--start", type=str, default=None, metavar="YYYY-MM-DD", help="起始日期（含），默认当年 1 月 1 日")
    cmd.add_argument("--end", type=str, default=None, metavar="YYYY-MM-DD", help="结束日期（含），默认起始年份 12 月 31 日")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    c = subs.add_parser("check", help="只查权限和微信窗口列表")
    c.add_argument("--window-id", type=positive)
    r = subs.add_parser("run", help="列表快抓：截图、滚动、整理（不进详情）")
    r.add_argument("--window-id", type=positive)
    r.add_argument("--max-screens", type=positive, metavar="N")
    r.add_argument("--resume", action="store_true")
    b = subs.add_parser("rebuild", help="只用已存原图和 OCR 重建列表归档")
    for cmd in (r, b):
        _add_common_args(cmd)
        cmd.add_argument("--layout", choices=["auto", "album", "feed"])
    o = subs.add_parser("ocr", help="识别指定本地图片，JSON 输出到标准输出")
    o.add_argument("image", type=Path)
    subs.add_parser("selftest", help="生成离线中文样图并验证本机 Vision OCR")
    subs.add_parser("deep", help="逐条打开详情抓完整配文与原图（参数见 deep.py -h）", add_help=False)
    if sys.argv[1:2] == ["deep"]:
        python = _deep_python()
        os.execv(str(python), [str(python), str(ROOT / "deep.py"), *sys.argv[2:]])
    args = parser.parse_args()
    if args.command == "check":
        check(args.window_id)
    elif args.command == "run":
        run(args)
    elif args.command == "rebuild":
        rebuild(args)
    elif args.command == "selftest":
        selftest()
    elif args.command == "ocr":
        print(json.dumps(recognize(args.image), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except (Problem, OSError, ValueError) as error:
        print(error, file=sys.stderr)
        sys.exit(2)
