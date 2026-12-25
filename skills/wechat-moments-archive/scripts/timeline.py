"""离线拼接与全局运行时配置。坐标均为左上角原点的窗口宽高比例，沿 Y 轴逐屏累计。"""
import base64
import os
import re
import statistics
import unicodedata
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from difflib import SequenceMatcher

CONFIDENCE = 0.70
MARK = "〔?〕"
_ILLEGAL_FILENAME = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f-\x9f]+')


def _default_year():
    return date.today().year


def parse_iso_date(value, label="日期"):
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    text = str(value).strip()
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"{label}格式无效（须为 YYYY-MM-DD）：{text}") from exc


def _parse_self_album(raw):
    text = (raw or "").strip().lower()
    if text in {"self", "own", "me", "1", "true", "yes"}:
        return True
    if text in {"friend", "other", "0", "false", "no"}:
        return False
    return False


@dataclass
class Config:
    owner: str = ""
    self_album: bool = False
    start: date = field(default_factory=lambda: date(_default_year(), 1, 1))
    end: date = field(default_factory=lambda: date(_default_year(), 12, 31))

    def mode_name(self):
        return "self" if self.self_album else "friend"

    def owner_label(self):
        return self.owner.strip() or ("本人" if self.self_album else "好友")

    def range_file_tag(self):
        if (self.start.month, self.start.day) == (1, 1) and (self.end.month, self.end.day) == (12, 31) and self.start.year == self.end.year:
            return str(self.start.year)
        return f"{self.start.isoformat()}_{self.end.isoformat()}"

    def range_title(self):
        if (self.start.month, self.start.day) == (1, 1) and (self.end.month, self.end.day) == (12, 31) and self.start.year == self.end.year:
            return f"{self.start.year} 年"
        return f"{self.start.isoformat()} 至 {self.end.isoformat()} "

    def safe_owner_tag(self):
        cleaned = _ILLEGAL_FILENAME.sub("_", self.owner_label()).strip(". ")
        return cleaned or "moments"

    def md_filename(self, full=True):
        suffix = "_全文.md" if full else ".md"
        return f"{self.safe_owner_tag()}_朋友圈_{self.range_file_tag()}{suffix}"

    def month_keys(self):
        months = set()
        y, m = self.start.year, self.start.month
        while (y, m) <= (self.end.year, self.end.month):
            months.add(f"{y:04d}-{m:02d}")
            if m == 12:
                y, m = y + 1, 1
            else:
                m += 1
        return months


def _init_config():
    year = _default_year()
    start_env = os.environ.get("MOMENTS_START", "").strip()
    end_env = os.environ.get("MOMENTS_END", "").strip()
    start = parse_iso_date(start_env, "MOMENTS_START") if start_env else date(year, 1, 1)
    end = parse_iso_date(end_env, "MOMENTS_END") if end_env else date(start.year, 12, 31)
    mode_env = os.environ.get("MOMENTS_MODE", "").strip() or os.environ.get("MOMENTS_SELF", "").strip()
    return Config(
        owner=os.environ.get("MOMENTS_OWNER", "").strip(),
        self_album=_parse_self_album(mode_env),
        start=start,
        end=end,
    )


CFG = _init_config()


def configure(*, owner=None, self_album=None, mode=None, start=None, end=None):
    """更新全局运行时配置，所有模块实时读取 CFG 字段。"""
    if owner is not None:
        CFG.owner = str(owner).strip()
    if mode is not None:
        CFG.self_album = _parse_self_album(mode)
    if self_album is not None:
        CFG.self_album = bool(self_album)
    if start is not None:
        CFG.start = parse_iso_date(start, "起始日期")
    if end is not None:
        CFG.end = parse_iso_date(end, "结束日期")
    elif start is not None and not os.environ.get("MOMENTS_END", "").strip():
        CFG.end = date(CFG.start.year, 12, 31)
    if CFG.start > CFG.end:
        raise ValueError(f"起始日期（{CFG.start.isoformat()}）不能晚于结束日期（{CFG.end.isoformat()}）。")
    return CFG


def compact(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).casefold()


def number(value):
    if value.isdigit():
        return int(value)
    digits = "零一二三四五六七八九"
    value = value.replace("两", "二")
    if "十" in value:
        tens, units = value.split("十", 1)
        return (digits.index(tens) if tens else 1) * 10 + (digits.index(units) if units else 0)
    return digits.index(value)


CLOCK = r"(?:[01]?\d|2[0-3]):[0-5]\d"
MONTH_DAY = r"(\d{1,2})月(\d{1,2})[日号]?"
DAY_MONTH = r"(\d{1,2})[日号](\d{1,2})月"
COUNT = r"(\d{1,4}|[一二两三四五六七八九]?十[一二三四五六七八九]?|[一二两三四五六七八九])"


def parse_date(text, captured, ceiling=None, year=None):
    """整行匹配；只保留界面确实显示的时分。无年份月日按时间倒序跨年。"""
    raw = unicodedata.normalize("NFKC", text).strip()
    raw = re.sub(r"^(\d{1,2})\s+(\d{1,2})\s*月", r"\2月\1日", raw)
    s = compact(raw)
    clock = None
    time_match = re.search(r"(" + CLOCK + r")$", s)
    if time_match:
        clock = time_match[0].zfill(5)
        s = s[:time_match.start()]
    day = captured.date()
    relative = {"今天": 0, "今日": 0, "刚刚": 0, "昨天": 1, "昨日": 1, "前天": 2}
    if s in relative:
        return day - timedelta(days=relative[s]), clock
    ago = re.fullmatch(COUNT + r"(天|周|小时|分钟)前", s)
    if ago:
        unit = {"天": "days", "周": "weeks", "小时": "hours", "分钟": "minutes"}[ago[2]]
        return (captured - timedelta(**{unit: number(ago[1])})).date(), clock
    try:
        absolute = re.fullmatch(r"(\d{4})年" + MONTH_DAY, s) or re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", s)
        if absolute:
            return date(*map(int, absolute.groups())), clock
        md = re.fullmatch(MONTH_DAY, s)
        dm = re.fullmatch(DAY_MONTH, s)
        if md or dm:
            m, d = map(int, md.groups() if md else (dm[2], dm[1]))
        elif re.fullmatch(r"\d{2,4}月", s):
            digits = s[:-1]
            options = [(int(digits[i:]), int(digits[:i])) for i in (1, 2) if 1 <= len(digits) - i <= 2
                       and 1 <= int(digits[i:]) <= 12 and 1 <= int(digits[:i]) <= 31]
            if len(options) != 1:
                return None
            m, d = options[0]
        else:
            return None
        limit = min(ceiling or day, day)
        if year:
            return date(year, m, d), clock
        # 先比较月日再构造 date，避免跨年闰日误判。
        yyyy = limit.year - ((m, d) > (limit.month, limit.day))
        return date(yyyy, m, d), clock
    except (ValueError, OverflowError):
        return None


@dataclass
class Item:
    text: str
    kind: str
    x: float
    y: float
    w: float
    h: float
    confidence: float
    stamp: datetime
    screens: set
    uncertain: bool = False
    conflict: bool = False

    def shown(self):
        return self.text + ("" if self.reliable() else MARK)

    def reliable(self):
        return not (self.conflict or self.uncertain or self.confidence < CONFIDENCE or "\ufffd" in self.text)


HEADERS = {"朋友圈", "微信朋友圈", "moments", "相册", "朋友圈相册"}
NOTICES = re.compile(r"^(?:朋友|对方|非对方(?:的)?(?:好友|朋友)|仅|只|以下|该朋友|该用户).{0,16}"
                     r"(?:三天|3天|半年|六个月|一个月|一个星期|三日|十条|10条)"
                     r"(?:的?(?:朋友圈|动态)|(?:内容)?可见|内)?[。！.]?$")
YEAR = re.compile(r"((?:19|20)\d{2})年")
PHOTO = re.compile(r"^(?:\[图片\]|【图片】|图片|(?:共|可见)?(?:配图|图片)?\d{1,2}张(?:图(?:片)?|照(?:片)?)?)$")
VIDEO = re.compile(r"^(?:\[视频\]|【视频】|视频|播放视频)$")
LINK = re.compile(r"^(?:\[链接\]|【链接】|链接|网页链接)$")


def ordered(items):
    """同一横行先读左侧日期，再读右侧正文，保留 OCR 原有行内次序。"""
    items = sorted(items, key=lambda p: p.y)
    i = 0
    while i < len(items):
        j = i + 1
        while j < len(items) and items[j].y - items[i].y <= min(.017, max(.006, items[i].h * .50)):
            j += 1
        yield from sorted(items[i:j], key=lambda p: p.x)
        i = j


def _owner_keys():
    owner = compact(CFG.owner)
    return {owner, owner + "的朋友圈"} if owner else set()


def classify(p):
    t = compact(p.text)
    if YEAR.fullmatch(t):
        return "year"
    if parse_date(p.text, p.stamp):
        return "date"
    if p.x < .26 and re.fullmatch(r"[\do〇il?年月日号/.-]{2,18}", t) and ("月" in t or "年" in t):
        p.uncertain = True
        return "date"
    if t in _owner_keys():
        return "author"
    if t in {"全文", "展开全文", "展开", "收起"}:
        return "fold"
    if t in {"赞", "点赞", "评论", "更多评论", "查看全部评论"}:
        return "action"
    if NOTICES.match(t):
        return "notice"
    if PHOTO.fullmatch(t) or VIDEO.fullmatch(t) or LINK.fullmatch(t):
        return "label"
    if re.fullmatch(CLOCK, t):
        return "clock"
    return "text"


def join_rail(items):
    # Mac 相册常把大字号的日和小字号的月识别为两个框，甚至上下错开。
    for p in list(items):
        if p not in items or p.x > .23 or not re.fullmatch(r"\d{1,2}[日号]?", compact(p.text)):
            continue
        nearby = [q for q in items if q is not p and q.x < .27 and
                  re.fullmatch(r"\d{1,2}月", compact(q.text)) and
                  abs(q.y - p.y) < max(.042, p.h) and abs(q.x - p.x) < .15]
        if len(nearby) == 1:
            q = nearby[0]
            day = re.match(r"\d+", compact(p.text))[0]
            p.text = f"{q.text}{day}日"
            x, y = min(p.x, q.x), min(p.y, q.y)
            p.w, p.h = max(p.x + p.w, q.x + q.w) - x, max(p.y + p.h, q.y + q.h) - y
            p.x, p.y = x, y
            p.confidence = min(p.confidence, q.confidence)
            items.remove(q)


def frame_items(page):
    stamp = datetime.fromisoformat(page["captured_at"])
    n = page["screen"]
    lines = []
    owner_keys = _owner_keys()
    for r in page["lines"]:
        x, y, w, h = r["box"]
        t = r["text"].strip()
        if not t or (y < .09 and compact(t) in HEADERS) or (y < .052 and compact(t) in ({"微信", "wechat"} | owner_keys)):
            continue
        # Vision 偶尔将左侧日期栏和右侧正文合并为单条观察结果。
        parts = r.get("columns", [])
        if len(parts) == 2 and parse_date(parts[0]["text"], stamp):
            lines.append(Item(parts[0]["text"], "", *parts[0]["box"], r["confidence"], stamp, {n}))
            t = parts[1]["text"]
            x, y, w, h = parts[1]["box"]
        lines.append(Item(t, "", x, y, w, h, r["confidence"], stamp, {n}, y <= .001 or y + h >= .998))
    join_rail(lines)
    tiles = [Item("播放图标" if b in page.get("play_symbols", []) else "", "tile", *b, 1., stamp, {n})
             for b in page.get("tiles", []) if b[1] + b[3] > .07]
    for p in lines:
        p.kind = classify(p)
        for tile in tiles:
            if (tile.x <= p.x + p.w * .5 <= tile.x + tile.w and tile.y <= p.y + p.h * .5 <= tile.y + tile.h):
                p.kind = "inside"
                break
    for p in [v for v in lines if v.kind == "date"]:
        date_and_time = parse_date(p.text, stamp)
        if not date_and_time or date_and_time[1]:
            continue
        nearby = [q for q in lines if q.kind == "clock" and abs(q.y - p.y) <= .015
                  and -.014 <= q.x - p.x - p.w <= .065]
        if len(nearby) == 1:
            q = nearby[0]
            p.text += " " + q.text
            p.w = q.x + q.w - p.x
            p.confidence = min(q.confidence, p.confidence)
            p.uncertain |= q.uncertain
            lines.remove(q)
    return list(ordered(lines + tiles))


@dataclass
class Frame:
    page: dict
    items: list = field(init=False)
    pixels: bytes = field(init=False)
    rows: list = field(init=False)

    def __post_init__(self):
        self.items = frame_items(self.page)
        self.pixels = base64.b64decode(self.page.get("preview_rgb24x160", ""), validate=True)
        self.rows = []
        if not self.pixels:
            return
        if len(self.pixels) != 24 * 160 * 3:
            raise ValueError("截图的像素摘要已损坏")
        for y in range(160):
            row = self.pixels[y * 72:(y + 1) * 72]
            bits = 0
            for i in range(3, 66):
                delta = row[i] - row[69 + i % 3]
                magnitude = abs(delta)
                feature = (1 if delta < -17 else 2 if delta > 17 else 0)
                for bit, level in ((4, 48), (8, 96), (16, 152), (32, 208)):
                    if magnitude > level:
                        feature |= bit
                bits = (bits << 6) | feature
            self.rows.append(bits)


@dataclass
class Match:
    shift: float
    same: bool = False
    strong: bool = False


def same_picture(a, b):
    if not a.pixels or not b.pixels:
        return False
    if a.pixels == b.pixels:
        return True
    # 忽略窗口边框与右侧瞬态滚动条。
    changed = 0
    for y in range(11, 155):
        i = y * 72 + 3
        changed += sum(abs(x - z) > 13 for x, z in zip(a.pixels[i:i + 63], b.pixels[i:i + 63]))
        if changed > 24:
            return False
    return True


def pixel_shift(a, b):
    if not a.rows or not b.rows:
        return None
    scores = []
    for delta in range(0, 113):
        pairs = [(x, z) for x, z in zip(a.rows[12 + delta:152], b.rows[12:152 - delta]) if x or z]
        if len(pairs) < 7 or len({x for x, _ in pairs}) < 3:
            continue
        different = sum(bin(x ^ z).count("1") for x, z in pairs)
        signal = sum(bin(x | z).count("1") for x, z in pairs)
        scores.append((different / signal, delta))
    if not scores:
        return None
    best, delta = min(scores)
    if best > .27 or any(s < best + .045 and abs(d - delta) > 3 for s, d in scores):
        return None
    return delta / 160


def align(a, b):
    if (a.page["width"], a.page["height"]) != (b.page["width"], b.page["height"]):
        return None
    if same_picture(a, b) and matching_words(a, b):
        return Match(0., True, True)
    anchors = []
    for p in a.items:
        if p.kind in {"tile", "author", "fold", "label", "notice"}:
            continue
        for q in b.items:
            dy = p.y - q.y
            if -.012 <= dy <= .76 and abs(p.x - q.x) < .035 and compact(p.text) == compact(q.text):
                anchors.append((dy, p.y, compact(p.text)))
    image_dy = pixel_shift(a, b)
    if image_dy is not None:
        near = [d for d, _, _ in anchors if abs(d - image_dy) < .014]
        return Match(max(0., statistics.median(near) if near else image_dy), strong=True)
    if not anchors:
        return None

    def support(center):
        return {(round(y, 3), t) for d, y, t in anchors if abs(center - d) <= .012}

    scored = [(len(support(d)), d) for d, _, _ in anchors]
    count, shift = max(scored)
    if any(size == count and abs(d - shift) > .025 for size, d in scored):
        return None
    hits = support(shift)
    distinctive = any(len(t) >= 6 for _, t in hits)
    body_keys = {compact(p.text) for p in a.items if p.kind in {"text", "inside"}}
    strong = count >= 2 and len({t for _, t in hits}) >= 2 and any(t in body_keys and len(t) >= 3 for _, t in hits)
    if not strong and not distinctive:
        return None
    return Match(max(0., statistics.median(d for d, _, _ in anchors if abs(d - shift) < .012)), strong=strong)


def same_item(p, q):
    if abs(p.x - q.x) > .032:
        return False
    if p.kind == "tile" or q.kind == "tile":
        if p.kind != q.kind or abs(p.w - q.w) > .034:
            return False
        overlap = min(p.y + p.h, q.y + q.h) - max(p.y, q.y)
        return overlap > .70 * min(p.h, q.h)
    if abs(p.y - q.y) > max(.012, min(.025, min(p.h, q.h) * .55)):
        return False
    s, t = compact(p.text), compact(q.text)
    return s == t or equivalent_date(p, q) or (min(len(s), len(t)) >= 2 and
                      (s in t or t in s or SequenceMatcher(None, s, t).ratio() >= .60))


def equivalent_date(p, q):
    if p.kind != "date" or q.kind != "date":
        return False
    a = parse_date(p.text, p.stamp)
    return a is not None and a == parse_date(q.text, q.stamp)


def matching_words(a, b):
    for first, second in ((a, b), (b, a)):
        for p in first.items:
            if p.kind not in {"text", "date", "year", "inside"} or not p.reliable():
                continue
            if not any(same_item(p, q) and (p.kind != "date" or equivalent_date(p, q)) for q in second.items):
                return False
    return True


def merge_item(old, new):
    old.screens.update(new.screens)
    if old.kind == "tile":
        bottom = max(old.y + old.h, new.y + new.h)
        old.y = min(old.y, new.y)
        old.h = bottom - old.y
        old.text = old.text or new.text
        return
    s, t = compact(old.text), compact(new.text)
    old.conflict |= s != t and not equivalent_date(old, new) and not ((s in t and old.uncertain) or (t in s and new.uncertain))
    if (not new.uncertain, new.confidence, len(t)) > (not old.uncertain, old.confidence, len(s)):
        old.text, old.confidence, old.kind, old.stamp = new.text, new.confidence, new.kind, new.stamp
    old.uncertain = old.uncertain and new.uncertain


class Timeline:
    def __init__(self):
        self.segments = [[]]
        self.previous = None
        self.offset = 0.
        self.streak = 0
        self.gaps = []
        self.empty = []
        self.previous_refs = []

    def add(self, frame):
        match = align(self.previous, frame) if self.previous else None
        if not any(p.kind not in {"notice", "author"} for p in frame.items):
            self.empty.append(frame.page["screen"])
        self.streak = self.streak + 1 if match and match.same else 1
        if self.previous and match is None:
            self.gaps.append(frame.page["screen"])
            self.segments.append([])
            self.previous_refs = []
            self.offset = 0.
        elif match:
            self.offset += match.shift
        pool = list(self.previous_refs)
        refs = []
        for p in frame.items:
            q = replace(p, y=p.y + self.offset, screens=set(p.screens))
            candidates = [i for i, prior in enumerate(pool) if same_item(prior, q)]
            if candidates:
                i = min(candidates, key=lambda pos: abs(pool[pos].y - q.y))
                old = pool.pop(i)
                merge_item(old, q)
                refs.append(old)
            else:
                self.segments[-1].append(q)
                refs.append(q)
        self.previous, self.previous_refs = frame, refs
        return match

    def result(self, mode="auto"):
        posts, notices, boundary = [], [], None
        for seg in self.segments:
            items = list(ordered(seg))
            notices.extend(p.text for p in items if p.kind == "notice" and p.text not in notices)
            rail = date_rail(items)
            mode_now = choose_layout(items, rail) if mode == "auto" else mode
            group, stop = read_segment(items, mode_now, rail if rail is not None else .275)
            posts.extend(group)
            if stop:
                boundary = stop
                break
        posts.sort(key=lambda p: p["date"] or "", reverse=True)
        slots = {}
        for i, post in enumerate(posts):
            if post["date"] and post["time"]:
                slots.setdefault(post["date"], []).append(i)
        for indices in slots.values():
            timed = sorted((posts[i] for i in indices), key=lambda p: p["time"], reverse=True)
            for i, post in zip(indices, timed):
                posts[i] = post
        return posts, notices, boundary


def date_rail(items):
    candidates = []
    for i, p in enumerate(items):
        if p.kind != "date" or p.x > .28:
            continue
        if any(abs(q.y - p.y) < .055 and q.x > p.x + .11 and q.kind in {"tile", "text", "label"}
               for q in items[max(0, i - 3):i + 5]):
            candidates.append(p.x)
    return min(.275, min(candidates) + .08) if candidates else None


def choose_layout(items, rail):
    if rail is not None:
        return "album"
    for p in items:
        if p.kind in {"date", "year"}:
            return "album"
        if p.kind in {"author", "text", "tile"}:
            return "feed"
    return "album"


def media_info(content):
    tiles = [p for p in content if p.kind == "tile"]
    labels = [compact(p.text) for p in content if p.kind in {"label", "inside", "text"}]
    photo = any(PHOTO.fullmatch(t) for t in labels if t)
    video = any(VIDEO.fullmatch(t) for t in labels if t)
    link = any(LINK.fullmatch(t) or re.search(r"https?://|(?:www\.|mp\.weixin\.qq\.com/)", t) for t in labels)
    video |= any(p.kind == "inside" and re.fullmatch(r"\d{1,2}:\d{2}", compact(p.text)) is not None for p in content)
    play = any(tile.text == "播放图标" for tile in tiles)
    grid = any(abs(a.y - b.y) < .025 and abs(a.w - b.w) < .03 and
               -.005 <= b.x - a.x - a.w <= .045 for a in tiles for b in tiles if a is not b)
    kinds = []
    if photo or (grid and not (video or play or link)):
        kinds.append("图片" if photo else "图片" + MARK)
    if video:
        kinds.append("视频")
    elif play:
        kinds.append("视频" + MARK)
    if link:
        kinds.append("链接")
    if tiles and not kinds:
        kinds.append("缩略图类型待核" + MARK)
    count = len(tiles) if tiles and (photo or grid) and not (video or play or link) else None
    explicit = {int(m[1]) for t in labels for m in [re.fullmatch(r"可见(?:配图|图片)?(\d{1,2})张(?:图片?|照片)?", t)] if m}
    if count is None and len(explicit) == 1 and not (video or play or link):
        count = explicit.pop()
    return {"types": kinds, "visible_image_count": count, "visible_thumbnail_count": len(tiles),
            "screen_labels": [p.shown() for p in content if p.kind in {"label", "inside"}]}


def make_post(content, label, value, clock, extra, allow_date_only):
    body = [p.shown() for p in content if p.kind in {"text", "clock", "date", "year"}]
    date_only = not body and not any(p.kind in {"tile", "label", "inside", "fold"} for p in content)
    if date_only and not allow_date_only:
        return None
    evidence = sorted(set().union(*(p.screens for p in content + ([label] if label else []))))
    notes = list(extra)
    if date_only:
        notes.append("仅辨出日期，正文及媒体待核" + MARK)
    if not value:
        notes.append("发布时间待核" + MARK)
    if any(p.kind == "fold" and "收起" not in p.text for p in content):
        notes.append("正文折叠，仅录入可见部分")
    return {"date": value.isoformat() if value else None, "time": clock,
            "date_label": label.shown() if label else None, "body": "\n".join(body),
            "media": media_info(content), "screens": evidence, "notes": notes}


def read_segment(items, mode, rail_limit):
    output = []
    content = []
    label = value = clock = ceiling = year = None
    last_bottom = None
    notes = []
    stop = None
    used_labels = set()

    def flush():
        nonlocal content, notes, last_bottom
        post = make_post(content, label, value, clock, notes, label is not None and id(label) not in used_labels)
        if post and (not value or CFG.start <= value <= min(CFG.end, label.stamp.date())):
            output.append(post)
            if label:
                used_labels.add(id(label))
        content, notes, last_bottom = [], [], None

    footer_indices = set()
    if mode == "feed" and any(p.kind == "author" for p in items):
        last = None
        interaction = False
        for i, p in enumerate(items):
            if p.kind == "author":
                if last is not None:
                    footer_indices.add(last)
                last = None
                interaction = False
            elif p.kind == "action" and last is not None:
                interaction = True
            elif p.kind == "date" and not interaction:
                last = i
            elif p.kind in {"text", "tile", "label"} and not interaction:
                last = None
        if last is not None:
            footer_indices.add(last)
        bounded_feed = True
    else:
        bounded_feed = False

    after_footer = False
    for i, p in enumerate(items):
        if p.kind == "notice":
            continue
        if p.kind == "author":
            if content:
                flush()
                clock = None
            if mode == "feed":
                label = value = clock = None
            content.append(p)
            after_footer = False
            continue
        if p.kind == "action" or (after_footer and bounded_feed):
            continue
        is_rail = p.x <= rail_limit
        is_date = p.kind == "date" and ((mode == "album" and is_rail) or
                                         (mode == "feed" and (not bounded_feed or i in footer_indices)))
        is_year = p.kind == "year" and mode == "album" and is_rail
        if is_date or is_year:
            reliable = p.reliable()
            if mode == "album":
                flush()
            if is_year:
                year = int(YEAR.fullmatch(compact(p.text))[1]) if reliable else None
                value = clock = label = None
                if not year or year >= CFG.start.year:
                    continue
                old_label = f"{year}年"
            else:
                label = p
                parsed = parse_date(p.text, p.stamp, ceiling, year)
                value, clock = parsed if parsed and reliable else (None, None)
                if value and value > p.stamp.date():
                    value = clock = None
                if value:
                    ceiling = value
                value_for_stop = value
                if mode == "feed":
                    flush()
                    label = value = clock = None
                    after_footer = True
                if not value_for_stop or value_for_stop >= CFG.start:
                    continue
                old_label = value_for_stop.isoformat()
            stop = {"label": p.text, "date": old_label, "screen": min(p.screens)}
            break
        if p.kind == "clock" and mode == "album" and is_rail and label and value:
            clock = compact(p.text).zfill(5) if p.confidence >= CONFIDENCE else None
            content.append(replace(p, kind="time_evidence"))
            continue
        gap = p.y - last_bottom if last_bottom is not None else 0
        prior_card_thumbnail = p.kind == "tile" and any(q.kind == "tile" and abs(q.x - p.x) < .025 for q in content)
        if (mode == "album" and (gap > .072 or (prior_card_thumbnail and gap > .035)) and
                p.kind in {"text", "tile", "label"} and content):
            flush()
            notes.append("同日条目按画面间距分隔" + MARK)
            clock = None
        content.append(p)
        last_bottom = max(last_bottom or p.y, p.y + p.h)
    if not stop:
        flush()
    return output, stop
