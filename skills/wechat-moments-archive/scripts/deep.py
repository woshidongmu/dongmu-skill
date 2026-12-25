"""deep：逐条打开微信个人相册详情，归档完整配文与原图。

只发送五种受保护输入：单击（配文／缩略图／全文／详情内图片）、详情返回箭头、详情内滚动、列表滚动、关闭大图。
任何识别异常或意外窗口都会立即暂停，现场截图保留在输出目录的 deep_raw/，核对后可 --resume 续抓。
"""
import argparse
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

from deep_archive import AnnualArchive
from deep_detail import DETAIL_TITLES, VIEWER_TITLES, Detail, header, loading_rows, stitch_long, viewer_crop
from deep_layout import Uncertain, album, already_done, displacement, owner_page, words
from moments import Problem, default_output_dir, native, now, recognize, save, session_lock, write_atomic
from timeline import CFG, MARK, compact, configure

STATE = "deep_state.json"
POSTS = "posts_full.json"
LIST_TITLES = {"朋友圈", "微信 (窗口)"}
ALLOWED = LIST_TITLES | DETAIL_TITLES | VIEWER_TITLES | {""}
MAX_DETAIL_SCROLLS = 14
MAX_LIST_SCROLLS = 1500


@dataclass
class Snap:
    path: Path
    image: Image.Image
    page: dict
    window: dict
    ids: list


def current_md_name():
    return CFG.md_filename(full=True)


def faded_detail(viewer, detail):
    """检测大图查看器画面是否只是详情页的压暗残影（未加载出独立大图）。"""
    a = np.asarray(detail.convert("L")).astype(float)
    b = np.asarray(viewer.convert("L")).astype(float)
    if a.shape != b.shape:
        return False
    H, W = a.shape
    x = a[int(.10 * H):int(.40 * H), int(.05 * W):int(.95 * W)].ravel()
    y = b[int(.10 * H):int(.40 * H), int(.05 * W):int(.95 * W)].ravel()
    if x.std() < 5:
        return False
    A = np.vstack([x, np.ones_like(x)]).T
    (k, c), _, _, _ = np.linalg.lstsq(A, y, rcond=None)
    return bool(k < .2 and np.abs(A @ [k, c] - y).mean() < 3)


def pause():
    time.sleep(random.uniform(.8, 2.))


def same_screen(a, b):
    """与 Swift 端 agrees() 同一口径：缩至 220 宽，任一通道差 >15 的像素不超过 max(5, 总数/1500)。"""
    A, B = Image.open(a).convert("RGB"), Image.open(b).convert("RGB")
    if A.size != B.size:
        return False
    w = 220
    h = max(1, min(900, A.height * w // A.width))
    x = np.asarray(A.resize((w, h)), dtype=int)
    y = np.asarray(B.resize((w, h)), dtype=int)
    return int((np.abs(x - y).max(axis=2) > 15).sum()) <= max(5, w * h // 1500)


class Desktop:
    """真实微信交互封装。每次输入均携带刚截的图与窗口栈，由 Swift 端复核后才发送。"""

    def __init__(self, folder):
        self.folder = folder

    def snap(self, name, *, detail=False):
        state = json.loads(native("deep-state"))
        window = pick_window(state)
        path = self.folder / "deep_raw" / f"{name}.png"
        req = dict(window=window, ids=state["ids"], path=str(path))
        native("deep-capture", json.dumps(req, ensure_ascii=False))
        if "_v" not in name:
            # 滚动后缩略图可能先显示模糊占位再变清晰；隔 0.8 秒复截直到画面稳定，最多 5 轮。
            probe = self.folder / "deep_raw" / ".stable_probe.png"
            try:
                for _ in range(5):
                    time.sleep(.8)
                    native("deep-capture", json.dumps(dict(req, path=str(probe)), ensure_ascii=False))
                    if same_screen(path, probe):
                        break
                    shutil.move(str(probe), str(path))
            finally:
                probe.unlink(missing_ok=True)
        page = recognize(path, detail=detail)
        page["captured_at"] = now()
        return Snap(path, Image.open(path).convert("RGB"), page, window, state["ids"])

    def act(self, snap, action, box=None, point=None, role=""):
        req = dict(window=snap.window, ids=snap.ids, path=str(snap.path), action=action,
                   box=list(box) if box else None, point=list(point) if point else None, role=role)
        native("deep-act", json.dumps(req, ensure_ascii=False))
        pause()


def pick_window(state):
    """最前微信普通窗口必须是朋友圈列表、详情或图片查看器，否则视为意外窗口。"""
    wins = state["windows"]
    if not wins:
        raise Uncertain("未找到微信窗口，可能已最小化或切走。")
    if wins[0]["pid"] != state.get("front_pid", wins[0]["pid"]):
        raise Uncertain("微信不在前台。")
    if wins[0]["title"] not in ALLOWED:
        raise Uncertain(f"出现意外窗口「{wins[0]['title']}」。")
    return wins[0]


def _check_list_window_width(snap):
    """相册列表版式按默认最窄窗口宽度（约 560pt）定位配文列，拉宽后给出明确调整提示。"""
    win = snap.window or {}
    bounds = win.get("bounds") or ()
    if len(bounds) >= 3 and win.get("title") in LIST_TITLES:
        win_w = bounds[2]
        if not (535 <= win_w <= 590):
            raise Uncertain(
                f"当前朋友圈窗口宽度为 {win_w:g}（需保持默认最窄宽度约 560，允许范围 540–585），"
                "请将微信朋友圈窗口左右拖窄到最小宽度后重试。"
            )


# ---------- 落盘 ----------

def load_json(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


class Store:
    def __init__(self, folder):
        self.folder = folder
        for sub in ("images", "deep_raw"):
            (folder / sub).mkdir(parents=True, exist_ok=True)
        self.state = load_json(folder / STATE, None)
        self.data = load_json(folder / POSTS, {"posts": []})
        self.archive = AnnualArchive(folder)

    @property
    def posts(self):
        return self.data["posts"]

    def start(self, resume):
        if self.state and not resume:
            raise Problem(f"已有 {STATE}。续抓请加 --resume；重新开始请换 --out 空目录。")
        if not self.state and resume:
            raise Problem(f"没有 {STATE}，首次运行不要加 --resume。")
        if resume and (self.state.get("stop") or {}).get("code") == "before_start":
            raise Problem("上次抓取已到达起始日期边界（before_start），禁止继续 --resume；如需重建汇总请使用 --rebuild。")
        if not self.state:
            self.state = dict(
                version=1,
                started_at=now(),
                owner=CFG.owner,
                mode=CFG.mode_name(),
                start=CFG.start.isoformat(),
                end=CFG.end.isoformat(),
                offset=0.,
                list_shots=0,
                stop={"code": "running", "detail": "正在抓取"},
            )
        else:
            self.state.setdefault("owner", CFG.owner)
            self.state.setdefault("mode", CFG.mode_name())
            self.state.setdefault("start", CFG.start.isoformat())
            self.state.setdefault("end", CFG.end.isoformat())
        self.state["resumed_at"] = now() if resume else None
        self.flush()
        # JSON 先落盘，续抓时在操作窗口前补齐此前中断的素材同步。
        self.archive.sync(self.posts)

    def seq(self, day):
        return 1 + sum(p["date"] == day for p in self.posts)

    def add(self, post):
        post["order"] = len(self.posts) + 1
        self.posts.append(post)
        self.flush()
        self.archive.sync(self.posts)

    def stop(self, code, detail, evidence=None):
        self.state["stop"] = dict(code=code, detail=detail, at=now(), evidence=evidence)
        self.flush()

    def flush(self):
        self.data["capture"] = dict(
            owner=CFG.owner_label(),
            mode=CFG.mode_name(),
            start=CFG.start.isoformat(),
            end=CFG.end.isoformat(),
            started_at=self.state["started_at"] if self.state else now(),
            updated_at=now(),
            stop=(self.state or {}).get("stop"),
            count=len(self.posts),
        )
        # 先写帖子再写断点，确保断点永远不指向不存在的条目。
        save(self.folder / POSTS, self.data)
        if self.state:
            save(self.folder / STATE, self.state)
        write_atomic(self.folder / current_md_name(), markdown(self.data))


def image_name(day, seq, k, video=False):
    return f"images/{day or '日期待核'}_{seq:02}_{k}{'_视频封面' if video else ''}.png"


def sort_key(p):
    return (p["date"] or "", p.get("time") or "", -p["order"])


def markdown(data):
    posts = sorted(data["posts"], key=sort_key, reverse=True)
    stop = (data.get("capture") or {}).get("stop") or {}
    lines = [f"# {CFG.owner_label()} · {CFG.range_title()}朋友圈（完整配文与原图）", "",
             f"目标日期　{CFG.start.isoformat()} 至 {CFG.end.isoformat()}",
             f"已归档 {len(posts)} 条　｜　状态　{stop.get('detail', '')}", "",
             "配文以 OCR 为准，不确定处标 " + MARK + "。", ""]
    for p in posts:
        title = (p["date"] or "日期待核" + MARK) + (" " + p["time"] if p.get("time") else "")
        if p.get("time_uncertain"):
            title += MARK
        lines += ["## " + title, ""]
        if p["status"] != "ok":
            lines += [f"〔未能打开详情：{p.get('reason', '')}〕列表可见开头：{p['list_identity']['preview'] or '（无）'}", ""]
        elif p["body"]:
            fence = "`" * (max([2] + [len(x) for x in re.findall(r"`+", p["body"])]) + 1)
            lines += [fence, p["body"], fence, ""]
        else:
            lines += ["（无配文）", ""]
        if p.get("note"):
            lines += [p["note"], ""]
        for m in p.get("images", []):
            lines += [f"![{'视频封面' if m['video'] else '图' + str(m['index'])}]({m['path']})"
                      + ("　视频" if m["video"] else ""), ""]
        if p.get("sources"):
            lines += ["来源截图　" + "、".join(f"[{Path(s).stem}]({s})" for s in p["sources"]), ""]
    return "\n".join(lines).rstrip() + "\n"


# ---------- 流程 ----------

def relocate(rows, posts):
    """续抓时列表位置未知：用可唯一对上的已存条目反推当前屏顶在全局列表中的位置。"""
    deltas = []
    for row in rows:
        if not row.preview:
            continue
        hits = [p for p in posts if p["list_identity"]["kind"] == row.kind
                and words(p["list_identity"]["preview"])[:14] == words(row.preview)[:14]
                and (not row.day or not p["date"] or row.day == p["date"])]
        # 精确匹配失败时，允许同类型、同日、前 14 字等长且仅差 1 字（应对 OCR 单字抖动），且结果须唯一。
        if not hits and row.day:
            def near(a, b):
                a, b = a[:14], b[:14]
                return len(a) == len(b) == 14 and sum(x != y for x, y in zip(a, b)) == 1

            hits = [p for p in posts if p["list_identity"]["kind"] == row.kind
                    and p["date"] == row.day
                    and near(words(p["list_identity"]["preview"]), words(row.preview))]
        if len(hits) == 1:
            deltas.append(hits[0]["list_identity"]["position"] - row.box[1])
    if not deltas:
        return None
    deltas.sort()
    return deltas[len(deltas) // 2]


def _confirm_detail_before_back(snap):
    """安全规则：点击返回箭头前，必须通过 OCR 确认当前顶部标题为「详情」。"""
    if not (header(snap.page["lines"]) or snap.window["title"] in DETAIL_TITLES):
        raise Uncertain("返回列表前未在顶栏 OCR 确认「详情」标题，已取消返回并暂停。")


def _is_white_viewer_bg(image):
    arr = np.asarray(image.convert("RGB")).astype(int)
    H, W = arr.shape[:2]
    bg = np.median(np.vstack([
        arr[int(.1 * H):int(.9 * H), 2:8].reshape(-1, 3),
        arr[int(.1 * H):int(.9 * H), -8:-2].reshape(-1, 3),
    ]), axis=0)
    return bool((bg > 240).all())


def open_post(desk, store, list_snap, row, tag):
    """单击列表条目 → 详情 → 逐图查看 → 返回列表。返回帖子记录。"""
    desk.act(list_snap, "click", row.hit.box, row.hit.point(), row.hit.role)
    snap = desk.snap(f"{tag}_d1", detail=True)
    # 若点开长评论动态后初始视口停在评论区（顶栏为「详情」且出现多条「回复」），先向上滚动回正文顶部。
    try:
        detail = Detail(row, snap)
    except Uncertain as e:
        if "详情正文开头与刚打开的那条配文不符" not in str(e):
            raise
        replies = sum(1 for r in snap.page["lines"] if compact(r["text"]).startswith("回复"))
        if replies < 3 or not any(compact(r["text"]) in DETAIL_TITLES and r["box"][1] < .09
                                  for r in snap.page["lines"]):
            raise
        detail = None
        for k in range(1, 8):
            desk.act(snap, "up")
            new = desk.snap(f"{tag}_u{k}", detail=True)
            moved = displacement(snap.image, new.image, band=(.062, .977), allow_up=True)
            snap = new
            try:
                detail = Detail(row, snap)
                break
            except Uncertain:
                if moved == 0:
                    raise e
        if detail is None:
            raise e
    views, offset, sources = [snap], 0., [rel(snap.path)]
    fold = detail.add(snap, 0.)
    for k in range(2, MAX_DETAIL_SCROLLS + 2):
        if fold and not detail.expanded:
            desk.act(snap, "click", fold.box, fold.point(), "全文")
            detail.expanded = True
            snap = desk.snap(f"{tag}_d{k}", detail=True)
            sources.append(rel(snap.path))
            # 展开按钮可能在第二屏：保留其上方已读各屏，替换含折叠正文的那一屏。
            earlier = detail.views[:-1]
            detail.views.clear()
            detail.lines.clear()
            detail.tiles.clear()
            detail.finish = None
            for previous, previous_offset in earlier:
                detail.add(previous, previous_offset)
            fold = detail.add(snap, offset)
            views.append(snap)
            continue
        if detail.finish:
            break
        shift = 0
        for attempt in range(4):
            desk.act(snap, "down")
            new = desk.snap(f"{tag}_d{k}" + (f"r{attempt}" if attempt else ""), detail=True)
            shift = displacement(snap.image, new.image, band=(.062, .977))
            if shift != 0:
                break
        if shift == 0:
            raise Uncertain("详情页滚到底仍未找到发布时间。")
        offset += shift
        snap = new
        sources.append(rel(snap.path))
        views.append(snap)
        fold = detail.add(snap, offset)
    info, tiles = detail.result()
    # 起始日期边界双保险：若误点进早于起始日期的动态，不存图、不入库，确认「详情」后直接返回并停在 before_start。
    if info.get("date") and info["date"] < CFG.start.isoformat():
        _confirm_detail_before_back(snap)
        desk.act(snap, "back")
        return dict(info, status="before_start", images=[], sources=sources,
                    detail_views=[dict(path=rel(view.path), offset=off) for view, off in detail.views])
    # 若动态日期晚于结束日期（如用户只归档历史区间），同样不存图、不入库，确认「详情」后返回列表继续往下滚。
    if info.get("date") and info["date"] > CFG.end.isoformat():
        _confirm_detail_before_back(snap)
        desk.act(snap, "back")
        return dict(info, status="after_end", images=[], sources=sources,
                    detail_views=[dict(path=rel(view.path), offset=off) for view, off in detail.views])
    seq = store.seq(info["date"])
    images = []
    for k, tile in enumerate(tiles, 1):
        snap, offset = reach(desk, snap, offset, tile, f"{tag}_t{k}")
        thumb = snap.image.crop(px(snap.image, local(tile, offset)))
        name = image_name(info["date"], seq, k, tile.video)
        if tile.video:
            thumb.save(store.folder / name)
        else:
            desk.act(snap, "click", local(tile, offset), centre(local(tile, offset)), "图片")
            video_win = False
            try:
                viewer = desk.snap(f"{tag}_v{k}")
            except Problem as ev:
                # 若无播放图标的视频点开后弹出独立「图片和视频」窗口，关闭该小窗并退回保存详情缩略图作为封面。
                if "焦点与截图窗口不一致" not in str(ev) or not close_video_player():
                    raise
                video_win = True
            if video_win:
                name = image_name(info["date"], seq, k, True)
                thumb.save(store.folder / name)
                info["note"] = (info.get("note", "") + " " if info.get("note") else "") + f"图{k}：视频，保存的是详情页缩略图（封面）。"
                images.append(dict(index=k, path=name, video=True))
                time.sleep(1.5)
                snap = desk.snap(f"{tag}_b{k}", detail=True)
                if not (header(snap.page["lines"]) or snap.window["title"] in DETAIL_TITLES):
                    raise Uncertain("关闭视频窗口后未回到详情页。")
                views.append(snap)
                continue
            try:
                try:
                    crop = viewer_crop(viewer, thumb)
                except Uncertain as e0:
                    # 若图片内容本身带有静态「正在加载」截图字样，隔帧连拍确认完全静止后忽略该位置字样。
                    if "大图仍在加载" not in str(e0) or not loading_rows(viewer):
                        raise
                    static = 0
                    for attempt in range(1, 6):
                        time.sleep(2.5)
                        a = desk.snap(f"{tag}_v{k}L{attempt}a")
                        time.sleep(.7)
                        b = desk.snap(f"{tag}_v{k}L{attempt}b")
                        la, lb = loading_rows(a), loading_rows(b)
                        viewer = b
                        if not lb:
                            break
                        same = la and len(la) == len(lb) and all(
                            any(abs(r["box"][0] - q["box"][0]) < .01 and abs(r["box"][1] - q["box"][1]) < .01 for q in lb)
                            for r in la
                        )
                        if same:
                            W, H = a.image.size

                            def region(im, r):
                                x, y, w, h = r["box"]
                                return im.crop((int((x - w) * W), int((y - 4 * h) * H),
                                                int((x + 2 * w) * W), int((y + 2 * h) * H))).convert("L").tobytes()

                            same = all(region(a.image, r) == region(b.image, r) for r in la)
                        static = static + 1 if same else 0
                        if static >= 3:
                            break
                    if not loading_rows(viewer):
                        crop = viewer_crop(viewer, thumb)
                    elif static >= 3:
                        crop = viewer_crop(viewer, thumb, static_loading=[r["box"] for r in loading_rows(viewer)])
                    else:
                        raise
            except Uncertain as e:
                # 超长截图首次打开仅露出顶部时，静等工具条收起后向下滚动尝试触发缩放或逐段拼接。
                if "无法与点击的缩略图对应" not in str(e):
                    raise
                crop = None
                ws = []
                for attempt in range(1, 4):
                    time.sleep(3)
                    viewer = desk.snap(f"{tag}_v{k}w{attempt}")
                    ws.append(viewer)
                    desk.act(viewer, "down")
                    time.sleep(1.5)
                    viewer = desk.snap(f"{tag}_v{k}s{attempt}")
                    try:
                        crop = viewer_crop(viewer, thumb)
                        break
                    except Uncertain as e2:
                        if "无法与点击的缩略图对应" not in str(e2):
                            raise
                if crop is None:
                    for attempt in range(4, 41):
                        time.sleep(3)
                        viewer = desk.snap(f"{tag}_v{k}w{attempt}")
                        try:
                            still = displacement(ws[-1].image, viewer.image, band=(.07, .92)) == 0
                        except Uncertain as ed:
                            # 独立白底查看器滚轮缩放导致前后无重叠时，退而保存详情页缩略图并备注。
                            if "连续重叠" not in str(ed) or not _is_white_viewer_bg(viewer.image):
                                raise
                            crop = thumb
                            info["note"] = (info.get("note", "") + " " if info.get("note") else "") + f"图{k}：查看器大图未能与缩略图核对，保存的是详情页缩略图（分辨率较低）。"
                            break
                        if still:
                            break
                        ws.append(viewer)
                        desk.act(viewer, "down")
                        time.sleep(1.5)
                    else:
                        raise Uncertain("长图滚动 40 次仍未到底。")
                    try:
                        if crop is None:
                            crop = stitch_long([w.image for w in ws], thumb)
                    except Uncertain as e3:
                        white_viewer = False
                        if "左右边界不明确" in str(e3) and not faded_detail(viewer.image, snap.image):
                            white_viewer = _is_white_viewer_bg(viewer.image)
                        if "左右边界不明确" not in str(e3) or not (faded_detail(viewer.image, snap.image) or white_viewer):
                            raise
                        crop = thumb
                        info["note"] = (info.get("note", "") + " " if info.get("note") else "") + f"图{k}：查看器大图未能与缩略图核对，保存的是详情页缩略图（分辨率较低）。"
            crop.save(store.folder / name)
            try:
                if close_video_player():
                    pass
                else:
                    desk.act(viewer, "close")
                snap = desk.snap(f"{tag}_b{k}", detail=True)
            except Problem as ec:
                if "焦点与截图窗口不一致" not in str(ec) or not close_video_player():
                    raise
                time.sleep(1.5)
                snap = desk.snap(f"{tag}_b{k}", detail=True)
            if not (header(snap.page["lines"]) or snap.window["title"] in DETAIL_TITLES
                    or displacement(views[-1].image, snap.image, band=(.062, .977), allow_up=True) == 0):
                raise Uncertain("关闭大图后未回到详情页。")
            views.append(snap)
        images.append(dict(index=k, path=name, video=tile.video))
    _confirm_detail_before_back(snap)
    desk.act(snap, "back")
    return dict(info, status="ok", images=images, sources=sources,
                detail_views=[dict(path=rel(view.path), offset=off) for view, off in detail.views])


def close_video_player():
    """关闭微信弹出的独立「图片和视频」播放窗口（仅点击该窗口自身的关闭按钮），已关闭返回 True。"""
    osa_list = 'tell application "System Events" to tell (first process whose bundle identifier is "com.tencent.xinWeChat") to get name of windows'
    names = subprocess.run(["osascript", "-e", osa_list], capture_output=True, text=True).stdout
    if "图片和视频" not in names:
        return False
    osa_close = ('tell application "System Events" to tell (first process whose bundle identifier is "com.tencent.xinWeChat") '
                 'to click (first button of (first window whose name is "图片和视频") whose subrole is "AXCloseButton")')
    subprocess.run(["osascript", "-e", osa_close], capture_output=True, text=True)
    time.sleep(2)
    names = subprocess.run(["osascript", "-e", osa_list], capture_output=True, text=True).stdout
    return "图片和视频" not in names


def local(tile, offset):
    x, y, w, h = tile.box
    return (x, y - offset, w, h)


def centre(box):
    return (box[0] + box[2] / 2, box[1] + box[3] / 2)


def px(image, box):
    W, H = image.size
    return (round(box[0] * W), round(box[1] * H), round((box[0] + box[2]) * W), round((box[1] + box[3]) * H))


def rel(path):
    return f"deep_raw/{Path(path).name}"


def reach(desk, snap, offset, tile, tag):
    """在详情页内上下滚动，直到目标图块完整可见。"""
    for k in range(MAX_DETAIL_SCROLLS):
        y = tile.box[1] - offset
        if .066 < y and y + tile.box[3] < .972:
            return snap, offset
        direction = "down" if y + tile.box[3] >= .972 else "up"
        desk.act(snap, direction)
        new = desk.snap(f"{tag}_s{k}", detail=True)
        shift = displacement(snap.image, new.image, band=(.062, .977), allow_up=True)
        if shift == 0:
            break
        snap, offset = new, offset + shift
    raise Uncertain("详情内无法把图片滚到完整可见。")


def back_to_list(desk, before, tag):
    snap = desk.snap(tag)
    header_ok, home = owner_page(snap.page["lines"])
    if snap.window["title"] not in LIST_TITLES or not (header_ok or home):
        raise Uncertain("返回后未回到目标人的个人相册列表。")
    return snap, displacement(before.image, snap.image, allow_up=True)


def _apply_config(args, folder, *, require_owner=False):
    saved_state = load_json(folder / STATE, {}) or {}
    saved_capture = (load_json(folder / POSTS, {}) or {}).get("capture") or {}
    fallback = {**saved_capture, **saved_state}

    owner = args.owner if args.owner is not None else (
        os.environ.get("MOMENTS_OWNER", "").strip() or fallback.get("owner") or ""
    )
    if args.self_album:
        mode = "self"
    elif args.mode is not None:
        mode = args.mode
    else:
        mode = (
            os.environ.get("MOMENTS_MODE", "").strip()
            or os.environ.get("MOMENTS_SELF", "").strip()
            or fallback.get("mode")
            or "friend"
        )
    start = args.start if args.start is not None else (
        os.environ.get("MOMENTS_START", "").strip() or fallback.get("start") or None
    )
    end = args.end if args.end is not None else (
        os.environ.get("MOMENTS_END", "").strip() or fallback.get("end") or None
    )
    configure(owner=owner, mode=mode, start=start, end=end)
    if require_owner and not CFG.owner:
        raise Problem("请通过 --owner（或环境变量 MOMENTS_OWNER）指定目标人微信显示名（抓自己相册时填本人微信昵称）。")


def deep(args, desk=None):
    folder = (args.output or default_output_dir()).expanduser().resolve()
    _apply_config(args, folder, require_owner=True)
    with session_lock(folder):
        store = Store(folder)
        store.start(args.resume)
        desk = desk or Desktop(folder)
        done = 0
        start_iso = CFG.start.isoformat()
        end_iso = CFG.end.isoformat()
        try:
            snap = desk.snap(f"L{store.state['list_shots'] + 1:04}")
            store.state["list_shots"] += 1
            _check_list_window_width(snap)
            offset = store.state["offset"]
            if args.resume:
                rows = album(snap.image, snap.page).rows
                found = relocate(rows, store.posts)
                if found is None and store.posts:
                    raise Uncertain("续抓时当前屏与已存条目对不上，请把列表滚回上次停下的附近。")
                offset = found or 0.
            still = 0
            ignored_after_end = []
            while True:
                _check_list_window_width(snap)
                known = [p["list_identity"] for p in store.posts] + [p["list_identity"] for p in ignored_after_end]
                result = album(snap.image, snap.page, offset, known)
                for row in result.rows:
                    if row.partial or already_done(row, store.posts) or already_done(row, ignored_after_end):
                        continue
                    # 列表日期已明确晚于结束日期时直接跳过，继续向下滚动到目标区间。
                    if row.day and row.date_ok and row.day > end_iso:
                        continue
                    # 已跳过记录去重并防止在同一画面原地打转。
                    if row.hit is None and any(p.get("status") == "skipped" and p["list_identity"]["kind"] == row.kind
                                               and abs(p["list_identity"]["position"] - row.position) <= .036
                                               for p in store.posts):
                        continue
                    if row.hit is None and store.posts and store.posts[-1].get("status") == "skipped" \
                            and store.posts[-1]["sources"] and store.posts[-1]["sources"][0] == rel(snap.path):
                        raise Uncertain("同一列表画面上重复出现无法点击的条目，疑似原地打转，已暂停。")
                    if row.day and row.date_ok and row.day < start_iso:
                        return finish(store, "before_start", f"列表出现早于 {start_iso} 的条目（{row.day}）。")
                    if args.max_posts and done >= args.max_posts:
                        return finish(store, "max_posts", f"达到本次上限 {args.max_posts} 条，可 --resume 续抓。")
                    tag = f"P{len(store.posts) + 1:04}"
                    identity = row.identity()
                    if row.hit is None:
                        post = dict(date=row.day, time="", body="", status="skipped",
                                    reason="列表上没有安全的点击位置", images=[], sources=[rel(snap.path)])
                    else:
                        post = open_post(desk, store, snap, row, tag)
                        snap, moved = back_to_list(desk, snap, f"{tag}_L")
                        offset += moved
                        if post.get("status") == "before_start":
                            return finish(store, "before_start", f"详情出现早于 {start_iso} 的日期（{post['date']}）。")
                        if post.get("status") == "after_end":
                            ignored_after_end.append(dict(date=post.get("date", ""), note="", list_identity=identity))
                            break
                        post["sources"].insert(0, rel(snap.path))
                    if row.day and post["date"] and row.day != post["date"] and row.date_ok:
                        raise Uncertain("详情日期与列表日期不一致。")
                    post["list_identity"] = identity
                    store.add(post)
                    done += 1
                    print(f"{post['date']} {post.get('time', '')} 已存，图 {len(post['images'])} 张。", flush=True)
                    # 回列表后重新识别，下一条按新截图定位。
                    break
                else:
                    if result.boundary:
                        return finish(store, "before_start", f"出现早于 {start_iso} 的日期（{result.boundary}）。")
                    if store.state["list_shots"] > MAX_LIST_SCROLLS:
                        return finish(store, "max_scrolls", "列表滚动次数达到上限。")
                    shift = 0
                    for attempt in range(3):
                        desk.act(snap, "down")
                        new = desk.snap(f"L{store.state['list_shots'] + 1:04}")
                        store.state["list_shots"] += 1
                        shift = displacement(snap.image, new.image)
                        if shift != 0:
                            break
                    still = still + 1 if shift == 0 else 0
                    offset += shift
                    store.state["offset"] = offset
                    store.flush()
                    snap = new
                    if still >= 3:
                        return finish(store, "unchanged", "连续 3 屏列表不动，已停止。")
                    continue
                store.state["offset"] = offset
                store.flush()
                snap = desk.snap(f"L{store.state['list_shots'] + 1:04}")
                store.state["list_shots"] += 1
        except Uncertain as e:
            store.stop("paused", f"已暂停：{e} 现场截图见 deep_raw/ 最新文件，核对后 --resume。")
            raise Problem(store.state["stop"]["detail"]) from e
        except KeyboardInterrupt:
            store.stop("interrupted", "手动中断，可 --resume。")
            raise


def finish(store, code, detail):
    store.stop(code, detail)
    print(f"{detail} 共 {len(store.posts)} 条。\n{store.folder / current_md_name()}", flush=True)


def positive(s):
    n = int(s)
    if n < 1:
        raise argparse.ArgumentTypeError("须为正整数")
    return n


def rebuild(args):
    folder = (args.output or default_output_dir()).expanduser().resolve()
    _apply_config(args, folder, require_owner=False)
    with session_lock(folder):
        path = folder / POSTS
        if not path.is_file():
            raise Problem(f"缺少 {path}，需要已有的 deep 帖子记录才能重建。")
        data = json.loads(path.read_text(encoding="utf-8"))
        AnnualArchive(folder).sync(data["posts"], rebuild=True)
        md_path = folder / current_md_name()
        write_atomic(md_path, markdown(data))
        print(f"离线重建完成，共 {len(data['posts'])} 条。\n{md_path}", flush=True)


def build_parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", "--output", dest="output", type=Path, default=None, metavar="目录",
                   help="输出目录（也可通过环境变量 MOMENTS_OUT 指定，默认当前目录下 moments-archive）")
    p.add_argument("--owner", type=str, default=None,
                   help="目标人微信显示名（也可通过 MOMENTS_OWNER 指定；抓自己相册时填写本人微信昵称）")
    p.add_argument("--mode", choices=["self", "friend"], default=None,
                   help="相册模式：self（抓自己的朋友圈相册）或 friend（抓好友的朋友圈相册），也可通过 MOMENTS_MODE 指定")
    p.add_argument("--self-album", action="store_true",
                   help="等价于 --mode self，抓自己的朋友圈相册")
    p.add_argument("--start", type=str, default=None, metavar="YYYY-MM-DD",
                   help="起始日期（含，也可通过 MOMENTS_START 指定，默认当年 01-01）")
    p.add_argument("--end", type=str, default=None, metavar="YYYY-MM-DD",
                   help="结束日期（含，也可通过 MOMENTS_END 指定，默认起始年份 12-31）")
    p.add_argument("--max-posts", type=positive, metavar="N", help="本次最多抓取 N 条后停止（适合先试跑核验）")
    p.add_argument("--resume", action="store_true", help="从上次断点续抓")
    p.add_argument("--rebuild", action="store_true", help="纯离线：从本地 posts_full.json 和截图重建全文与年度回顾素材")
    return p


def main():
    args = build_parser().parse_args()
    if args.rebuild:
        rebuild(args)
        return
    deep(args)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except (Problem, OSError, ValueError) as error:
        print(error, file=sys.stderr)
        sys.exit(2)
