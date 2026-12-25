"""从 deep 的帖子和本地截图生成年度/周期回顾素材目录与汇总文件。"""
import filecmp
import html
import os
import re
import shutil
import tempfile
from collections import Counter
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import date
from itertools import groupby
from pathlib import Path
from urllib.parse import quote

from PIL import Image

from deep_detail import BAND
from deep_layout import Uncertain, displacement
from moments import write_atomic
from timeline import CFG, MARK

ARCHIVE = "年度回顾素材"
PENDING = "日期待核"
INDEX = "总目录.md"
CAPTIONS = "全年配文.txt"
DETAIL = "详情页截图.png"
ILLEGAL = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f-\x9f]')


def known_day(post):
    value = post.get("date") or ""
    list_date_only = post.get("status") == "skipped"
    if post.get("date_uncertain") or (list_date_only and not post.get("list_identity", {}).get("date_ok")):
        return ""
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return ""


def copy_image(source, target):
    """相同素材优先硬链接复用原件，跨卷时先复制到临时文件再原子替换。"""
    if not source.is_file():
        return target.is_file()
    if target.is_file() and (source.samefile(target) or filecmp.cmp(source, target, shallow=False)):
        return True
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".pending-") as tmp:
        staged = Path(tmp) / target.name
        try:
            os.link(source, staged)
        except OSError:
            shutil.copyfile(source, staged)
        staged.replace(target)
    return True


def export_images(output, folder, media_items):
    numbers, saved = Counter(), Counter()
    missing = []
    for media in sorted(media_items, key=lambda m: m["index"]):
        kind = "视频封面" if media["video"] else "图"
        numbers[kind] += 1
        name = f"{kind}{numbers[kind]:02d}.png"
        if copy_image(output / media["path"], folder / name):
            saved[kind] += 1
        else:
            missing.append("缺" + name)
    return saved["图"], saved["视频封面"], missing


def detail_screenshot(output, post, target, rebuild):
    if post.get("status") == "skipped":
        return "详情未打开"
    views = post.get("detail_views", [])
    if views:
        paths = [output / view["path"] for view in views]
    else:
        # 兼容旧版 sources 记录：仅保留 _dN 详情页截图。
        paths = [output / s for s in post.get("sources", [])
                 if re.fullmatch(r"P\d+_d\d+\.png", Path(s).name)]
    if not paths or not all(p.is_file() for p in paths):
        return "" if target.is_file() else "缺详情截图"
    if len(paths) == 1:
        copy_image(paths[0], target)
        return ""
    if views and target.is_file() and not rebuild:
        return ""

    with ExitStack() as stack:
        images = [stack.enter_context(Image.open(path)) for path in paths]
        canvas, note = stitch_detail(images, [view["offset"] for view in views])
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".pending-") as tmp:
        staged = Path(tmp) / DETAIL
        canvas.save(staged)
        staged.replace(target)
    return note


def stitch_detail(images, offsets):
    if not offsets:
        offsets = [0.]
        try:
            for before, after in zip(images, images[1:]):
                offsets.append(offsets[-1] + displacement(before, after, band=BAND))
        except Uncertain:
            offsets = []  # 缺少位移记录且无法自动对齐时，按原屏顺排保留全部像素供核对。
    width, height = images[0].size
    if offsets and all(im.size == (width, height) for im in images):
        shifts = [round((off - offsets[0]) * height) for off in offsets]
        canvas = Image.new("RGB", (width, height + shifts[-1]))
        canvas.paste(images[0], (0, 0))
        top = round(BAND[0] * height)
        # 保留首屏固定栏，后续视口从内容区起覆盖前屏重叠处与底栏。
        for im, shift in zip(images[1:], shifts[1:]):
            canvas.paste(im.crop((0, top, width, height)), (0, top + shift))
        return canvas, ""
    canvas = Image.new("RGB", (max(im.width for im in images), sum(im.height for im in images)), "white")
    y = 0
    for im in images:
        canvas.paste(im, (0, y))
        y += im.height
    return canvas, "详情按原屏顺排，可能有重叠"


@dataclass
class Entry:
    post: dict
    day: str
    relative: Path
    photos: int
    covers: int
    notes: list

    @property
    def stamp(self):
        clock = self.post.get("time") or ""
        if clock and self.post.get("time_uncertain"):
            clock += MARK
        return " ".join(filter(None, [self.day or PENDING + MARK, clock]))

    def chronological_key(self):
        clock = (self.post.get("time") or "") if self.day else ""
        return (not self.day, self.day, not clock, clock.zfill(5), -self.post["order"])

    def caption(self):
        return self.stamp + "\n\n" + self.post["body"]

    def index_line(self):
        preview = " ".join(self.post["body"][:30].splitlines()) or empty_caption(self.post)
        preview = re.sub(r"([\\`*_\[\]~|])", r"\\\1", html.escape(preview, quote=False))
        details = [f"图片 {self.photos} 张"]
        if self.covers:
            details.append(f"视频封面 {self.covers} 张")
        details.extend(self.notes)
        link = quote(self.relative.as_posix()) + "/"
        return f"- {self.stamp}　{preview}　{'，'.join(details)}　[打开文件夹]({link})"


def empty_caption(post):
    return "详情待核" if post.get("status") == "skipped" else "无配文"


class AnnualArchive:
    def __init__(self, output):
        self.output = output
        self.root = output / ARCHIVE
        self.sequences = Counter()
        self.entries = []

    def sync(self, posts, *, rebuild=False):
        self.root.mkdir(parents=True, exist_ok=True)
        # deep 只追加帖子；首次打开或重建时从头回放，抓取中仅增量处理新落盘记录。
        for post in sorted(posts[len(self.entries):], key=lambda p: p["order"]):
            day = known_day(post)
            seq = self.sequences[day] + 1
            prefix = ILLEGAL.sub("", post["body"][:10]).strip().rstrip(". ")
            prefix = prefix or ("有配文" if post["body"] else empty_caption(post))
            relative = Path(day[:7] or PENDING) / f"{day or PENDING}_{seq:02d}_{prefix}"
            folder = self.root / relative
            folder.mkdir(parents=True, exist_ok=True)
            photos, covers, notes = export_images(self.output, folder, post.get("images", []))
            detail_note = detail_screenshot(self.output, post, folder / DETAIL, rebuild)
            if detail_note:
                notes.append(detail_note)
            entry = Entry(post, day, relative, photos, covers, notes)
            caption = folder / "配文.txt"
            content = entry.caption()
            if not caption.exists() or caption.read_bytes() != content.encode("utf-8"):
                write_atomic(caption, content)
            self.entries.append(entry)
            self.sequences[day] = seq
        if rebuild:
            self._prune_stale()
        self.write_indexes()

    def _prune_stale(self):
        """离线 --rebuild 后清理已从 posts_full.json 移除或重排后作废的旧条目文件夹。"""
        valid_months = {e.relative.parts[0] for e in self.entries}
        valid_entries = {e.relative for e in self.entries}
        for child in list(self.root.iterdir()):
            if not child.is_dir() or child.name.startswith(".pending-"):
                continue
            if child.name not in valid_months:
                shutil.rmtree(child)
                continue
            for sub in list(child.iterdir()):
                if sub.is_dir() and not sub.name.startswith(".pending-"):
                    if (Path(child.name) / sub.name) not in valid_entries:
                        shutil.rmtree(sub)

    def write_indexes(self):
        entries = sorted(self.entries, key=Entry.chronological_key)
        lines = [f"# {CFG.owner_label()} · {CFG.range_title()}朋友圈年度回顾素材", ""]
        if not entries:
            lines.extend(["当前已归档 0 条朋友圈。", ""])
        stats = {}
        for month, group in groupby(entries, key=lambda entry: entry.relative.parts[0]):
            batch = list(group)
            lines.extend([f"## {month}", ""])
            lines.extend(entry.index_line() for entry in batch)
            lines.append("")
            stats[month] = (len(batch), sum(e.photos for e in batch), sum(e.covers for e in batch))
        lines.extend(["## 已归档素材统计", "", "| 月份 | 朋友圈条数 | 图片总数 | 视频封面数 |",
                      "| --- | ---: | ---: | ---: |"])
        months = CFG.month_keys() | stats.keys()
        for month in sorted(months):
            count, photos, covers = stats.get(month, (0, 0, 0))
            lines.append(f"| {month} | {count} | {photos} | {covers} |")
        lines.append(f"| 合计 | {len(entries)} | {sum(e.photos for e in entries)} | {sum(e.covers for e in entries)} |")
        write_atomic(self.root / INDEX, "\n".join(lines) + "\n")
        blocks = [entry.caption() for entry in entries if entry.post["body"]]
        write_atomic(self.root / CAPTIONS, "\n\n".join(blocks) + ("\n" if blocks else ""))
