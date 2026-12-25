"""个人相册的离线定位。所有公开坐标均为窗口内左上角原点、归一化 xywh。"""
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from difflib import SequenceMatcher

import numpy as np
from PIL import Image

from timeline import CFG, CONFIDENCE, Item, compact, join_rail, parse_date

FOLD = {"全文", "展开全文", "展开"}
ACTIONS = {"赞", "点赞", "评论", "转发", "分享", "发送", "更多", "头像", "回复",
           "写评论", "发表评论", "取消", "确定", "删除", "收藏", "收起", "返回", "设为私密"}
URL = re.compile(r"(?:https?://|www\.|mp\.weixin\.qq\.com|^#[小视]程序|^#小程序)", re.I)
DIALOG = {"发送给朋友", "选择联系人", "确认打开", "打开链接", "允许", "取消", "确定", "重新登录"}


class Uncertain(ValueError):
    """证据不足，必须保留现场，不再发送输入。"""


def owner_compact():
    return compact(CFG.owner)


def words(s):
    return "".join(c for c in compact(s) if c.isalnum())


def prefix_matches(a, b):
    # Vision 偶发 I/l 混淆；比较前将 l 统一为 i（words 已小写化）。
    a, b = words(a).replace("l", "i")[:22], words(b).replace("l", "i")[:22]
    n = min(len(a), len(b))
    if not n:
        return False
    if a[:n] == b[:n] or (n >= 10 and SequenceMatcher(None, a[:n], b[:n]).ratio() >= .90):
        return True
    # 8–9 字短配文允许同位置恰好 1 个 OCR 异字（不允许增删字）。
    return 8 <= n < 10 and sum(x != y for x, y in zip(a[:n], b[:n])) == 1


def center(box):
    x, y, w, h = box
    return x + w / 2, y + h / 2


def contains(box, point):
    x, y, w, h = box
    return x < point[0] < x + w and y < point[1] < y + h


def pxbox(image, box):
    x, y, w, h = box
    W, H = image.size
    return round(x * W), round(y * H), round((x + w) * W), round((y + h) * H)


def line_center(row):
    return center(row["box"])[1]


def inside(row, box):
    return contains(box, center(row["box"]))


def spans(mask, join=0):
    edges = np.flatnonzero(np.diff(np.r_[False, mask, False]))
    out = []
    for lo, hi in zip(edges[::2], edges[1::2]):
        if out and lo - out[-1][1] <= join:
            out[-1][1] = int(hi)
        else:
            out.append([int(lo), int(hi)])
    return out


def rgb(image, width):
    return np.asarray(image.convert("RGB").resize(
        (width, max(1, round(image.height * width / image.width))), Image.Resampling.BILINEAR),
        dtype=np.int16)


def signature(image, box):
    small = image.crop(pxbox(image, box)).convert("RGB").resize((5, 5), Image.Resampling.BOX)
    return small.tobytes().hex()


def similar_image(a, b):
    if not a or not b:
        return False
    x, y = (np.frombuffer(bytes.fromhex(t), np.uint8).astype(float) for t in (a, b))
    return x.size == y.size and np.abs(x - y).mean() < 12


@dataclass
class Hit:
    role: str
    box: tuple
    label: str = ""

    def point(self):
        x, y, w, h = self.box
        if self.role not in {"配文", "缩略图", "全文", "图片"} or min(w, h) <= 0:
            raise Uncertain("点击证据无效。")
        if self.role == "配文":
            # 靠近开头点击，避开同一行末尾的链接、话题及按钮。
            point = (x + min(w * .45, .042), y + h * .5)
            if compact(self.label) in ACTIONS | FOLD or URL.search(self.label) or self.label.startswith(("@", "#")):
                raise Uncertain("配文入口与链接或操作控件重叠。")
        else:
            point = center(self.box)
        if not contains(self.box, point) or not (.105 < point[0] < .966 and .056 < point[1] < .98):
            raise Uncertain("候选点击点超出内容区。")
        return point


@dataclass
class Row:
    box: tuple
    kind: str
    preview: str
    hit: object
    thumb: str = ""
    share: str = ""
    day: str = ""
    date_ok: bool = False
    rail: str = ""
    position: float = 0
    partial: bool = False

    def identity(self):
        return dict(day=self.day, date_ok=self.date_ok, preview=self.preview, thumb=self.thumb, position=self.position,
                    kind=self.kind, key=self.day + "/" + words(self.preview)[:22])


@dataclass
class Album:
    rows: list
    home: bool
    boundary: str = ""
    year: int = 0
    notices: list = field(default_factory=list)


def owner_page(lines):
    owner = owner_compact()
    names = [r for r in lines if owner and compact(r["text"]) in {owner, owner + "的朋友圈"}]
    header = any(.36 < center(r["box"])[0] < .65 and line_center(r) < .055 for r in names)
    # 抓本人相册时，微信顶栏标题为「相册」而非昵称（好友相册才显示对方姓名）。
    if CFG.self_album:
        header = header or any(compact(r["text"]) == "相册" and .40 < center(r["box"])[0] < .60
                               and line_center(r) < .055 for r in lines)
    home = any(.52 < center(r["box"])[0] < .95 and .10 < line_center(r) < .46 for r in names)
    return header, home


def check_overlay(lines):
    if any(compact(r["text"]) in DIALOG and .15 < line_center(r) < .95 for r in lines):
        raise Uncertain("画面出现确认框或其他操作窗口。")


def cards(image, page, start):
    # 相册的灰色文字卡铺至右侧；相片（含拼图）统一占左侧一块方形。
    a = rgb(image, 560)
    H, W = a.shape[:2]
    bg = np.median(a[:, 84:87], axis=1)
    diff = abs(a - bg[:, None]).max(axis=2)
    tile = (diff[:, 96:232] > 3).mean(axis=1) > .08
    right = (diff[:, 509:534] > 4).mean(axis=1) > .52
    tile[:round(start * H)] = False
    bands = spans(tile, 3)
    square = .256 * W / H
    hints = sorted(r["box"][1] for r in page["lines"] if .423 < r["box"][0] < .449
                   and r["box"][3] > .012 and r["box"][1] >= start)
    evidence = []
    for lo, hi in bands:
        if hi - lo < 13:
            continue
        is_gray = np.mean(right[lo:hi]) > .72 and (hi - lo) / H < square * .9
        if is_gray or hi - lo >= .77 * square * H:
            evidence.append((lo / H, hi / H, "card" if is_gray else "photo"))
    for y in hints:
        if any(lo - .007 <= y <= hi + .001 for lo, hi, _ in evidence):
            continue
        # 白色海报可能与底色接近，利用右侧配文顶边反推方形缩略图位置。
        if y < start + .055:
            continue
        lo = y - .003
        if not any(abs(b / H - lo) <= .027 for b, _ in bands):
            continue
        hi = min(1., lo + square)
        if any(lo < b and a < hi - .012 for a, b, _ in evidence):
            continue
        evidence.append((lo, hi, "photo"))
    evidence.sort()
    return evidence, diff


def rail_date(s, stamp, year, prior):
    # Mac 微信相册常把两位日和月连写（例如 0111月 表示 11 月 1 日）。
    t = compact(s)
    m = re.fullmatch(r"(\d{2})(\d{1,2})月", t)
    if m:
        t = f"{int(m[2])}月{int(m[1])}日"
    return parse_date(t, stamp, prior, year or None)


def is_dark_mode(image):
    """检测微信相册列表是否处于深色模式（下半屏日期栏与缩略图间空白底色中位灰度 < 90）。"""
    a = rgb(image, 560).mean(axis=2)
    H = a.shape[0]
    strip = a[int(.50 * H):int(.92 * H), 83:88]
    if strip.size == 0:
        return False
    return float(np.median(strip)) < 90


def camera_slot(image, lo, hi, lines):
    """本人相册顶部「今天」下的发表入口：一块均匀灰色方格（浅色模式 #EFEFEF 附近，深色模式深灰）配居中相机图标，右侧无配文。
    方格内与中位灰差 ≤3 的像素 ≥80%、与同行底色存在轻微灰阶差，且同高度右侧配文列无 OCR 行。"""
    a = rgb(image, 560).mean(axis=2)
    H = a.shape[0]
    t, b = round(lo * H), round(hi * H)
    if b - t < 40:
        return False
    cell = a[t:b, 101:224]
    med = float(np.median(cell))
    bg_med = float(np.median(a[t:b, 83:88]))
    in_light_slot = 220 <= med <= 248
    in_dark_slot = 28 <= med <= 75 and 4 <= abs(med - bg_med) <= 45
    if not (in_light_slot or in_dark_slot) or (abs(cell - med) <= 3).mean() < .80:
        return False
    return not any(lo - .002 <= line_center(r) < hi and r["box"][0] > .40 for r in lines)


def album(image, page, offset=0., previous=()):
    lines = sorted(page["lines"], key=lambda r: (r["box"][1], r["box"][0]))
    check_overlay(lines)
    header, home = owner_page(lines)
    if not (header or home):
        raise Uncertain("列表未辨明目标人的个人相册版式（请核对 --owner 与 --mode 设置）。")
    if is_dark_mode(image):
        raise Uncertain("检测到微信处于深色模式，请先在微信「设置 → 通用 → 外观」中切换为「浅色」模式后再抓取。")
    stamp = datetime.fromisoformat(page["captured_at"])
    # 本人相册吸顶年份带下拉箭头，OCR 偶尔读成「2026年V」。
    years = [r for r in lines if r["box"][0] < .16 and re.fullmatch(r"(?:19|20)\d{2}年[vV∨]?", compact(r["text"]))]
    year = next((int(compact(r["text"])[:4]) for r in years
                 if r["box"][1] < .095 and r["confidence"] >= CONFIDENCE), 0)
    marks = [Item(r["text"], "", *r["box"], r["confidence"], stamp, {1}) for r in lines if r["box"][0] < .15]
    join_rail(marks)
    dates = [r for r in marks if rail_date(r.text, stamp, year, None)]
    pinned = [r for r in lines if compact(r["text"]) == "置顶" and r["box"][0] < .15]
    start = .097
    if pinned or home:
        anchor_y = max(line_center(pinned[-1]) if pinned else 0., .37 if home else 0.)
        top = next((r.y for r in dates if r.y > anchor_y), None)
        if top is None:
            raise Uncertain("首屏封面或置顶区下方尚未露出首条普通动态日期（置顶动态默认跳过；若置顶较多占满首屏，请先手动向下微滚至露出第一条普通日期后再启动）。")
        start = max(start, top - .025)
    bands, diff = cards(image, page, start)
    known = sorted(previous, key=lambda r: r["position"])
    current_day, reliable = "", False
    result = Album([], home, year=year)
    if year and year < CFG.start.year:
        result.boundary = str(year)
        return result
    start_iso = CFG.start.isoformat()
    for lo, hi, kind in bands:
        partial = lo <= start + .002 or hi >= .998
        box = (.164, lo, .796, hi - lo)
        position = offset + lo
        stamp_mark = [r for r in dates if abs(r.y - lo) <= .024]
        prior = next((p for p in reversed(known) if p["position"] <= position + .025), None)
        if not current_day and prior:
            current_day, reliable = prior["day"], prior["date_ok"]
        rail = ""
        if len(stamp_mark) == 1:
            r = stamp_mark[0]
            parsed = rail_date(r.text, stamp, year, date.fromisoformat(current_day) if current_day else None)
            # 低置信日期若在倒序列表中出现不合理大跳跃，按未知处理。
            if parsed and not r.reliable() and current_day and not (
                    0 <= (date.fromisoformat(current_day) - parsed[0]).days <= 40):
                current_day, reliable, parsed = "", False, None
            if parsed:
                current_day, reliable, rail = parsed[0].isoformat(), r.reliable(), r.text
        elif not partial:
            top = round(lo * len(diff))
            ink = (diff[top:top + 27, 23:78] > 55).sum()
            if ink > 55:  # 左侧日期栏有明显墨迹却读不出日期，禁止跨栏继承。
                current_day, reliable = "", False
        if current_day and current_day < start_iso and reliable:
            result.boundary = current_day
            break
        if kind == "photo" and camera_slot(image, lo, hi, lines):
            # 本人相册「今天」下的灰色相机格为发表入口，绝不点击，整格跳过。
            continue
        x = .431 if kind == "photo" else .177
        body = [r for r in lines if lo - .002 <= line_center(r) < hi and abs(r["box"][0] - x) < .018
                and .011 <= r["box"][3] < .045]
        # Vision 偶发将同一视觉行拆成左右两段，将紧接在同一基线右侧的续段并回。
        grew = True
        while grew:
            grew = False
            for r in lines:
                if r in body or not (.011 <= r["box"][3] < .045):
                    continue
                if any(abs(line_center(r) - line_center(b)) < .006 and
                       -.012 <= r["box"][0] - (b["box"][0] + b["box"][2]) < .03 for b in body):
                    body.append(r)
                    grew = True
        body.sort(key=lambda r: (round(line_center(r) / .012), r["box"][0]))
        # 仅保留嵌套分享卡上方的配文作为入口目标。
        shares = [r for r in lines if kind == "card" and .255 < r["box"][0] < .34
                  and lo + .025 < line_center(r) < hi]
        # 若纯文字行被表情符号拆成两段导致右段落入分享标题横向区间，按同基线相邻规则并回配文。
        cont = [r for r in shares if any(abs(line_center(r) - line_center(b)) < .006 and
                0 <= r["box"][0] - (b["box"][0] + b["box"][2]) < .05 for b in body)]
        if cont:
            shares = [r for r in shares if r not in cont]
            body = sorted(body + cont, key=lambda r: (round(line_center(r) / .012), r["box"][0]))
        if shares:
            body = [r for r in body if line_center(r) < shares[0]["box"][1] - .006]
        share = shares[0]["text"] if shares else ""
        first = body[0] if body and body[0]["box"][1] < lo + .033 else None
        preview = "".join(r["text"] for r in body)
        hit = None
        thumbbox = (.165, lo, .255, hi - lo)
        fingerprint = signature(image, thumbbox) if kind == "photo" and not partial else ""
        if first and not partial:
            hit = Hit("配文", tuple(first["box"]), first["text"])
            # 若配文首行以话题标签（#）开头，点击文字易触发话题跳转，改为安全点击左侧缩略图。
            if kind == "photo" and compact(first["text"]).startswith(("#", "＃")):
                tt = [t for t in page["tiles"] if contains(thumbbox, center(t)) and .12 < t[2] < .28]
                unsafe = any(inside(q, thumbbox) and (URL.search(q["text"]) or compact(q["text"]) in ACTIONS)
                             for q in lines)
                hit = None
                if len(tt) == 1 and tt[0] not in page.get("play_symbols", []) and not unsafe:
                    hit = Hit("缩略图", tuple(tt[0]))
                elif not unsafe and fingerprint and not any(t in page.get("play_symbols", []) for t in tt):
                    hit = Hit("缩略图", thumbbox)
        elif not partial and not body and kind == "photo" and not share:
            tiles = [t for t in page["tiles"] if contains(thumbbox, center(t)) and
                     .21 < t[2] < .27 and abs(t[1] - lo) < .012 and abs(t[3] - (hi - lo)) < .012]
            # 仅点击可核实的独立图片，避开头像、链接与播放控件。
            unsafe = any(inside(r, thumbbox) and (URL.search(r["text"]) or compact(r["text"]) in ACTIONS)
                         for r in lines)
            if len(tiles) == 1 and tiles[0] not in page.get("play_symbols", []) and not unsafe:
                hit = Hit("缩略图", tuple(tiles[0]))
        result.rows.append(Row(box, kind, preview, hit, fingerprint, share, current_day,
                               reliable, rail, position, partial))
    # 本人相册中偶发「文字在上、窄图在下」的布局，左栏无方形缩略图时按右侧配文列与下方图像带补成一条。
    if CFG.self_album:
        for r in lines:
            x, y, w, h = r["box"]
            if not (start + .012 < y < .90 and .012 <= h <= .04 and .427 < x < .445):
                continue
            if any(row.box[1] - .012 <= line_center(r) <= row.box[1] + row.box[3] + .012 for row in result.rows):
                continue
            if compact(r["text"]).startswith(("#", "＃")):
                continue
            img_rows = [yy for yy in range(int((y + h + .012) * len(diff)), min(len(diff), int((y + .14) * len(diff))))
                        if (diff[yy, 90:280] > 4).mean() > .25]
            if len(img_rows) < 20:
                continue
            lo = y - .003
            bottom = img_rows[-1] / len(diff) + .004
            nxt = [row.box[1] for row in result.rows if row.box[1] > lo]
            if nxt:
                bottom = min(bottom, min(nxt) - .004)
            body = [q for q in lines if lo - .002 <= line_center(q) < bottom and .427 < q["box"][0] < .445]
            body.sort(key=line_center)
            preview = "".join(q["text"] for q in body) or r["text"]
            day = ""
            ok = False
            rail = ""
            near = [d for d in dates if abs(d.y - lo) <= .03]
            if len(near) == 1:
                parsed = rail_date(near[0].text, stamp, year, None)
                if parsed:
                    day, ok, rail = parsed[0].isoformat(), near[0].reliable(), near[0].text
            if not day:
                prev = [row for row in result.rows if row.box[1] < lo and row.day]
                if prev:
                    day, ok = prev[-1].day, False
            result.rows.append(Row((.164, lo, .796, max(.02, bottom - lo)), "photo", preview,
                                   Hit("配文", tuple(r["box"]), r["text"]), "", "", day, ok, rail, offset + lo, False))
        result.rows.sort(key=lambda row: row.box[1])
    # 不跳过任何像素分组遗漏的可见相册配文。
    for r in lines:
        x, y, w, h = r["box"]
        if not (start + .012 < y < .961 and .012 <= h <= .04):
            continue
        if result.boundary and (not result.rows or y > sum(result.rows[-1].box[1::2]) - .005):
            continue
        if (.427 < x < .445 or (.171 < x < .187 and w > .27)) and not any(
                row.box[1] - .012 <= line_center(r) <= row.box[1] + row.box[3] + .012 for row in result.rows):
            if y < start + .13 and not any(row.box[1] < y for row in result.rows):
                continue
            raise Uncertain("列表有未归属的配文，已保留这一屏。")
    if not result.rows and not result.boundary:
        raise Uncertain("未识别到相册条目。")
    return result


def already_done(row, posts):
    identity = row.identity()
    # 屏幕顶部仅露出上一条已存动态的末行残段时视为已存，避免重复打开。
    b0 = identity["preview"]
    if b0 and row.box[1] < .13 and len(words(b0)) >= 3:
        for post in posts:
            a0 = post["list_identity"]["preview"]
            if a0 and words(b0) in words(a0) and not words(a0).startswith(words(b0)) \
                    and 0 <= row.position - post["list_identity"]["position"] <= .12:
                return True
    for post in posts:
        old = post["list_identity"]
        if old["kind"] != row.kind or abs(row.position - old["position"]) > .036:
            continue
        if row.day and row.date_ok and post["date"] and row.day != post["date"]:
            continue
        a, b = old["preview"], identity["preview"]
        if a and b and prefix_matches(a, b):
            if row.kind != "photo" or similar_image(row.thumb, old["thumb"]):
                return True
            if row.kind == "photo" and not row.thumb and not old["thumb"] and row.day and post["date"] == row.day:
                return True
        if not (a or b) and similar_image(row.thumb, old["thumb"]):
            return True
        # 分享卡配文首行被遮或漏检时，用备注中记录的分享卡标题辅助去重。
        if row.kind == "card" and b and row.day and post["date"] == row.day:
            share = re.search(r"分享卡「(.+?)」", post.get("note") or "")
            if share and len(words(share.group(1))) >= 10 and len(words(b)) >= 10 and prefix_matches(share.group(1), b):
                return True
        # 短开头存在 OCR 异字时，缩略图指纹与位置同时吻合才判定为同一条。
        if a and b and row.kind == "photo" and similar_image(row.thumb, old["thumb"]) and \
                SequenceMatcher(None, words(a)[:12], words(b)[:12]).ratio() >= .75:
            return True
        if b and row.box[1] < .13 and len(words(b)) >= 3 and a and words(b) in words(a) \
                and not words(a).startswith(words(b)) and 0 <= row.position - old["position"] <= .12:
            return True
        # 滚动后顶部被裁切导致 preview 仅剩原正文后半段时，按同日同位置子串判定已存。
        if a and b and row.day and post["date"] == row.day and len(words(b)) >= 6 \
                and words(b) in words(a) and not words(a).startswith(words(b)):
            return True
    return False


def displacement(old, new, band=(.098, .973), allow_up=False):
    """比较实际可滚动区域。固定栏不作锚点；重复纹理或无重叠均暂停。返回以屏高为单位的位移。"""
    if old.size != new.size:
        raise Uncertain("两次截图的尺寸改变。")
    a, b = (rgb(im, 160).astype(np.float32) for im in (old, new))
    H, W = a.shape[:2]
    lo, hi = round(H * band[0]), round(H * band[1])
    a, b = a[lo:hi, 5:151], b[lo:hi, 5:151]
    n = len(a)

    def cost(d):
        left, right = (a[d:], b[:n - d]) if d >= 0 else (a[:n + d], b[-d:])
        delta = np.abs(left - right).max(axis=2)
        signal = (np.ptp(left, axis=1).max(axis=1) > 14) | (np.ptp(right, axis=1).max(axis=1) > 14)
        return float(np.minimum(delta[signal], 60).mean()) if signal.sum() >= 5 else 100.

    if cost(0) < .9:
        return 0.
    bound = min(round(.65 * H), n - 24)
    scores = sorted((cost(d), d) for d in range(-bound if allow_up else 0, bound + 1))
    best, d = scores[0]
    if best > 12 or any(v < best + 1.3 and abs(k - d) > 3 for v, k in scores[1:]):
        # 纯文字长文在低分辨率缩略下误差略超阈值时，改用 560 宽高清复核。
        hd = _hires_shift(old, new, band, allow_up)
        if hd is not None:
            return hd
        raise Uncertain("前后截图没有可核对的连续重叠。")
    return d / H


def _hires_shift(old, new, band, allow_up):
    a, b = (rgb(im, 560).astype(np.float32) for im in (old, new))
    H, W = a.shape[:2]
    lo, hi = round(H * band[0]), round(H * band[1])
    a, b = a[lo:hi, 17:W - 32], b[lo:hi, 17:W - 32]
    n = len(a)

    def cost(d):
        left, right = (a[d:], b[:n - d]) if d >= 0 else (a[:n + d], b[-d:])
        delta = np.abs(left - right).max(axis=2)
        signal = (np.ptp(left, axis=1).max(axis=1) > 14) | (np.ptp(right, axis=1).max(axis=1) > 14)
        return float(np.minimum(delta[signal], 60).mean()) if signal.sum() >= 40 else 100.

    bound = min(round(.65 * H), n - 80)
    scores = sorted((cost(d), d) for d in range(-bound if allow_up else 0, bound + 1))
    best, d = scores[0]
    if d == 0 or best >= 1.5 or any(v < best + 10 and abs(k - d) > 3 for v, k in scores[1:]):
        return None
    return d / H
