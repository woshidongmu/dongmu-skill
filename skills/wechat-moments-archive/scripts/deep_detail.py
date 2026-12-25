"""详情拼接、页脚与媒体证据。未见过的版式抛 Uncertain，调用方保留来源图。"""
import re
from pathlib import Path
from dataclasses import dataclass, replace
from datetime import datetime

import numpy as np
from PIL import Image, ImageOps

from deep_layout import (ACTIONS, FOLD, Hit, Uncertain, center, check_overlay,
                         contains, line_center, owner_compact, owner_page, prefix_matches,
                         pxbox, rgb, spans, words)
from timeline import CFG, CLOCK, CONFIDENCE, MARK, compact, parse_date

DETAIL_TITLES = {"详情", "朋友圈详情", "动态详情", "朋友圈动态详情"}
VIEWER_TITLES = {"图片", "图片查看", "图片查看器", "图片预览", "图片和视频"}
BAND = (.062, .977)
VIDEO_LABELS = {"视频", "播放视频", "[视频]"}
DURATION = re.compile(r"\d{1,2}:\d{2}")
ELLIPSIS = re.compile(r"(?:…|⋯|\.{2,})[。.]?$")


def author_ellipsis(raw, preview):
    if not preview:
        return False
    pv=re.sub(r"\s","",preview.rstrip())
    if not ELLIPSIS.search(pv):
        rw=ELLIPSIS.sub("",re.sub(r"\s","",raw.rstrip()))
        return len(pv)>=8 and rw.startswith(pv) and len(rw)>=len(pv)+10
    pv=ELLIPSIS.sub("",pv)
    rw=ELLIPSIS.sub("",re.sub(r"\s","",raw.rstrip()))
    return len(pv)>=8 and rw.startswith(pv) and len(rw)>=len(pv)+2


def header(rows):
    return any(compact(r["text"]) in DETAIL_TITLES and line_center(r)<.09 for r in rows)


def authors(rows):
    owner = owner_compact()
    if not owner:
        return []
    return [r for r in rows if compact(r["text"]) == owner and .055 < line_center(r) < .38
            and .06 < r["box"][0] < .65]


def text_in_tile(box, tile):
    """整行都须在同一图块里。只容纳截图缩采样和 OCR 框取整的边差。"""
    x, y, w, h = box
    left, top, width, height = tile
    return (contains(tile, center(box)) and x >= left-.002 and y >= top-.002
            and x+w <= left+width+.002 and y+h <= top+height+.002)


def skipped_middle_line(row, body, previews):
    hit = getattr(row, "hit", None)
    if not hit or getattr(hit, "role", "") != "配文" or not body:
        return False
    label = words(hit.label or "")
    pv = words(row.preview)
    if len(label) < 4 or not pv.startswith(label) or len(pv) <= len(label):
        return False
    if not prefix_matches(hit.label, body[0]["text"]):
        return False
    rest = pv[len(label):]
    tail = words("".join(r["text"] for r in body[1:4]))
    return len(rest) >= 3 and rest[:min(len(rest), 14)] in tail


def trailing_emoji_mismatch(preview, previews):
    """处理 5–6 字短配文末尾表情在列表与详情被 OCR 识别为不同单字的情况。"""
    a = words(preview)
    if not 5 <= len(a) <= 6 or not all("\u4e00" <= c <= "\u9fff" for c in a[:-1]):
        return False
    for p in previews:
        b = words(p)
        if len(b) >= len(a) and b[:len(a)-1] == a[:-1] and b[len(a)-1] != a[-1]:
            return True
    return False


def verify_detail(snap, row):
    rows=snap.page["lines"]
    check_overlay(rows)
    strong = header(rows) or snap.window["title"] in DETAIL_TITLES
    author = [r for r in authors(rows) if not any(text_in_tile(r["box"], t) for t in snap.page["tiles"])]
    if not strong and not author:
        raise Uncertain("打开后未找到详情标题或作者栏。")
    if owner_page(rows)[0] and not strong:
        raise Uncertain("点击后仍显示个人相册。")
    margin = rgb(snap.image, 240)[:, 5:14]
    if margin.size and float(np.median(margin)) < 90:
        raise Uncertain("检测到微信处于深色模式，请先在微信「设置 → 通用 → 外观」中切换为「浅色」模式后再抓取。")
    # A list thumbnail containing words is not evidence that the caption opened.
    body=sorted([r for r in rows if BAND[0]<line_center(r)<BAND[1] and r not in author
                 and not any(text_in_tile(r["box"], t) for t in snap.page["tiles"])], key=line_center)
    previews=["".join(s["text"] for s in body[i:i+3]) for i in range(min(9,len(body)))]
    if row.preview and not any(prefix_matches(row.preview, p) for p in previews):
        if not skipped_middle_line(row, body, previews) and not trailing_emoji_mismatch(row.preview, previews):
            raise Uncertain("详情正文开头与刚打开的那条配文不符。")
    if not row.preview and not (author and strong and row.thumb):
        raise Uncertain("无配文条目未能同时核实作者和详情页。")
    if author:
        return author[0]["box"][0], sum(author[0]["box"][1::2])
    if not row.preview:
        raise Uncertain("详情缺少配文起点。")
    first=next(r for i,r in enumerate(body) if i<len(previews) and prefix_matches(row.preview,previews[i]))
    return first["box"][0],first["box"][1]-.002


def is_muted(image, box):
    colors=np.asarray(image.crop(pxbox(image,box)).convert("RGB"))
    if not colors.size:
        return False
    values=colors.mean(axis=2)
    background=np.percentile(values,85)
    ink=values[values<background-14] if background>128 else values[values>np.percentile(values,15)+14]
    if not ink.size:
        return False
    return 58 < np.percentile(ink,20) < 193


def footer(snap, row, col, top):
    """时间需要页脚位置和样式／交互栏佐证。正文中独占一行的历史日期不作截点。"""
    rows=snap.page["lines"]
    stamp=datetime.fromisoformat(snap.page["captured_at"])
    out=[]
    tiny=[]
    for r in rows:
        x,y,w,h=r["box"]
        if not (top < y < BAND[1] and col-.06 <= x <= col+.10) or any(
                text_in_tile(r["box"], t) for t in snap.page["tiles"]):
            continue
        t=r["text"]
        qtime = next((q for q in rows if q is not r and abs(line_center(q)-line_center(r))<.012
                      and -.012 < q["box"][0]-x-w < .07 and re.fullmatch(CLOCK,compact(q["text"]))), None)
        printed=t+(" "+qtime["text"] if qtime else "")
        source=re.fullmatch(r"(.*?(?:" + CLOCK + r"))\s*(?:视频号|公众号|服务号|小程序|QQ音乐|网易云音乐|酷狗音乐|腾讯视频|微信读书|微信听书|小红书|抖音|哔哩哔哩|bilibili|微博|知乎|得到|喜马拉雅|搜狐|今日头条)\s*(?:[·．.•]?\s*\S.*)?", printed)
        if source:
            printed=source[1]
        elif CFG.self_album:
            trash=re.fullmatch(r"(.*?(?:" + CLOCK + r"))\s*([^\d\s]{1,2})", printed)
            if trash:
                printed=trash[1]
        parsed=parse_date(printed,stamp)
        if not parsed and re.fullmatch(CLOCK,compact(t)) and row.day and row.date_ok:
            parsed=(datetime.fromisoformat(row.day).date(),compact(t).zfill(5))
        if not parsed:
            continue
        actions=any(compact(q["text"]) in {"赞","点赞","评论","··","••","···","•••","…","更多","回复"}
                    and q["box"][0]>x+w and abs(line_center(q)-line_center(r))<.026
                    and not any(text_in_tile(q["box"], t) for t in snap.page["tiles"]) for q in rows)
        if not (actions or is_muted(snap.image,r["box"])):
            continue
        # A subsequent caption on the same baseline/column invalidates the footer,
        # unless an explicit interaction area has begun.
        below=[q for q in rows if y+h+.006 < q["box"][1] < min(y+.12,BAND[1])
               and abs(q["box"][0]-x)<.032 and q["box"][2]>.13]
        if below and not actions and not any(compact(q["text"]) in ACTIONS or "评论" in q["text"]
                                              for q in rows if y <= line_center(q) < y+.13):
            likes = all(q.get("confidence", 1) <= .5 and q["box"][3] >= .03
                        and sum("\u4e00" <= ch <= "\u9fff" for ch in q["text"]) <= 1 for q in below)
            if not (CFG.self_album and likes and is_muted(snap.image, r["box"])):
                continue
        confidence=min(r["confidence"],qtime["confidence"] if qtime else 1)
        out.append((y,parsed,printed,confidence))
        tiny.append(h<.011 and re.fullmatch(CLOCK,compact(printed)) is not None)
    if len(out)>1 and not all(tiny) and any(tiny):
        out=[o_ for o_,t_ in zip(out,tiny) if not t_]
    if len(out)>1:
        raise Uncertain("详情里出现多个可能的发布时间。")
    return out[0] if out else None


@dataclass
class Text:
    r: dict
    box: tuple
    flagged: bool = False

    @property
    def text(self):
        return self.r["text"]

    def shown(self):
        return self.text+(MARK if self.flagged or self.r["confidence"]<CONFIDENCE or "\ufffd" in self.text else "")


@dataclass
class Tile:
    box: tuple
    video: bool
    snap: object
    local: tuple


def caption_text(lines, image):
    """满行后同列、以正常行距续排的文字合回原段。空行和短行后的硬换行保留。"""
    paragraphs = []
    previous = None
    for line in lines:
        x, y, _, h = line.box
        wrapped = False
        if previous is not None:
            left, top, width, height = previous.box
            line_height = (h + height) / 2
            char_width = line_height * image.height / image.width
            advance = (y + h/2) - (top + height/2)
            wrapped = (left + width >= .96 - 1.5 * char_width and abs(x-left) <= char_width
                       and .65*line_height < advance < 1.9*line_height)
        if wrapped:
            paragraphs[-1] += line.shown()
        else:
            paragraphs.append(line.shown())
        previous = line
    return "\n".join(paragraphs)


def text_mostly_in_tile(box, tile):
    """图内大字的 OCR 框略宽于图块时，中心在图内且绝大部分面积在图内仍视为图内文字。"""
    if not contains(tile, center(box)):
        return False
    x, y, w, h = box
    left, top, width, height = tile
    ox = min(x + w, left + width) - max(x, left)
    oy = min(y + h, top + height) - max(y, top)
    return ox > 0 and oy > 0 and ox * oy >= .85 * w * h


def edge_clipped_text(box, tile, views, others=()):
    """处理图块顶/底边缘被裁切半行字的 OCR 框略微越界情况：越界像素须全为页面底色（或落在同排/同列已识别邻格内）。"""
    if not contains(tile, center(box)):
        return False
    x, y, w, h = box
    left, top, width, height = tile
    if x >= left-.002 and x+w <= left+width+.002 and y >= top-.002 and y+h <= top+height+.002:
        return True
    if h > .03 or w > width+.01:
        return False
    views = sorted(views, key=lambda v: not (.062 <= top-v[1] and top+height-v[1] <= .977))
    for snap, off in views:
        ly = y-off
        if not (.062 <= ly and ly+h <= .977):
            continue
        c, W, H = _ink(snap)
        X0, X1 = int(x*W)-1, int((x+w)*W)+2
        Y0, Y1 = int(ly*H)-1, int((ly+h)*H)+2
        L, R = round(left*W), round((left+width)*W)
        T, B = round((top-off)*H), round((top+height-off)*H)
        ys = np.arange(Y0, Y1)[:, None]; xs = np.arange(X0, X1)[None, :]
        out = (ys < T) | (ys >= B) | (xs < L) | (xs >= R)
        for o in others:
            if (o is not tile and abs(o[0]-left) < .006 and abs(o[2]-width) < .006 and abs(o[3]-height) < .006
                    and 0 <= o[1]-(top+height) <= .02):
                oT, oB = round((o[1]-off)*H), round((o[1]+o[3]-off)*H)
                oL, oR = round(o[0]*W), round((o[0]+o[2])*W)
                out &= ~((ys >= oT) & (ys < oB) & (xs >= oL) & (xs < oR))
                continue
            if o is tile or abs(o[1]-top) >= .006 or abs(o[3]-height) >= .006:
                continue
            oL, oR = round(o[0]*W), round((o[0]+o[2])*W)
            out &= ~((ys >= T) & (ys < B) & (xs >= oL) & (xs < oR))
        if Y0 < 0 or X0 < 0 or Y1 > H or X1 > W:
            return False
        return bool(out.any()) and not (c[Y0:Y1, X0:X1][out] >= 2).any()
    return False


def straddle_text(box, tile, others, views):
    """处理图内被左右裁切大字的 OCR 框向两侧略微外推情况：越界列须为页面底色或落在同排邻格内。"""
    if not contains(tile, center(box)):
        return False
    x, y, w, h = box
    left, top, width, height = tile
    if not (y >= top-.002 and y+h <= top+height+.002):
        return False
    if not (x < left and x+w > left+width and left-x <= .03 and x+w-left-width <= .03):
        return False
    row = [o for o in others if o is not tile and abs(o[1]-top) < .006 and abs(o[3]-height) < .006]
    for snap, off in views:
        if not (.062 <= top-off and top+height-off <= .977):
            continue
        c, W, H = _ink(snap)
        T, B = round((top-off)*H), round((top+height-off)*H)
        L, R = round(left*W), round((left+width)*W)
        X0, X1 = int(x*W)-1, int((x+w)*W)+2
        if X0 < 0 or X1 > W:
            return False
        for X in list(range(X0, L)) + list(range(R, X1)):
            if any(round(o[0]*W) <= X < round((o[0]+o[2])*W) for o in row):
                continue
            if (c[T:B, X] >= 2).any():
                return False
        return True
    return False


def span_tiles(box, tiles, views):
    """处理 OCR 将同排相邻两格内同高度文字连成一行跨格识别的情况：格间缝须为页面底色。"""
    x, y, w, h = box
    hit = [t for t in tiles if t[0] < x+w and x < t[0]+t[2] and t[1] < y+h and y < t[1]+t[3]]
    if len(hit) < 2:
        return False
    top, height = hit[0][1], hit[0][3]
    if any(abs(t[1]-top) > .006 or abs(t[3]-height) > .006 for t in hit):
        return False
    if not (y >= max(t[1] for t in hit)-.002 and y+h <= min(t[1]+t[3] for t in hit)+.002):
        return False
    hit.sort(key=lambda t: t[0])
    if x < hit[0][0]-.004 or x+w > hit[-1][0]+hit[-1][2]+.004:
        return False
    gaps = [(a[0]+a[2], b[0]) for a, b in zip(hit, hit[1:])]
    if any(g1-g0 > .012 or g1-g0 < 0 for g0, g1 in gaps):
        return False
    for snap, off in views:
        if not (.062 <= top-off and top+height-off <= .977):
            continue
        c, W, H = _ink(snap)
        T, B = round((top-off)*H)+2, round((top+height-off)*H)-2
        for g0, g1 in gaps:
            X0, X1 = round(g0*W)+1, round(g1*W)-1
            if X1 > X0 and (c[T:B, X0:X1] >= 2).any():
                return False
        return True
    return False


def ghost_fragment(t, body):
    """过滤正文行右侧偶发的低置信度 OCR 细碎片。"""
    if t.r["confidence"] > .35 or t.box[3] >= .012:
        return False
    x, y, w, h = t.box
    cy = y + h / 2
    for o in body:
        if o is t or o.box[3] < .015 or o.r["confidence"] <= t.r["confidence"]:
            continue
        ox, oy, ow, oh = o.box
        if oy <= cy <= oy + oh and x >= ox + ow * .3:
            return True
    return False


def merge_split_tiles(tiles, views):
    """合并被图内浅色区域上下切断的同一张海报或竖版图块。"""
    tiles = sorted(tiles, key=lambda t: t.box[1])
    merged = []
    for t in tiles:
        if merged:
            a = merged[-1]
            ax, ay, aw, ah = a.box
            bx, by, bw, bh = t.box
            gap_top, gap_bottom = ay + ah, by
            if (abs(ax - bx) < .02 and abs(aw - bw) < .03 and -.01 <= gap_bottom - gap_top < .25
                    and _gap_is_image(ax, aw, gap_top, gap_bottom, views)):
                top, bottom = min(ay, by), max(ay + ah, by + bh)
                left, right = min(ax, bx), max(ax + aw, bx + bw)
                loc = a.local
                if a.snap is t.snap and a.local is not None:
                    off = ay - a.local[1]
                    loc = (left, top - off, right - left, bottom - top)
                merged[-1] = replace(a, box=(left, top, right - left, bottom - top), local=loc, video=a.video or t.video)
                continue
        merged.append(t)
    return merged


def _gap_is_image(x, w, gap_top, gap_bottom, views):
    if gap_bottom - gap_top <= .002:
        return True
    for snap, off in views:
        top, bottom = gap_top - off, gap_bottom - off
        if top < .056 or bottom > .977:
            continue
        im = np.asarray(snap.image.convert("RGB")).astype(np.int16)
        H, W = im.shape[:2]
        bg = np.median(im[:, int(.975 * W):int(.99 * W)].reshape(-1, 3), axis=0)
        y0, y1 = int(top * H), max(int(top * H) + 1, round(bottom * H))
        x0, x1 = int((x + .01) * W), int((x + w - .01) * W)
        region = im[y0:y1, x0:x1]
        if region.size == 0:
            continue
        return float((np.abs(region - bg).max(axis=2) > 17).mean()) > .6
    return False


def _ink(snap):
    a = np.asarray(snap.image.convert("RGB")).astype(np.int16)
    H, W = a.shape[:2]
    bg = np.median(a[:, int(.02*W):int(.06*W)], axis=1)
    return np.abs(a - bg[:, None]).max(axis=2), W, H


def _soft_edge(c, L, R, y0, y1):
    """识别浅底海报边缘：边缘多行存在淡色对比像素（正文文字行远低于此阈值）。"""
    band = c[max(0, y0):max(0, y1), L:R]
    if band.size == 0:
        return False
    return (band >= 2).mean() >= .55 and ((band >= 2) & (band <= 9)).mean() >= .08


def _extend_vertical(c, snap, L, R, T, B, x0, x1, y0, y1, W, H, grow=True):
    full = c > 9
    """沿同一左右边界向上下延伸图块，跨过图内与页面同色的行或被白字打断的行。
    延伸部分的墨迹不得越出左右边界（像素与越界的 OCR 行都算），每个延伸过的一侧须以整行实色收边，
    外圈须干净。返回 (T2, B2)，不满足时返回 None。"""
    if L-8 < 0 or R+8 > W:
        return None
    outside = full.copy(); outside[:, L:R] = False
    band = slice(x0, x1)
    # OCR 行越出左右边界的，整行高度（含上下 4 像素）都算界外，避免把正文末行的笔画尾巴并进来。
    # 图内被裁切的文字，OCR 框会比图边多出十几像素，容差取 1.5% 宽度。
    for r in snap.page["lines"]:
        bx, by, bw_, bh_ = r["box"]
        if bx*W < L-.015*W or (bx+bw_)*W > R+.015*W:
            outside[max(0, int(by*H)-4):min(H, round((by+bh_)*H)+4), x0] = True
    def extend(y, step):
        gap, last = 0, y
        while y0 <= y+step < y1:
            y += step
            if outside[y, band].any():
                break
            if full[y, L:R].any():
                last, gap = y, 0
            else:
                gap += 1
                if gap > .02*H:
                    break
        return last
    T2, B2 = (extend(T, -1), extend(B-1, 1)+1) if grow else (T, B)
    def snap_edge(y_far, y_near, top):
        rng = range(y_far, y_near-2) if top else range(y_far, y_near+2, -1)
        for y in rng:
            if top:
                if (y-8 >= 0 and not full[y-8:y-2, L:R].any() and full[y, L:R].mean() >= .75
                        and full[y+1, L:R].mean() >= .75):
                    return y
            else:
                if (not full[y+2:y+8, L:R].any() and full[y-1, L:R].mean() >= .75
                        and full[y-2, L:R].mean() >= .75):
                    return y
        return y_near
    if T2 < T-2 and not (full[T2:T2+3, L:R].any(axis=0).mean() >= .9 or _soft_edge(c, L, R, T2, T2+16)):
        T2 = snap_edge(T2, T, True)
    if B2 > B+2 and not (full[B2-3:B2, L:R].any(axis=0).mean() >= .9 or _soft_edge(c, L, R, B2-16, B2)):
        B2 = snap_edge(B2, B, False)
    if full[T2:B2, L-8:L-2].any() or full[T2:B2, R+2:R+8].any():
        return None
    if T2-8 < y0 or B2+8 > y1:
        return None
    if full[T2-8:T2-2, L:R].any() or full[B2+2:B2+8, L:R].any():
        return None
    top_full = full[T2:T2+3, L:R].any(axis=0).mean() >= .9
    bottom_full = full[B2-3:B2, L:R].any(axis=0).mean() >= .9
    top_ok = top_full or _soft_edge(c, L, R, T2, T2+16)
    bottom_ok = bottom_full or _soft_edge(c, L, R, B2-16, B2)
    if (T2 < T-2 and not top_ok) or (B2 > B+2 and not bottom_ok) or not (top_full or bottom_full):
        return None
    return T2, B2


def extend_tile(snap, local, col, lo, hi):
    """对详情中唯一被白色大字或浅色半区打断的图块，沿左右边界向上下/右侧严格补全完整外框。"""
    c, W, H = _ink(snap)
    x, y, w, h = local
    L, R, T, B = round(x*W), round((x+w)*W), round(y*H), round((y+h)*H)
    full = c > 9
    if 0 < L and R < W and B > T:
        R2 = R
        while R2 < min(W-1, R+12) and full[T:B, R2].mean() >= .95:
            R2 += 1
        if R2 > R and full[T:B, R2].mean() <= .02:
            R = R2
        L2 = L
        while L2 > max(1, L-12) and full[T:B, L2-1].mean() >= .95:
            L2 -= 1
        if L2 < L and full[T:B, L2-1].mean() <= .02:
            L = L2
    grown = False
    if 0 < L and R < W and B-T >= 40:
        # 色块交界处偶有一两列恰与底色相同，容许连续 ≤3 列不达标；只看框内上下各缩 3 行。
        R3, x, weak = R, R, 0
        while x < int(.96*W):
            if (c[T+3:B-3, x] >= 2).mean() >= .95:
                R3, weak = x+1, 0
            else:
                weak += 1
                if weak > 3:
                    break
            x += 1
        if (R3-R >= 40 and R3+8 <= W and (c[T:B, R3+2:R3+8] >= 2).mean() <= .02
                and T-8 >= 0 and B+8 <= H
                and (c[T-8:T-2, L:R3] >= 2).mean() <= .02 and (c[B+2:B+8, L:R3] >= 2).mean() <= .02
                and max((c[y, R:R3] >= 2).mean() for y in range(T, T+4)) >= .9
                and max((c[y, R:R3] >= 2).mean() for y in range(B-4, B)) >= .9):
            cross = False
            for r in snap.page["lines"]:
                bx, by, bw_, bh_ = r["box"]
                if by*H < B and (by+bh_)*H > T and bx*W < R3 and (bx+bw_)*W > R3+.015*W:
                    cross = True
            if not cross:
                R, grown = R3, True
    got = _extend_vertical(c, snap, L, R, T, B, int((col-.03)*W), int(.96*W), int(lo*H), int(hi*H), W, H)
    if grown and (not got or (abs(got[0]-T) <= 2 and abs(got[1]-B) <= 2)):
        return (L/W, T/H, (R-L)/W, (B-T)/H)
    if not got or (abs(got[0]-T) <= 2 and abs(got[1]-B) <= 2):
        return None
    return (L/W, got[0]/H, (R-L)/W, (got[1]-got[0])/H)


def light_poster(snap, col, lo, hi, grow=True):
    """列表为图片动态且详情未检出图块时，用低阈值连通分量补测浅底单张海报外框。"""
    c, W, H = _ink(snap)
    full = c > 9
    x0, x1 = int((col-.03)*W), int(.96*W)
    y0, y1 = int(lo*H), int(hi*H)
    if y1-y0 < 40:
        return None
    k = 4
    sub = full[y0:y1, x0:x1]
    h, w = sub.shape[0]//k, sub.shape[1]//k
    small = sub[:h*k, :w*k].reshape(h, k, w, k).any(axis=(1, 3))
    seen = np.zeros_like(small, dtype=bool)
    comps = []
    for sy, sx in zip(*np.nonzero(small)):
        if seen[sy, sx]:
            continue
        stack = [(sy, sx)]; seen[sy, sx] = True
        l = r = sx; t = b = sy
        while stack:
            cy, cx = stack.pop()
            l, r, t, b = min(l, cx), max(r, cx), min(t, cy), max(b, cy)
            for ny, nx in ((cy-1, cx), (cy+1, cx), (cy, cx-1), (cy, cx+1)):
                if 0 <= ny < h and 0 <= nx < w and small[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True; stack.append((ny, nx))
        if (r-l+1)*k >= .10*W and (b-t+1)*k >= .037*H:
            comps.append((l, t, r, b))
    if not comps:
        return None
    l, t, r, b = max(comps, key=lambda c: (c[2]-c[0]+1)*(c[3]-c[1]+1))
    L, R, T, B = x0+l*k, x0+(r+1)*k, y0+t*k, y0+(b+1)*k
    cols = np.nonzero(full[T:B, L:R].mean(axis=0) > .5)[0]
    rows = np.nonzero(full[T:B, L:R].mean(axis=1) > .5)[0]
    if not len(cols) or not len(rows):
        return None
    L, R, T, B = L+cols[0], L+cols[-1]+1, T+rows[0], T+rows[-1]+1
    # 主块左右边须连续实色。
    if min(full[T:B, L:L+3].any(axis=1).mean(), full[T:B, R-3:R].any(axis=1).mean()) < .9:
        return None
    got = _extend_vertical(c, snap, L, R, T, B, x0, x1, y0, y1, W, H, grow)
    if not got:
        return None
    T2, B2 = got
    bw, bh = R-L, B2-T2
    if bw < .10*W or bh < .10*W or not .4 <= bw/bh <= 2.5:
        return None
    return (L/W, T2/H, bw/W, bh/H)

def _rows_extent(c, x0, x1, y_lo, y_hi):
    rows = np.nonzero((c[y_lo:y_hi, x0:x1] >= 2).mean(axis=1) >= .5)[0]
    return (y_lo+rows[0], y_lo+rows[-1]+1) if len(rows) else None


def _rows_run(c, x0, x1, y_lo, y_hi, mid):
    """取包含中线行的连续着色行段（每行至少 50% 列异于底色）。"""
    flags = (c[y_lo:y_hi, x0:x1] >= 2).mean(axis=1) >= .5
    m = mid - y_lo
    if not (0 <= m < len(flags)) or not flags[m]:
        return None
    a = m
    while a > 0 and flags[a-1]:
        a -= 1
    b = m
    while b+1 < len(flags) and flags[b+1]:
        b += 1
    return (y_lo+a, y_lo+b+1)


def _gutter_bounds(W):
    """按截图实际像素宽度自适应缩放多图网格间距范围（Retina 1120px 下保持 4..20px，1x 560px 下为 2..12px）。"""
    s = W / 1120.0
    return max(2, int(round(4 * s))), max(12, int(round(20 * s)))


def _ring_bounds(W):
    """按截图实际像素宽度缩放单格外圈空白核验带（Retina 1120px 下保持 2..6px，1x 560px 下为 1..3px）。"""
    s = W / 1120.0
    r_in = max(1, int(round(2 * s)))
    r_out = max(r_in + 1, int(round(6 * s)))
    return r_in, r_out


def grid_neighbors(snap, locals_, col, lo, hi):
    """以已识别网格格为参照，按自适应底色缝向四周补全浅底或白底网格邻格。"""
    c, W, H = _ink(snap)
    g_lo, g_hi = _gutter_bounds(W)
    span_w = g_hi + 1
    g2_hi = max(g_lo + 4, int(round(13 * W / 1120.0)))
    y_lo, y_hi = int(lo*H), int(hi*H)
    boxes = [(round(x*W), round(y*H), round((x+w)*W), round((y+h)*H)) for x, y, w, h in locals_]
    found = []
    def covered(b):
        return any(not (b[2] <= o[0]+4 or o[2] <= b[0]+4 or b[3] <= o[1]+4 or o[3] <= b[1]+4) for o in boxes+found)
    def ok_cell(b, ref, horizontal, hfrac=.85):
        L, T, R, B = b
        if L < 0 or R+8 > min(W, int(.96*W)) + 8 or T < y_lo or B > y_hi:
            return False
        cell = c[T:B, L:R] >= 2
        if cell.size == 0:
            return False
        if cell.mean() < .55 or min(cell[:, :3].mean(), cell[:, -3:].mean(), cell[:3].mean(), cell[-3:].mean()) < .5:
            ink = c > 9
            sub = ink[T:B, L:R]
            if sub.mean() < .05:
                return False
            rows = np.nonzero(sub.any(axis=1))[0]; cols = np.nonzero(sub.any(axis=0))[0]
            if (rows[-1]-rows[0]+1) < hfrac*(B-T) or (cols[-1]-cols[0]+1) < .85*(R-L):
                return False
            if hfrac < .85 and not (rows[0] <= 4 or rows[-1] >= B-T-5):
                return False
            if T-6 < 0 or B+8 > ink.shape[0] or R+8 > ink.shape[1]:
                return False
            ring = ink.copy()
            for o in boxes+found:
                ring[max(0, o[1]):o[3], max(0, o[0]):o[2]] = False
            if max(ring[T-6:T-2, L:R].mean(), ring[B+2:B+8, L:R].mean(), ring[T:B, R+2:R+8].mean()) > .02:
                return False
            return True
        if horizontal:
            e1 = _rows_extent(c, L+4, R-4, max(y_lo, T-30), min(y_hi, B+30))
            e0 = _rows_extent(c, ref[0]+4, ref[2]-4, max(y_lo, T-30), min(y_hi, B+30))
        else:
            cc = c.T
            e1 = _rows_extent(cc, T+4, B-4, max(0, L-30), min(W, R+30))
            e0 = _rows_extent(cc, ref[1]+4, ref[3]-4, max(0, L-30), min(W, R+30))
        if not (e1 and e0 and abs(e1[0]-e0[0]) <= 4 and abs(e1[1]-e0[1]) <= 4) and horizontal:
            e1 = _rows_run(c, L+4, R-4, max(y_lo, T-30), min(y_hi, B+30), (T+B)//2)
            e0 = _rows_run(c, ref[0]+4, ref[2]-4, max(y_lo, T-30), min(y_hi, B+30), (T+B)//2)
        return bool(e1 and e0 and abs(e1[0]-e0[0]) <= 4 and abs(e1[1]-e0[1]) <= 4)
    def snap(b):
        L, T, R, B = b
        if L < 0 or T < 0 or R > W or B > H or R-L < 20 or B-T < 20:
            return b
        for _ in range(4):
            if (c[T:B, L] >= 2).mean() < .5: L += 1
            if (c[T:B, R-1] >= 2).mean() < .5: R -= 1
            if (c[T, L:R] >= 2).mean() < .5: T += 1
            if (c[B-1, L:R] >= 2).mean() < .5: B -= 1
        return (L, T, R, B)
    def pick(b, ref, horizontal, hfrac=.85):
        sb = snap(b)
        if not covered(sb) and ok_cell(sb, ref, horizontal, hfrac):
            return sb
        if sb != b and not covered(b) and ok_cell(b, ref, horizontal, hfrac):
            return b
        return None
    changed = True
    while changed and len(boxes)+len(found) < 9:
        changed = False
        for ref in boxes+found:
            L, T, R, B = ref
            w, h = R-L, B-T
            Rs = R
            while Rs < R+2 and Rs < W and (c[T:B, Rs] >= 3).mean() > .5:
                Rs += 1
            strip = (c[T:B, Rs:Rs+span_w] >= 3).mean(axis=0)
            g = next((i for i in range(g_lo, span_w) if strip[i] > .5), None) if strip.size >= span_w else None
            if g and (strip[:g] <= .02).all():
                b = (Rs+g, T, Rs+g+w, B)
                b = pick(b, ref, True)
                if b:
                    found.append(b); changed = True; break
            Ls = L
            while Ls > L-2 and Ls-1 >= 0 and (c[T:B, Ls-1] >= 3).mean() > .5:
                Ls -= 1
            Ts = T
            while Ts > T-2 and Ts-1 >= 0 and (c[Ts-1, L:R] >= 3).mean() > .5:
                Ts -= 1
            if Ls-span_w >= 0:
                strip = (c[T:B, Ls-span_w:Ls] >= 3).mean(axis=0)[::-1]
                g = next((i for i in range(g_lo, span_w) if strip[i] > .5), None)
                if not g:
                    g2 = next((i for i in range(g_lo, min(span_w, g2_hi)) if strip[i] > .15), None)
                    if g2 and abs((Ls-g2-w) - round(col*W)) <= 6:
                        g = g2
                if g and (strip[:g] <= .02).all():
                    b = (Ls-g-w, T, Ls-g, B)
                    b = pick(b, ref, True)
                    if b:
                        found.append(b); changed = True; break
            if Ts-span_w >= y_lo:
                strip = (c[Ts-span_w:Ts, L:R] >= 3).mean(axis=1)[::-1]
                g = next((i for i in range(g_lo, span_w) if strip[i] > .5), None)
                if g and (strip[:g] <= .02).all():
                    b = (L, Ts-g-h, R, Ts-g)
                    b = pick(b, ref, False)
                    if b:
                        found.append(b); changed = True; break
            # 下方（新的一行从最左一格开始）
            if L == min(o[0] for o in boxes+found):
                strip = (c[B:B+span_w, L:R] >= 3).mean(axis=1)
                g = next((i for i in range(g_lo, span_w) if strip[i] > .5), None) if strip.size >= span_w else None
                if g and (strip[:g] <= .02).all():
                    b = (L, B+g, R, B+g+h)
                    b = pick(b, ref, False)
                    if b:
                        found.append(b); changed = True; break
        if not changed and len(boxes)+len(found) >= 3:
            allb = boxes+found
            for cr in allb:
                for rr in allb:
                    if abs(cr[1]-rr[1]) <= 3 or abs(cr[0]-rr[0]) <= 3:
                        continue
                    b = (cr[0], rr[1], cr[2], rr[3])
                    if any(abs(o[0]-b[0]) <= 3 and abs(o[1]-b[1]) <= 3 for o in allb):
                        continue
                    # 尺寸取自网格本身，不做 snap 收边（白边会被收进 4 像素）。
                    b = b if (not covered(b) and ok_cell(b, rr, True, .75)) else None
                    if b:
                        found.append(b); changed = True; break
                if changed:
                    break
    return [(b[0]/W, b[1]/H, (b[2]-b[0])/W, (b[3]-b[1])/H) for b in found]

def square_fix(snap, local, lo, hi):
    """对网格中因边缘浅色被量矮或量窄的图块，按实测正方形着色边界修正。"""
    c, W, H = _ink(snap)
    x, y, w, h = local
    L, T, R, B = round(x*W), round(y*H), round((x+w)*W), round((y+h)*H)
    e = _rows_extent(c, L+4, R-4, max(int(lo*H), T-30), min(int(hi*H), B+30))
    if not e or e == (T, B):
        return None
    if e[0] <= T+1 and e[1] >= B-1 and abs((e[1]-e[0])-(R-L)) <= 3:
        return (x, e[0]/H, w, (e[1]-e[0])/H)
    if T <= e[0] <= T+3 and B-3 <= e[1] <= B and abs((e[1]-e[0])-(R-L)) <= 3:
        return (x, e[0]/H, w, (e[1]-e[0])/H)
    S = R - L
    if e[0] <= T+1 and e[1] >= min(int(hi*H), B+30)-1 and T+S+8 <= int(hi*H):
        e2 = _rows_run(c, L+4, R-4, max(int(lo*H), T-30), T+S+8, (T+B)//2)
        if e2 and e2[0] <= T+1 and abs(e2[1]-(T+S)) <= 3 and abs((e2[1]-e2[0])-S) <= 3:
            below = c[e2[1]+2:e2[1]+8, L:R]
            if below.size and (below >= 2).mean() <= .02:
                return (x, e2[0]/H, w, (e2[1]-e2[0])/H)
    e3 = _rows_run(c, L+4, R-4, int(lo*H), int(hi*H), (T+B)//2)
    if e3 and e3[0] <= T+1 and e3[1] >= B-1:
        S3 = e3[1]-e3[0]
        if 20 <= S3-(R-L) <= 60 and L+S3+8 <= W:
            R2 = R
            while R2 < L+S3+4 and (c[e3[0]:e3[1], R2] >= 2).mean() >= .95:
                R2 += 1
            if (abs((R2-L)-S3) <= 3 and (c[e3[0]:e3[1], R2+2:R2+8] >= 2).mean() <= .02
                    and e3[0]-8 >= 0 and (c[e3[0]-8:e3[0]-2, L:R2] >= 2).mean() <= .02
                    and (c[e3[1]+2:e3[1]+8, L:R2] >= 2).mean() <= .02):
                return (x, e3[0]/H, (R2-L)/W, S3/H)
    return None

def tall_row(snap, locals_, lo, hi):
    """当多列网格中白底文字截图与照片被切碎时，按列投影与等距底色缝重测整组正方形网格。"""
    c, W, H = _ink(snap)
    g_lo, g_hi = _gutter_bounds(W)
    y_lo, y_hi = int(lo*H), int(hi*H)
    bs = sorted((round(x*W), round(y*H), round((x+w)*W), round((y+h)*H)) for x, y, w, h in locals_)
    if not 2 <= len(bs) <= 3:
        return None
    w0 = bs[0][2]-bs[0][0]
    if any(abs((b[2]-b[0])-w0) > 4 for b in bs):
        return None
    for p_, q in zip(bs, bs[1:]):
        if not g_lo <= q[0]-p_[2] <= g_hi:
            return None
    def cells(b):
        f = (c[y_lo:y_hi, b[0]+4:b[2]-4] >= 2).mean(axis=1)
        on = f > .05  # 白底文字截图里有些行着色不足一半，只把整行底色当缝
        t, e = b[1]+2-y_lo, b[3]-3-y_lo
        if not (0 < t < len(f) and 0 < e < len(f)) or not on[t] or not on[e]:
            return None
        while t > 0 and on[t-1]: t -= 1
        while e+1 < len(f) and on[e+1]: e += 1
        segs, i = [], t
        while i <= e:
            if on[i]:
                j = i
                while j+1 <= e and on[j+1]: j += 1
                segs.append((y_lo+i, y_lo+j+1)); i = j+1
            else:
                j = i
                while j+1 <= e and not on[j+1]: j += 1
                if not g_lo <= j-i+1 <= g_hi or (f[i:j+1] > .05).any():
                    return None
                i = j+1
        return segs
    segs = [cells(b) for b in bs]
    if not all(segs) or any(len(sg) != len(segs[0]) for sg in segs) or len(segs[0]) > 3:
        return None
    for sg in segs:
        for (t, e), (t0, e0) in zip(sg, segs[0]):
            if abs(t-t0) > 4 or abs(e-e0) > 4 or abs((e-t)-w0) > 4:
                return None
    T, B = segs[0][0][0], segs[0][-1][1]
    if any(T > b[1]+4 or B < b[3]-4 for b in bs):
        return None
    L, R = bs[0][0], bs[-1][2]
    if T-8 < 0 or B+8 > c.shape[0] or L-8 < 0 or R+8 > c.shape[1]:
        return None
    clean = lambda a: a.size > 0 and (a >= 2).mean() <= .02
    if not (clean(c[T:B, L-8:L-2]) and clean(c[T:B, R+2:R+8]) and clean(c[T-8:T-2, L:R]) and clean(c[B+2:B+8, L:R])):
        return None
    for p_, q in zip(bs, bs[1:]):
        if not clean(c[T:B, p_[2]+1:q[0]-1]):
            return None
    return [(b[0]/W, t/H, (b[2]-b[0])/W, (e-t)/H) for i, (t, e) in enumerate(segs[0]) for b in bs]

def reocr_share_title(views, col, texts, bottom, share):
    """当整屏 OCR 漏掉灰底分享卡标题行时，裁剪并放大 3 倍重新 OCR 核对列表分享标题。"""
    from moments import recognize
    sw=words(share)
    def ok(t):
        a,b=sorted((words(t),sw),key=len)
        return a==b or (len(a)>=12 and len(b)-len(a)<=6 and b.startswith(a))
    top=max((t.box[1]+t.box[3] for t in texts if center(t.box)[1]<bottom),default=None)
    if top is None:
        return None
    for snap,off in views:
        y0,y1=top-off+.002,bottom-off-.002
        if not (BAND[0]<=y0 and y1<=BAND[1] and y1-y0>.02):
            continue
        img=snap.image; W,H=img.size
        x0=int(max(0,col-.01)*W); x1=int(.97*W); py0=int(y0*H); py1=int(y1*H)
        crop=img.crop((x0,py0,x1,py1)); cw,ch=crop.size
        path=Path(snap.path).parent/"_reocr_share.png"
        crop.resize((cw*3,ch*3),Image.Resampling.LANCZOS).save(path)
        try:
            page=recognize(path,detail=True)
        finally:
            try: path.unlink()
            except OSError: pass
        hits=[r for r in page["lines"] if ok(r["text"])]
        if len(hits)!=1:
            continue
        r=hits[0]; bx,by,bw,bh=r["box"]
        local=((x0+bx*cw)/W,(py0+by*ch)/H,bw*cw/W,bh*ch/H)
        return Text({"text":r["text"],"confidence":r["confidence"],"box":local},(local[0],local[1]+off,local[2],local[3]))
    return None

def share_card_top(snap, col, box):
    """浅色封面漏检时，通过分享卡自身均匀浅灰底与圆角边缘定位卡片顶边作为配文边界。"""
    c, W, H = _ink(snap)
    x, y, w, h = box
    strips = [(int((col+.003)*W), int((col+.014)*W)), (int(.86*W), int(.90*W))]
    if x*W >= strips[0][1]+4 and (x+w)*W > strips[1][0]-4:
        yr = int(y*H)-3
        if yr > 0:
            g = (c[yr] >= 5) & (c[yr] <= 20)
            rc = min(W-1, int((x+w)*W)+1)
            while rc < W and g[rc]:
                rc += 1
            if rc-12 >= (x+w)*W+4:
                strips[1] = (rc-12, rc-4)
    if x*W < strips[0][1]+4 or (x+w)*W > strips[1][0]-4:
        return None
    def grey(row):
        return all(5 <= np.median(c[row, a:b]) <= 20 and np.ptp(c[row, a:b]) <= 4 for a, b in strips)
    top, bottom = int(y*H), int((y+h)*H)
    if not all(grey(r) for r in range(top, bottom)):
        return None
    t = top
    while t > 0 and grey(t-1):
        t -= 1
    b = bottom
    while b < H-1 and grey(b):
        b += 1
    # 卡片是圆角：内边距条带变灰之前还有几行只是中间一段是灰底。
    while t > 0 and (c[t-1, strips[0][0]:strips[1][1]] > 3).mean() >= .9:
        t -= 1
    if b-t < .04*H or top-t < 6 or b-bottom < 6:
        return None
    above = c[max(0, t-12):t-2, strips[0][0]:strips[1][1]]
    if above.size == 0 or (above > 3).mean() > .01:
        return None
    return t/H

def faint_grid(snap, col, lo, hi):
    return _faint_grid_strict(snap, col, lo, hi) or _projection_grid(snap, col, lo, hi) or _pitch_grid(snap, col, lo, hi)


def _pitch_grid(snap, col, lo, hi):
    """当白底网格右侧与底色接近导致列投影偏窄时，以各格左实边等距间距结合正方形边长定位 1–3 行网格。"""
    c, W, H = _ink(snap)
    g_lo, g_hi = _gutter_bounds(W)
    m = c >= 2
    x0, x1 = int((col-.03)*W), int(.96*W)
    y0, y1 = int(lo*H), int(hi*H)
    if y1-y0 < 40:
        return None
    rows = [(a+y0, b+y0) for a, b in spans(m[y0:y1, x0:x1].mean(axis=1) > .2, 3) if b-a >= 4]
    tall = [r_ for r_ in rows if r_[1]-r_[0] >= .15*W]
    if not 1 <= len(tall) <= 3 or any(r_ not in tall and (r_[1] > tall[0][0] or r_[1]-r_[0] >= .04*W) for r_ in rows):
        return None
    T, B = tall[0]
    h = B-T
    if h < .15*W or T-6 < y0 or tall[-1][1]+6 > y1:
        return None
    for (t1, b1), (t2, b2) in zip(tall, tall[1:]):
        if abs((b2-t2)-h) > 4 or not g_lo <= t2-b1 <= g_hi or m[b1+1:t2-1, x0:x1].mean() > .02:
            return None
    def row_starts(T_, B_):
        ci = m[T_:B_, x0:x1].mean(axis=0) > .5
        return [x0+a_ for a_, b_ in spans(ci, 3) if b_-a_ >= .10*W]
    starts = row_starts(T, B)
    L0 = starts[0] if starts else -99
    if abs(L0-col*W) > 12:
        return None
    # 格的左边是实边（截图左缘），右侧常与底色同值；所以只用投影段的左端定格位：相邻左端等距 P，缝 g=P-h 在 g_lo–g_hi。
    if not 2 <= len(starts) <= 3:
        return None
    P = starts[1]-starts[0]
    if any(abs((q-p_)-P) > 2 for p_, q in zip(starts, starts[1:])) or not g_lo <= P-h <= g_hi:
        return None
    best = []
    for k, (T_, B_) in enumerate(tall):
        st = starts if k == 0 else row_starts(T_, B_)
        if not st or len(st) > len(starts) or any(abs(a_-b_) > 3 for a_, b_ in zip(st, starts)):
            return None
        if k < len(tall)-1 and len(st) != len(starts):
            return None
        cells = []
        for L in starts[:len(st)]:
            R = L+h
            if R+6 > W:
                return None
            tb = (m[T_:T_+3, L:R].mean(), m[B_-3:B_, L:R].mean())
            if m[T_:B_, L:L+3].mean() < .75 or max(tb) < .9 or m[T_:B_, L:R].mean() < .75:
                return None
            cells.append((L, R))
        for (L, R), (L2, _) in zip(cells, cells[1:]):
            if m[T_:B_, R+1:L2-1].mean() > .02:
                return None
        best += [(L, R, T_, T_+h) for L, R in cells]
    R = starts[-1]+h
    after = m[T:B, R+2:min(x1, R+2+h)]
    Bl = tall[-1][1]
    ring = [m[T-6:T-2, L0:R], m[Bl+2:Bl+6, L0:best[-1][1]], m[T:Bl, L0-6:L0-2]]
    if (after.size and after.mean() > .05) or max(x.mean() for x in ring) > .03:
        return None
    return [(L/W, T_/H, (R-L)/W, h/H) for L, R, T_, _ in best]


def _projection_grid(snap, col, lo, hi):
    """按与页面底色有差（>=2）的行列投影严格检出 2–9 格等尺寸正方形图片网格。"""
    c, W, H = _ink(snap)
    g_lo, g_hi = _gutter_bounds(W)
    r_in, r_out = _ring_bounds(W)
    m = c >= 2
    x0, x1 = int((col-.03)*W), int(.96*W)
    y0, y1 = int(lo*H), int(hi*H)
    if y1-y0 < 40:
        return None
    def runs(v, off, n):
        out, st = [], None
        for i, x in enumerate(v):
            if x and st is None:
                st = i
            if not x and st is not None:
                if i-st >= n:
                    out.append((st+off, i+off))
                st = None
        if st is not None and len(v)-st >= n:
            out.append((st+off, len(v)+off))
        return out
    bands = runs(m[y0:y1, x0:x1].mean(axis=1) > .2, y0, int(.10*W))
    rows_ = []
    for T, B in bands:
        cells = runs(m[T:B, x0:x1].mean(axis=0) > .5, x0, int(.10*W))
        if not cells:
            return None
        rows_.append([(L, R, T, B) for L, R in cells])
    blocks = [b for r in rows_ for b in r]
    if not 2 <= len(blocks) <= 9:
        return None
    for L, R, T, B in blocks:
        if L-r_out < 0 or R+r_out > W or T-r_out < y0 or B+r_out > y1:
            return None
        if abs((R-L)-(B-T)) > 4 or m[T:B, L:R].mean() < .8:
            return None
        if min(m[T:B, L:L+3].mean(), m[T:B, R-3:R].mean()) < .9 or min(m[T:T+3, L:R].mean(), m[B-3:B, L:R].mean()) < .6:
            return None
        ring = [m[T:B, L-r_out:L-r_in], m[T:B, R+r_in:R+r_out], m[T-r_out:T-r_in, L:R], m[B+r_in:B+r_out, L:R]]
        if max(x.mean() for x in ring) > .03:
            return None
    w0 = blocks[0][1]-blocks[0][0]
    if any(abs((b[1]-b[0])-w0) > 4 or abs((b[3]-b[2])-w0) > 4 for b in blocks):
        return None
    n0 = len(rows_[0])
    if any(len(r) != n0 for r in rows_[:-1]) or len(rows_[-1]) > n0:
        return None
    left0 = rows_[0][0][0]
    for r in rows_:
        if abs(r[0][0]-left0) > 3:
            return None
        for a, b in zip(r, r[1:]):
            g = b[0]-a[1]
            if not g_lo <= g <= g_hi or m[a[2]:a[3], a[1]+1:b[0]-1].mean() > .02:
                return None
    for a, b in zip(rows_, rows_[1:]):
        g = b[0][2]-a[0][3]
        if not g_lo <= g <= g_hi or m[a[0][3]+1:b[0][2]-1, left0:rows_[0][-1][1]].mean() > .02:
            return None
    return [(b[0]/W, b[2]/H, (b[1]-b[0])/W, (b[3]-b[2])/H) for b in blocks]


def _faint_grid_strict(snap, col, lo, hi):
    """按严格实心矩形条件逐格检出 2–9 格浅底/白底多图网格。"""
    c, W, H = _ink(snap)
    g_lo, g_hi = _gutter_bounds(W)
    r_in, r_out = _ring_bounds(W)
    gap_x_tol = 4 if W >= 900 else max(1, g_lo - 1)
    gap_y_tol = 8 if W >= 900 else max(1, g_lo - 1)
    m = c >= 2
    x0, x1 = int((col-.03)*W), int(.96*W)
    y0, y1 = int(lo*H), int(hi*H)
    if y1-y0 < 40:
        return None
    blocks, open_ = [], []
    for y in range(y0, y1):
        row = m[y, x0:x1]
        runs, s, gap, e = [], None, 0, 0
        for i, v in enumerate(row):
            if v:
                if s is None:
                    s = i
                gap, e = 0, i
            elif s is not None:
                gap += 1
                if gap > gap_x_tol:
                    if e-s+1 >= .10*W:
                        runs.append((s+x0, e+x0+1))
                    s, gap = None, 0
        if s is not None and e-s+1 >= .10*W:
            runs.append((s+x0, e+x0+1))
        still = []
        for b in open_:
            if y-b[3] > gap_y_tol:
                blocks.append(b)
            else:
                still.append(b)
        open_ = still
        # 海报里个别行有与底色同值的像素，最长段会断开；已开的格子按「本行格内 ≥80% 有差、左右外侧纯底色」续行。
        for b in open_:
            L, R = b[0], b[1]
            if m[y, L:R].mean() >= .8 and L-r_out >= 0 and R+r_out <= W and not m[y, L-r_out:L-r_in].any() and not m[y, R+r_in:R+r_out].any():
                b[3] = y+1
        for r in runs:
            b = next((b for b in open_ if abs(r[0]-b[0]) <= 3 and abs(r[1]-b[1]) <= 3), None)
            if b:
                b[3] = y+1
            elif not any(r[0] < b[1] and b[0] < r[1] for b in open_):
                open_.append([r[0], r[1], y, y+1])
    blocks += open_
    blocks = [b for b in blocks if b[3]-b[2] >= .10*W]
    # 格子顶／底几行同样可能断段：按「行内 ≥90% 有差、左右外侧纯底色」向上下补行。
    def solid_row(L, R, y):
        return (y0 <= y < y1 and m[y, L:R].mean() >= .9 and L-r_out >= 0 and R+r_out <= W
                and not m[y, L-r_out:L-r_in].any() and not m[y, R+r_in:R+r_out].any())
    for b in blocks:
        while solid_row(b[0], b[1], b[2]-1):
            b[2] -= 1
        while solid_row(b[0], b[1], b[3]):
            b[3] += 1
    if not 2 <= len(blocks) <= 9:
        return None
    for L, R, T, B in blocks:
        if L-r_out < 0 or R+r_out > W or T-r_out < y0 or B+r_out > y1:
            return None
        if m[T:B, L:R].mean() < .9:
            return None
        if min(m[T:B, L:L+3].mean(), m[T:B, R-3:R].mean(), m[T:T+3, L:R].mean(), m[B-3:B, L:R].mean()) < .9:
            return None
        ring = [m[T:B, L-r_out:L-r_in], m[T:B, R+r_in:R+r_out], m[T-r_out:T-r_in, L:R], m[B+r_in:B+r_out, L:R]]
        if max(x.mean() for x in ring) > .03:
            return None
        if not .4 <= (R-L)/(B-T) <= 2.5:
            return None
    w0, h0 = blocks[0][1]-blocks[0][0], blocks[0][3]-blocks[0][2]
    if any(abs((b[1]-b[0])-w0) > 4 or abs((b[3]-b[2])-h0) > 4 for b in blocks):
        return None
    blocks.sort(key=lambda b: (b[2], b[0]))
    rows_ = []
    for b in blocks:
        if rows_ and abs(b[2]-rows_[-1][0][2]) <= 3:
            rows_[-1].append(b)
        elif rows_ and b[2] < rows_[-1][0][3]:
            return None
        else:
            rows_.append([b])
    for r in rows_:
        r.sort(key=lambda b: b[0])
    left0 = rows_[0][0][0]
    for r in rows_:
        if abs(r[0][0]-left0) > 3:
            return None
        for a, b in zip(r, r[1:]):
            g = b[0]-a[1]
            if not g_lo <= g <= g_hi or m[a[2]:a[3], a[1]+1:b[0]-1].mean() > .02:
                return None
    for a, b in zip(rows_, rows_[1:]):
        g = b[0][2]-a[0][3]
        if not g_lo <= g <= g_hi:
            return None
    return [(b[0]/W, b[2]/H, (b[1]-b[0])/W, (b[3]-b[2])/H) for r in rows_ for b in r]


def faint_block(snap, col, lo, hi):
    """按与页面底色有差（>=2）的唯一实心矩形补测浅底/白底单张文字截图。"""
    c, W, H = _ink(snap)
    m = c >= 2
    x0, x1 = int((col-.03)*W), int(.96*W)
    y0, y1 = int(lo*H), int(hi*H)
    if y1-y0 < 40:
        return None
    runs = []
    for y in range(y0, y1):
        row = m[y, x0:x1]
        best, start, gap, s = (0, 0, 0), None, 0, None
        for i, v in enumerate(row):
            if v:
                if s is None:
                    s = i
                gap, e = 0, i
                if e-s+1 > best[0]:
                    best = (e-s+1, s, e)
            elif s is not None:
                gap += 1
                if gap > 4:
                    s, gap = None, 0
        runs.append((best[1]+x0, best[2]+x0+1) if best[0] >= .10*W else None)
    # 个别行被文字笔画里与底色同值的像素截断，左右端一致的行之间容 8 行空档；整块仍须 ≥90% 实心。
    blocks, cur = [], None
    for i, r in enumerate(runs):
        if not r:
            if cur and y0+i-cur[3] > 8:
                blocks.append(cur); cur = None
            continue
        if cur and abs(r[0]-cur[0]) <= 3 and abs(r[1]-cur[1]) <= 3 and y0+i-cur[3] <= 8:
            cur[3] = y0+i+1
        elif cur and y0+i-cur[3] <= 8:
            continue
        else:
            if cur:
                blocks.append(cur)
            cur = [r[0], r[1], y0+i, y0+i+1]
    if cur:
        blocks.append(cur)
    blocks = [b for b in blocks if b[3]-b[2] >= .10*W]
    if len(blocks) != 1:
        return None
    L, R, T, B = blocks[0]
    for _ in range(2):
        if T-1 >= y0 and m[T-1, L:R].mean() >= .75:
            T -= 1
        if B < y1 and m[B, L:R].mean() >= .75:
            B += 1
    if L-6 < 0 or R+6 > W or T-6 < y0 or B+6 > y1:
        return None
    if m[T:B, L:R].mean() < .9:
        return None
    if min(m[T:B, L:L+3].mean(), m[T:B, R-3:R].mean(), m[T:T+3, L:R].mean(), m[B-3:B, L:R].mean()) < .9:
        return None
    ring = [m[T:B, L-6:L-2], m[T:B, R+2:R+6], m[T-6:T-2, L:R], m[B+2:B+6, L:R]]
    if max(x.mean() for x in ring) > .03:
        return None
    bw, bh = R-L, B-T
    if not .4 <= bw/bh <= 2.5:
        return None
    return (L/W, T/H, bw/W, bh/H)

def play_triangle(image, box):
    """检测视频封面上带白色圆环与三角的播放图标（含抗锯齿细环分支，排除二维码中心图案）。"""
    import numpy as np, math
    a=np.asarray(image.convert("RGB")).astype(int)
    H,W=a.shape[:2]
    cx0=(box[0]+box[2]/2)*W; cy0=(box[1]+box[3]/2)*H
    size=min(box[2]*W, box[3]*H)
    if size<max(38, round(80*W/1120)):
        return False
    def L(x,y):
        xi=int(round(x)); yi=int(round(y))
        if not (0<=xi<W and 0<=yi<H):
            return 0
        return int(a[yi,xi].min())
    angs=[math.radians(t) for t in range(0,360,10)]
    for dx in range(-6,7,3):
        for dy in range(-6,7,3):
            cx,cy=cx0+dx,cy0+dy
            if sum(L(cx+size*0.02*math.cos(t), cy+size*0.02*math.sin(t))>200 for t in angs) < 8:
                continue
            for frac in np.arange(0.088,0.126,0.002):
                rr=size*frac
                ring=sum(L(cx+rr*math.cos(t), cy+rr*math.sin(t))>205 for t in angs)/len(angs)
                inner=sum(L(cx+rr*0.62*math.cos(t), cy+rr*0.62*math.sin(t))<120 for t in angs)/len(angs)
                outer=sum(L(cx+rr*1.22*math.cos(t), cy+rr*1.22*math.sin(t))>205 for t in angs)/len(angs)
                if ring>=0.7 and inner>=0.6 and outer<=0.35:
                    return True
                ring_aa=sum(max(L(cx+(rr+dr)*math.cos(t), cy+(rr+dr)*math.sin(t)) for dr in (-1,0,1))>205 for t in angs)/len(angs)
                in84=sum(L(cx+rr*0.84*math.cos(t), cy+rr*0.84*math.sin(t))>205 for t in angs)/len(angs)
                if ring_aa>=0.85 and inner>=0.6 and outer<=0.35 and in84<=0.25:
                    return True
    return False


def blue_line(views, box):
    """识别详情页脚上方的蓝色位置标签行（正文为近黑色）。"""
    for snap, off in views:
        x, y, w, h = box
        ly = y-off
        if not (BAND[0] < ly and ly+h < BAND[1]):
            continue
        a = np.asarray(snap.image.convert("RGB")).astype(np.int16)
        H, W = a.shape[:2]
        reg = a[int(ly*H):round((ly+h)*H), int(x*W):round((x+w)*W)].reshape(-1, 3)
        if len(reg) < 20:
            return False
        dark = reg[reg.sum(axis=1) <= np.percentile(reg.sum(axis=1), 10)]
        r, g, b = dark.mean(axis=0)
        return b-r >= 45 and b >= 110
    return False

def grey_line(views, box):
    """识别详情页脚上方的中性灰色短位置标签行。"""
    for snap, off in views:
        x, y, w, h = box
        ly = y-off
        if not (BAND[0] < ly and ly+h < BAND[1]):
            continue
        a = np.asarray(snap.image.convert("RGB")).astype(np.int16)
        H, W = a.shape[:2]
        reg = a[int(ly*H):round((ly+h)*H), int(x*W):round((x+w)*W)].reshape(-1, 3)
        if len(reg) < 20:
            return False
        dark = reg[reg.sum(axis=1) <= np.percentile(reg.sum(axis=1), 10)]
        r, g, b = dark.mean(axis=0)
        return min(r, g, b) >= 110 and max(r, g, b) <= 200 and abs(r-g) <= 12 and 0 <= b-r <= 20
    return False


class Detail:
    def __init__(self, row, first):
        self.row=row
        self.col,self.start=verify_detail(first,row)
        self.views=[]
        self.lines=[]
        self.tiles=[]
        self.finish=None
        self.expanded=False

    def add(self,snap,offset):
        check_overlay(snap.page["lines"])
        local_start=max(BAND[0],self.start-offset)
        end=footer(snap,self.row,self.col,local_start-.001)
        bottom=end[0] if end else BAND[1]
        if end:
            self.finish=(end[0]+offset,*end[1:])
        self.views.append((snap,offset))
        for b in snap.page["tiles"]:
            x,y,w,h=b
            if (x<self.col-.025 or x+w> .985 or y+h<=local_start+.002 or y>=bottom
                    or w<.068 or h<.037):
                continue
            # A tile cut by the viewport can be used only once a whole instance has been seen.
            if y<local_start-.003 or y+h>bottom+.002 or y<BAND[0]+.002 or y+h>BAND[1]-.002:
                continue
            if x<.22 and w<.10 and y<self.start+.005:
                continue
            video=b in snap.page.get("play_symbols",[]) or play_triangle(snap.image,b) or any(
                text_in_tile(r["box"], b) and compact(r["text"]) in VIDEO_LABELS for r in snap.page["lines"])
            t=Tile((x,y+offset,w,h),bool(video),snap,tuple(b))
            same=next((t0 for t0 in self.tiles if abs(t0.box[0]-x)<.015 and
                       abs(t0.box[1]-t.box[1])<.014 and abs(t0.box[2]-w)<.02 and abs(t0.box[3]-h)<.02),None)
            if same:
                same.video |= t.video
            else:
                self.tiles.append(t)
        # 只合并前屏的重叠观测。同一屏紧挨海报的独立文字仍须单独核实。
        previous_lines = self.lines.copy()
        for r in sorted(snap.page["lines"],key=line_center):
            x,y,w,h=r["box"]
            if not (x>=self.col-.035 and local_start-.001<=line_center(r)<bottom-.001):
                continue
            if compact(r["text"]) in DETAIL_TITLES and y<.09:
                continue
            g=(x,y+offset,w,h)
            edge=y<BAND[0]+.002 or y+h>BAND[1]-.002
            old=next((t for t in previous_lines if abs(t.box[0]-x)<.035 and
                      abs(center(t.box)[1]-center(g)[1]) < min(.013,max(.005,h*.62))),None)
            if old:
                previous_lines.remove(old)
                changed=compact(old.text)!=compact(r["text"])
                if (not edge,r["confidence"],len(r["text"])) > (not old.flagged,old.r["confidence"],len(old.text)):
                    old.r,old.box=r,g
                old.flagged = (old.flagged and edge) or changed
            else:
                self.lines.append(Text(r,g,edge))
        folds=[r for r in snap.page["lines"] if compact(r["text"]) in FOLD and
               self.col-.025<=r["box"][0]<self.col+.08 and local_start<=r["box"][1]
               and r["box"][1]+r["box"][3]<bottom and not any(text_in_tile(r["box"], b) for b in snap.page["tiles"])]
        if len(folds)>1:
            raise Uncertain("详情有多个展开入口。")
        return Hit("全文",tuple(folds[0]["box"]),folds[0]["text"]) if folds else None

    def validate_coverage(self, tiles, texts, until):
        """检查正文与页脚之间是否存在未被正文框或已识别图块覆盖的大片像素，防止漏图。"""
        for snap,off in self.views:
            a=rgb(snap.image,240)
            H,W=a.shape[:2]
            lo=max(BAND[0],self.start-off)
            hi=min(BAND[1],until-off)
            if hi<=lo:
                continue
            # 右侧滚动条可见时会把右边距压暗，整页底色被误判为内容；左边距在详情页始终是底色。
            bg=np.maximum(np.median(a[:, int(.02*W):int(.06*W)],axis=1), np.median(a[:, int(.975*W):int(.99*W)],axis=1))
            mask=(abs(a-bg[:,None]).max(axis=2)>17)
            for box in [t.box for t in tiles]+[t.box for t in texts]:
                x,y,w,h=box
                mask[max(0,int((y-off-.006)*H)):max(0,round((y-off+h+.006)*H)),
                     max(0,int((x-.009)*W)):min(W,round((x+w+.009)*W))]=False
            part=mask[round(lo*H):round(hi*H),round((self.col-.018)*W):int(.96*W)]
            bands=spans(part.mean(axis=1)>.045,3)
            if any(e-s>=max(9,.028*H) for s,e in bands):
                raise Uncertain("配文和时间之间仍有无法归属的像素，可能有漏图。")

    def _proj_grid_with(self, f, bottom, inside=False):
        """校验各屏投影网格一致且包含指定图块时，返回整组网格。"""
        gs=[]
        for snap,off in self.views:
            lo=max(BAND[0],self.start-off)+.003
            hi=min(BAND[1],bottom-off)-.003
            g=_projection_grid(snap,self.col,lo,hi) or _pitch_grid(snap,self.col,lo,hi)
            if g:
                gs.append([Tile((b[0],b[1]+off,b[2],b[3]),False,snap,b) for b in g])
        if not gs or len(gs[0])<2 or not all(len(g)==len(gs[0]) and all(abs(a.box[1]-b.box[1])<.014 and abs(a.box[0]-b.box[0])<.006
                for a,b in zip(g,gs[0])) for g in gs):
            return None
        def within(f, X0, Y0, X1, Y1):
            return X0-.006<=f[0] and f[0]+f[2]<=X1+.006 and Y0-.006<=f[1] and f[1]+f[3]<=Y1+.006
        if inside:
            ok=any(within(f, t.box[0], t.box[1], t.box[0]+t.box[2], t.box[1]+t.box[3]) for t in gs[0])
        else:
            ok=(min(t.box[0] for t in gs[0])-.006<=f[0] and f[0]+f[2]<=max(t.box[0]+t.box[2] for t in gs[0])+.006 and
                min(t.box[1] for t in gs[0])-.014<=f[1] and f[1]+f[3]<=max(t.box[1]+t.box[3] for t in gs[0])+.014)
        return gs[0] if ok else None

    def result(self):
        if self.finish is None:
            raise Uncertain("未找到可靠的发布时间或配文结束位置。")
        bottom,(day,clock),label,confidence=self.finish
        if self.row.day and self.row.date_ok and day.isoformat()!=self.row.day:
            raise Uncertain("详情日期与列表日期冲突。")
        corroborated = (self.row.day==day.isoformat() and
                        re.fullmatch(r"20\d\d年\d{1,2}月\d{1,2}日\d{1,2}:\d{2}", compact(label or "")) is not None
                        and int(re.search(r"月(\d{1,2})日", compact(label)).group(1))==day.day)
        if confidence<CONFIDENCE and not corroborated and (not self.row.date_ok or self.row.day!=day.isoformat()):
            raise Uncertain("详情日期置信度较低，列表缺少独立佐证。")
        texts=sorted([t for t in self.lines if center(t.box)[1]<bottom],key=lambda t:(round(t.box[1],3),t.box[0]))
        tiles=merge_split_tiles([t for t in self.tiles if t.box[1]<bottom], self.views)
        tiles=[t for t in tiles if not (t.local[1]+t.local[3]>.94 and any(
            u is not t and abs(u.box[0]-t.box[0])<.015 and abs(u.box[2]-t.box[2])<.02 and
            u.box[3]>t.box[3]+.02 and (abs(u.box[1]-t.box[1])<.014 or
            (u.box[1]-.006<=t.box[1] and t.box[1]+t.box[3]<=u.box[1]+u.box[3]+.006)) for u in tiles))]
        if len(tiles)>=2:
            for sn,off in self.views:
                lo=max(BAND[0],self.start-off)+.003
                hi=min(BAND[1],bottom-off)-.003
                # 只取实测主块、不向上下延伸：封面上方紧挨的正文短行不能被并进来。
                b=light_poster(sn,self.col,lo,hi,grow=False)
                if not b:
                    continue
                ab=(b[0],b[1]+off,b[2],b[3])
                inside=lambda t: (ab[0]-.004<=t.box[0] and t.box[0]+t.box[2]<=ab[0]+ab[2]+.004 and
                                  ab[1]-.004<=t.box[1] and t.box[1]+t.box[3]<=ab[1]+ab[3]+.004)
                if all(inside(t) for t in tiles) and any(
                        abs(t.box[0]-ab[0])<.006 and abs(t.box[0]+t.box[2]-ab[0]-ab[2])<.006 for t in tiles):
                    tiles=[replace(tiles[0],box=ab,local=b,snap=sn,video=any(t.video for t in tiles))]
                    break
        share_cover=bool(self.row.share) and not any(words(t.text)==words(self.row.share) for t in texts)
        if share_cover and len(tiles)==1 and not tiles[0].video:
            frames=[]
            for sn,off in self.views:
                lo=max(BAND[0],self.start-off)+.003
                hi=min(BAND[1],bottom-off)-.003
                b=faint_frame(sn,self.col,lo,hi) or light_poster(sn,self.col,lo,hi)
                if not b:
                    continue
                B_=(b[0],b[1]+off,b[2],b[3]); t=tiles[0].box
                if (B_[0]-.006<=t[0] and t[0]+t[2]<=B_[0]+B_[2]+.006 and B_[1]-.006<=t[1] and t[1]+t[3]<=B_[1]+B_[3]+.006
                        and B_[2]*B_[3]>=2*t[2]*t[3] and abs(B_[0]-self.col)<.012 and B_[2]>=.2):
                    frames.append(Tile(B_,False,sn,b))
            if frames and all(abs(f.box[0]-frames[0].box[0])<.006 and abs(f.box[1]-frames[0].box[1])<.014
                              and abs(f.box[3]-frames[0].box[3])<.014 for f in frames):
                tiles=[frames[0]]
        if (self.row.kind=="photo" or share_cover) and not tiles:
            found=[]
            for snap,off in self.views:
                lo=max(BAND[0],self.start-off)+.003
                hi=min(BAND[1],bottom-off)-.003
                b=light_poster(snap,self.col,lo,hi) or faint_block(snap,self.col,lo,hi) or faint_frame(snap,self.col,lo,hi)
                if not b and share_cover:
                    b=outlined_cover(snap,self.col,lo,hi)
                if b and not any(abs(f.box[1]-(b[1]+off))<.014 for f in found):
                    found.append(Tile((b[0],b[1]+off,b[2],b[3]),False,snap,b))
            grid_first=self._proj_grid_with(found[0].box,bottom) if len(found)==1 else None
            if not grid_first and len(found)==1:
                f=found[0].box
                for sn,off in self.views:
                    lo=max(BAND[0],self.start-off)+.003
                    hi=min(BAND[1],bottom-off)-.003
                    g=_projection_grid(sn,self.col,lo,hi)
                    if not g or len(g)>2 or any(abs(c[1]-g[0][1])>.004 for c in g):
                        continue
                    pitch=(g[1][0]-g[0][0]) if len(g)>1 else None
                    if not pitch:
                        continue
                    sx=g[0][0]-pitch; gy=g[0][1]+off
                    if (abs(f[0]-sx)<.006 and abs(f[2]-g[0][2])<.006 and gy-.006<=f[1] and f[1]+f[3]<=gy+g[0][3]+.006
                            and abs(sx-self.col)<.012):
                        cell=(sx,g[0][1],g[0][2],g[0][3])
                        grid_first=[Tile((c[0],c[1]+off,c[2],c[3]),False,sn,c) for c in [cell]+list(g)]
                        break
            if grid_first:
                tiles=grid_first
            elif len(found)==1:
                tiles=[found[0]]
            elif not found:
                grids=[]
                for snap,off in self.views:
                    lo=max(BAND[0],self.start-off)+.003
                    hi=min(BAND[1],bottom-off)-.003
                    g=faint_grid(snap,self.col,lo,hi)
                    if g:
                        grids.append([Tile((b[0],b[1]+off,b[2],b[3]),False,snap,b) for b in g])
                if grids and all(len(g)==len(grids[0]) and all(abs(a.box[1]-b.box[1])<.014 and abs(a.box[0]-b.box[0])<.006
                                 for a,b in zip(g,grids[0])) for g in grids):
                    tiles=grids[0]
        elif self.row.kind=="photo" and len(tiles)==1 and self._proj_grid_with(tiles[0].box,bottom,inside=True):
            tiles=self._proj_grid_with(tiles[0].box,bottom,inside=True)
        elif self.row.kind=="photo" and 2<=len(tiles)<=8:
            g=self._proj_grid_with(tiles[0].box,bottom,inside=True)
            if g and len(g)>len(tiles) and all(any(
                    c.box[0]-.006<=t.box[0] and t.box[0]+t.box[2]<=c.box[0]+c.box[2]+.006 and
                    c.box[1]-.006<=t.box[1] and t.box[1]+t.box[3]<=c.box[1]+c.box[3]+.006 for c in g) for t in tiles):
                tiles=g
            elif not g:
                for sn,off in self.views:
                    lo=max(BAND[0],self.start-off)+.003
                    hi=min(BAND[1],bottom-off)-.003
                    b=light_poster(sn,self.col,lo,hi)
                    if not b:
                        continue
                    B_=(b[0],b[1]+off,b[2],b[3])
                    if all(B_[0]-.006<=t.box[0] and t.box[0]+t.box[2]<=B_[0]+B_[2]+.006 and
                           B_[1]-.006<=t.box[1] and t.box[1]+t.box[3]<=B_[1]+B_[3]+.006 for t in tiles):
                        tiles=[Tile(B_,False,sn,b)]
                        break
        elif (self.row.kind=="photo" or share_cover) and len(tiles)==1:
            t0=tiles[0]
            for sn,off in self.views:
                lo=max(BAND[0],self.start-off)+.003
                hi=min(BAND[1],bottom-off)-.003
                local=(t0.box[0],t0.box[1]-off,t0.box[2],t0.box[3])
                if not (lo<=local[1] and local[1]+local[3]<=hi):
                    continue
                b=extend_tile(sn,local,self.col,lo,hi)
                if not b:
                    f=faint_frame(sn,self.col,lo,hi)
                    if (f and abs(f[0]-local[0])<.006 and abs(f[0]+f[2]-local[0]-local[2])<.006
                            and (abs(f[1]-local[1])<.006 or abs(f[1]+f[3]-local[1]-local[3])<.006)
                            and f[1]-.004<=local[1] and local[1]+local[3]<=f[1]+f[3]+.004 and f[3]>local[3]+.02):
                        b=f
                if b:
                    tiles=[replace(t0,box=(b[0],b[1]+off,b[2],b[3]),local=b,snap=sn,
                                   video=t0.video or play_triangle(sn.image,b))]
                    break
        if self.row.kind=="photo" and tiles and len({id(t.snap) for t in tiles})==1:
            t0=tiles[0]
            off=next((o for sn,o in self.views if sn is t0.snap),None)
            if off is not None:
                lo=max(BAND[0],self.start-off)+.003
                hi=min(BAND[1],bottom-off)-.003
                if len(tiles)==1:
                    b=square_fix(t0.snap,t0.local,lo,hi)
                    if b:
                        tiles=[replace(t0,box=(b[0],b[1]+off,b[2],b[3]),local=b)]
                for b in grid_neighbors(t0.snap,[t.local for t in tiles],self.col,lo,hi):
                    tiles.append(Tile((b[0],b[1]+off,b[2],b[3]),False,t0.snap,b))
                if len(tiles)>=2:
                    fixed=[]
                    for t in tiles:
                        b=square_fix(t0.snap,t.local,lo,hi)
                        fixed.append(replace(t,box=(b[0],b[1]+off,b[2],b[3]),local=b) if b else t)
                    tiles=fixed
        cols={}
        for t in tiles:
            k=next((k for k in cols if abs(k-t.box[0])<.006 and abs(cols[k][0].box[2]-t.box[2])<.006),t.box[0])
            cols.setdefault(k,[]).append(t)
        if self.row.kind=="photo" and 2<=len(cols)<=3 and len(tiles)<=9 and not any(t.video for t in tiles):
            spans=[(min(t.box[1] for t in g),max(t.box[1]+t.box[3] for t in g),g[0]) for g in cols.values()]
            for sn,off in self.views:
                lo=max(BAND[0],self.start-off)+.003
                hi=min(BAND[1],bottom-off)-.003
                locs=[(g.box[0],a-off,g.box[2],b-a) for a,b,g in spans]
                if not all(lo<=l[1] and l[1]+l[3]<=hi for l in locs):
                    continue
                b=tall_row(sn,locs,lo,hi)
                if b:
                    tiles=[Tile((x,y+off,w,h),False,sn,(x,y,w,h)) for x,y,w,h in b]
                    break
        if self.row.kind=="photo" and len(tiles)==2 and not any(t.video for t in tiles):
            for i,t in enumerate(tiles):
                o=tiles[1-i]
                if t.box[0] < self.col+.02:
                    continue
                for sn,off in self.views:
                    lo=max(BAND[0],self.start-off)+.003
                    hi=min(BAND[1],bottom-off,max(t.box[1]+t.box[3],o.box[1]+o.box[3])-off+.03)-.003
                    f=faint_frame(sn,self.col,lo,hi)
                    if not f:
                        continue
                    F=(f[0],f[1]+off,f[2],f[3])
                    if (abs(F[0]-self.col)<.012 and abs(F[1]-t.box[1])<.006 and abs(F[1]-o.box[1])<.006
                            and F[1]+F[3]>=t.box[1]+t.box[3]-.004 and abs(F[3]-o.box[3])<.006
                            and F[0]-.004<=t.box[0] and t.box[0]+t.box[2]<=F[0]+F[2]+.004 and F[2]>t.box[2]+.03
                            and o.box[0]>=F[0]+F[2]+.004):
                        tiles[i]=Tile(F,False,sn,f)
                        break
                if tiles[i].box[0] < self.col+.02:
                    break
        note=""
        if self.row.share:
            # Find the nested share title again; discard only the card that contains it.
            labels=[t for t in texts if words(t.text)==words(self.row.share)]
            if not labels:
                sw=words(self.row.share)
                pre=[t for t in texts if (lambda a,b: len(a)>=12 and len(b)-len(a)<=6 and b.startswith(a))(*sorted((words(t.text),sw),key=len))]
                if len(pre)==1:
                    labels=pre
            if not labels:
                got=reocr_share_title(self.views,self.col,texts,bottom,self.row.share)
                if got:
                    texts=sorted(texts+[got],key=lambda t:(round(t.box[1],3),t.box[0]))
                    labels=[got]
            outside=[t for t in texts if not (text_in_tile(t.box, tiles[0].box) or text_mostly_in_tile(t.box, tiles[0].box))] if tiles else texts
            if not labels and len(tiles)==1 and all(center(t.box)[1] < tiles[0].box[1] for t in outside):
                tiles=[replace(tiles[0], video=True)]
                note="视频号分享「"+self.row.share+"」，保存封面。"
            elif len(labels)!=1:
                raise Uncertain("详情分享卡与列表中的分享标题未能对应。")
            else:
                l=labels[0]
                icon=[t for t in tiles if t.box[0]<l.box[0] and t.box[1]-.01<=center(l.box)[1]<=t.box[1]+t.box[3]+.01]
                card_top=None
                stacked=[t for t in tiles if not icon and abs(t.box[0]-self.col)<.012 and
                         t.box[0]<=l.box[0]<t.box[0]+t.box[2] and 0<=l.box[1]-(t.box[1]+t.box[3])<=.03]
                if len(stacked)==1:
                    card_top=stacked[0].box[1]
                if not icon and card_top is None:
                    lb=l.box
                    for t in sorted(texts,key=lambda t:t.box[0]):
                        if (t is not l and abs(center(t.box)[1]-center(lb)[1])<.008 and abs(t.box[3]-lb[3])<.008
                                and 0<=t.box[0]-(lb[0]+lb[2])<.04):
                            lb=(lb[0],min(lb[1],t.box[1]),t.box[0]+t.box[2]-lb[0],max(lb[1]+lb[3],t.box[1]+t.box[3])-min(lb[1],t.box[1]))
                    for snap,off in self.views:
                        local=(lb[0],lb[1]-off,lb[2],lb[3])
                        if BAND[0]+.01<local[1] and local[1]+local[3]<BAND[1]-.01:
                            ct=share_card_top(snap,self.col,local)
                            if ct is not None:
                                card_top=ct+off
                                break
                if card_top is not None:
                    bottom=card_top
                elif len(icon)!=1:
                    raise Uncertain("分享卡封面或配文边界不明确。")
                else:
                    bottom=min(icon[0].box[1],l.box[1])
                tiles=[t for t in tiles if t.box[1]<bottom-.006]
                texts=[t for t in texts if center(t.box)[1]<bottom-.002]
                note="附分享卡「"+self.row.share+"」，仅归档配文。"
        tiles.sort(key=lambda t:(round(t.box[1]/.018),t.box[0]))
        # 单媒体仍支持仅带时长的封面。等大多图网格中的印刷时刻不单独构成播放证据。
        if len(tiles) == 1 and any(text_in_tile(t.box, tiles[0].box) and DURATION.fullmatch(compact(t.text))
                                   for t in texts):
            tiles = [replace(tiles[0], video=True)]
        body=[t for t in texts if not any(text_in_tile(t.box, i.box) or text_mostly_in_tile(t.box, i.box) or edge_clipped_text(t.box, i.box, self.views)
                                      or edge_clipped_text(t.box, i.box, self.views, [j.box for j in tiles])
                                      or straddle_text(t.box, i.box, [j.box for j in tiles], self.views) for i in tiles)
                                      and not span_tiles(t.box, [j.box for j in tiles], self.views)]
        body=[t for t in body if not ghost_fragment(t, body)]
        if tiles:
            gx0=min(i.box[0] for i in tiles); gx1=max(i.box[0]+i.box[2] for i in tiles)
            gy0=min(i.box[1] for i in tiles); gy1=max(i.box[1]+i.box[3] for i in tiles)
            body=[t for t in body if not (t.box[3]<.005 and not any(ch.isalnum() for ch in t.text)
                  and gx0<=center(t.box)[0]<=gx1 and gy0<=center(t.box)[1]<=gy1)]
        labels=[t for t in body if compact(t.text)=="收起"]
        if any(compact(t.text) in FOLD for t in body):
            raise Uncertain("仍有未展开的配文。")
        body=[t for t in body if t not in labels]
        places=[]
        if body:
            last=max(body,key=lambda t:t.box[1])
            if (bottom-(last.box[1]+last.box[3])<.03 and last.box[1]>max((t.box[1]+t.box[3] for t in tiles),default=0)
                    and last.box[3]<.03 and not compact(last.text).startswith("提到了") and (blue_line(self.views,last.box) or
                    (len(compact(last.text))<=20 and grey_line(self.views,last.box)))):
                places=[last]
                body=[t for t in body if t is not last]
                note=(note+" " if note else "")+"位置："+last.text
                labels=labels+places
        lim=min([t.box[1] for t in places],default=bottom)
        mention=[t for t in body if compact(t.text).startswith("提到了") and lim-(t.box[1]+t.box[3])<.04
                 and t.box[1]>max((i.box[1]+i.box[3] for i in tiles),default=0)]
        if CFG.self_album and len(mention)==1:
            m0=mention[0]
            seg=sorted([t for t in body if abs(center(t.box)[1]-center(m0.box)[1])<.008 and t.box[0]>=m0.box[0]],key=lambda t:t.box[0])
            body=[t for t in body if t not in seg]
            note=(note+" " if note else "")+" ".join(t.text for t in seg)
            labels=labels+seg
        if any(compact(t.text) in ACTIONS for t in body):
            raise Uncertain("正文区混入了操作按钮。")
        if any(t.box[1] < min((b.box[1] for b in body),default=0) and
               t.box[1]+t.box[3] < bottom for t in tiles) and body:
            raise Uncertain("配图与正文的上下关系不明确。")
        if tiles and body and max(t.box[1]+t.box[3] for t in body)>min(t.box[1] for t in tiles)+.002:
            raise Uncertain("图片附近含未归属的文字或链接卡片。")
        raw="".join(t.text for t in body)
        if self.row.preview and not prefix_matches(raw,self.row.preview):
            pseudo=[{"text": t.text} for t in body]
            if not skipped_middle_line(self.row, pseudo, []) and not trailing_emoji_mismatch(self.row.preview, [raw]):
                raise Uncertain("拼接后的正文与列表开头不符。")
        def one_short_line():
            if len(body)!=1 or body[0].box[0]+body[0].box[2]>=.90 or not self.row.preview:
                return False
            pv=re.sub(r"[.。…⋯\s]+$","",re.sub(r"\s","",self.row.preview))
            rw=re.sub(r"[.。…⋯\s]+$","",re.sub(r"\s","",raw))
            return len(pv)>=8 and rw==pv
        if ELLIPSIS.search(raw.rstrip()) and not (self.expanded or labels or author_ellipsis(raw,self.row.preview) or one_short_line()):
            raise Uncertain("详情正文仍以省略号结束，未能核实全文。")
        if self.row.kind=="photo" and not tiles:
            raise Uncertain("列表有媒体，详情未能确认图片范围。")
        if self.row.kind=="card" and tiles and not note.startswith("视频号分享"):
            raise Uncertain("文字卡包含不明媒体或链接，暂停核对。")
        if not (tiles or body):
            raise Uncertain("详情未辨出正文或图片。")
        self.validate_coverage(tiles,body+labels,bottom)
        if len(tiles)>1:
            def _inside(a,b):
                return (a is not b and b.box[0]-.006<=a.box[0] and a.box[0]+a.box[2]<=b.box[0]+b.box[2]+.006 and
                        b.box[1]-.006<=a.box[1] and a.box[1]+a.box[3]<=b.box[1]+b.box[3]+.006 and a.box[2]*a.box[3]<.8*b.box[2]*b.box[3])
            tiles=[t for t in tiles if not any(_inside(t,u) for u in tiles)]
        if len(tiles)>9 or (any(t.video for t in tiles) and len(tiles)!=1):
            raise Uncertain("媒体数量或视频封面版式异常。")
        if tiles:
            first=tiles[0].box
            # A multi-photo grid has equal square cells, regular gutters, filled rows.
            W,H=self.views[0][0].image.size
            groups=[]
            for t in sorted(tiles,key=lambda s:s.box[1]):
                x,y,w,h=t.box
                if w<.105 or h*H/W<.10:
                    raise Uncertain("疑似头像或小控件。")
                if len(tiles)>1 and (abs(w-first[2])>.023 or abs(w-h*H/W)>.03):
                    raise Uncertain("缩略图尺寸不符合相册网格。")
                if not groups or y-groups[-1][0].box[1]>.018:
                    groups.append([])
                groups[-1].append(t)
            groups=[sorted(g,key=lambda t:t.box[0]) for g in groups]
            if len(groups)>3 or any(len(g)>3 for g in groups):
                raise Uncertain("图片网格超出三行三列。")
            for j,g in enumerate(groups):
                if j and (len(g)>len(groups[0]) or abs(g[0].box[0]-groups[0][0].box[0])>.018
                          or not -.004<=g[0].box[1]-sum(groups[j-1][0].box[1::2])<=.05):
                    raise Uncertain("图片网格不连续。")
                if j<len(groups)-1 and len(g)!=len(groups[0]):
                    raise Uncertain("图片网格中间有空位。")
                if any(not -.004<=b.box[0]-a.box[0]-a.box[2]<=.05 for a,b in zip(g,g[1:])):
                    raise Uncertain("图片之间存在无法核实的空位。")
            tiles=[t for g in groups for t in g]
        return dict(date=day.isoformat(),time=clock,time_uncertain=bool(clock and confidence<CONFIDENCE),
                    time_label=label,body=caption_text(body, self.views[0][0].image),note=note),tiles


def stitch_long(frames, thumb=None):
    """将查看器内多次向下滚动截取的超长图按逐像素对齐拼成完整大图，并与缩略图中心块核对。"""
    from deep_layout import displacement, spans
    arrs=[np.asarray(f.convert("RGB")).astype(np.int16) for f in frames]
    H,W=arrs[0].shape[:2]
    if any(a.shape!=arrs[0].shape for a in arrs):
        raise Uncertain("长图拼接：截图尺寸不一致。")
    lo,hi=int(.07*H),int(.92*H)
    a0=arrs[0]
    bg=np.median(np.vstack([a0[lo:hi,2:6].reshape(-1,3),a0[lo:hi,-6:-2].reshape(-1,3)]),axis=0)
    if np.ptp(bg)>18:
        raise Uncertain("长图拼接：查看器底色不明确。")
    def fg(a,y0,y1):
        return np.abs(a[y0:y1]-bg).max(axis=2)>17
    cols=[p for p in spans(fg(a0,lo,hi).mean(axis=0)>.5,3) if p[0]<W*.47 and p[1]>W*.53]
    if len(cols)!=1:
        raise Uncertain("长图拼接：图片左右边界不明确。")
    L,R=cols[0]
    if R-L<.4*W:
        raise Uncertain("长图拼接：图片过窄。")
    rows=fg(a0,0,hi)[:,L:R].mean(axis=1)>.5
    top=lo
    while top>0 and rows[top-1]:
        top-=1
    if top<=int(.02*H) or rows[max(0,top-6):top].any():
        raise Uncertain("长图拼接：第一张截图里看不到图片顶边。")
    parts=[arrs[0][top:hi,L:R]]
    for a,b,fa,fb in zip(arrs,arrs[1:],frames,frames[1:]):
        d=displacement(fa,fb,band=(.07,.92))
        if d<=0:
            raise Uncertain("长图拼接：相邻两张没有向下滚动。")
        d0=round(d*H)
        cost=[]
        for dp in range(max(1,d0-12),d0+13):
            if hi-dp-lo<50:
                continue
            cost.append((float(np.abs(a[lo+dp:hi,L:R]-b[lo:hi-dp,L:R]).mean()),dp))
        cost.sort()
        if not cost or cost[0][0]>=4 or any(c<cost[0][0]+1 and abs(k-cost[0][1])>2 for c,k in cost[1:]):
            raise Uncertain("长图拼接：相邻两张无法逐像素对齐。")
        dp=cost[0][1]
        parts.append(b[hi-dp:hi,L:R])
    last=arrs[-1]
    below=fg(last,hi,H)[:,L:R].mean(axis=1)>.5
    tail=0
    # 最后一张条带底下仍是图片、且紧接着是灰底时，把图片底部剩余几行补上。
    if below.size and below[0]:
        gaps=np.flatnonzero(~below)
        if gaps.size and gaps[0]<int(.06*H):
            tail=int(gaps[0])
    if tail:
        parts.append(last[hi:hi+tail,L:R])
    else:
        # 图片在条带内结束：从下往上去掉灰底行。
        img=np.vstack(parts)
        rr=(np.abs(img-bg).max(axis=2)>17).mean(axis=1)>.5
        nz=np.flatnonzero(rr)
        parts=[img[:nz[-1]+1]] if nz.size else [img]
    out=Image.fromarray(np.clip(np.vstack(parts),0,255).astype(np.uint8))
    if thumb is not None:
        if not (center_crop_error(thumb,out)<=12 or center_crop_corr(thumb,out)>=.95):
            raise Uncertain("长图拼接：拼出的整图与缩略图不对应。")
    return out

def center_crop_error(thumb, photo):
    """当详情缩略图是原图中央裁切块时，在原图内多尺度搜索匹配误差。"""
    F = np.asarray(photo.convert("RGB").resize((120, max(1, round(120 * photo.height / photo.width)))), dtype=float)
    FH, FW = F.shape[:2]
    best = 999.
    for scale in np.arange(.40, .96, .0125):
        w = int(round(FW * scale))
        h = int(round(w * thumb.height / thumb.width))
        if w < 16 or h < 16 or h > FH:
            continue
        T = np.asarray(thumb.convert("RGB").resize((w, h), Image.Resampling.BOX), dtype=float)
        if np.std(T, axis=(0, 1)).max() < 8:
            return 999.
        step = 1
        for dy in range(0, FH - h + 1, step):
            for dx in range(0, FW - w + 1, step):
                best = min(best, float(np.abs(F[dy:dy + h, dx:dx + w] - T).mean()))
    return best


def center_crop_corr(thumb, photo):
    """对低清缩略图（如长截图二维码）改用轻微模糊后的归一化相关系数与大图核对。"""
    from PIL import ImageFilter
    g = lambda im: im.convert("L").filter(ImageFilter.GaussianBlur(1.2))
    F = np.asarray(g(photo.resize((120, max(1, round(120 * photo.height / photo.width))))), dtype=float)
    FH, FW = F.shape
    best = -1.
    for scale in np.arange(.40, 1.001, .0125):
        w = int(round(FW * scale))
        h = int(round(w * thumb.height / thumb.width))
        if w < 16 or h < 16 or h > FH:
            continue
        T = np.asarray(g(thumb.resize((w, h), Image.Resampling.BOX)), dtype=float)
        if T.std() < 8:
            return -1.
        T = (T - T.mean()) / T.std()
        for dy in range(0, FH - h + 1):
            for dx in range(0, FW - w + 1):
                P = F[dy:dy + h, dx:dx + w]
                sd = P.std()
                if sd < 1:
                    continue
                best = max(best, float(((P - P.mean()) / sd * T).mean()))
    return best


def photo_error(thumb,photo):
    # Thumbnails may be centre-cropped by WeChat. Match spatial colour and texture,
    # not just a mean colour or a dark viewer background.
    small=lambda im: np.asarray(im.convert("RGB").resize((16,16),Image.Resampling.BOX),dtype=float)
    a=small(thumb)
    if np.std(a,axis=(0,1)).max()<8:
        return 999.
    candidates=[photo,ImageOps.fit(photo,thumb.size,method=Image.Resampling.BILINEAR)]
    return min(float(np.mean(abs(a-small(p)))) for p in candidates)


def overlay_viewer(snap):
    """判断当前是否为微信 4.x 压暗叠加式大图查看器。"""
    a=rgb(snap.image,320)
    H,W=a.shape[:2]
    edges=[a[int(.10*H):int(.90*H), int(.975*W):int(.995*W)], a[int(.10*H):int(.90*H), int(.005*W):int(.025*W)]]
    meds=[np.median(e.reshape(-1,3),axis=0) for e in edges]
    return all(195<=m.mean()<=236 and m.max()-m.min()<10 for m in meds)


def loading_rows(snap):
    """检测压暗叠加式大图查看器中 OCR 识别到的「正在加载 / 加载中」字样。"""
    if not overlay_viewer(snap):
        return []
    return [r for r in snap.page["lines"] if compact(r["text"]) in {"加载中","正在加载"}]


def viewer_crop(snap,thumb,static_loading=()):
    rows=snap.page["lines"]
    overlay=overlay_viewer(snap)
    if overlay:
        # 压暗的详情文字会被 OCR 读到，不能据此判断仍在详情页，也不参与署名核对。
        rows=[r for r in rows if compact(r["text"]) in {"加载中","正在加载","查看原图","重新加载","播放视频","下载原图"}]
        if static_loading:
            rows=[r for r in rows if not any(abs(r["box"][0]-b[0])<.01 and abs(r["box"][1]-b[1])<.01 for b in static_loading)]
    check_overlay(rows)
    if header(rows) or snap.window["title"] in DETAIL_TITLES or any(compact(r["text"]) in {
            "加载中","正在加载","查看原图","重新加载","播放视频","下载原图"} for r in rows):
        raise Uncertain("大图仍在加载或仍是详情页面。")
    names = authors(rows) + [r for r in rows if owner_page([r])[0]]
    im=snap.image
    a=rgb(im,320)
    H,W=a.shape[:2]
    # A title or toolbar is excluded only when the chrome is visible. A dark photo
    # with no separable edge is kept in full if it matches the clicked thumbnail.
    cuts={0}
    if overlay:
        cuts.add(round(.06*H))
    if snap.window["title"] in VIEWER_TITLES:
        cuts.update([min(H//10,round(28*W/snap.window["bounds"][2])),
                     min(H//10,round(45*W/snap.window["bounds"][2]))])
    for r in rows:
        if compact(r["text"]) in VIEWER_TITLES and line_center(r)<.09:
            cuts.add(round((r["box"][1]+r["box"][3]+.012)*H))
    boxes=set()
    framed=set()
    for top in sorted(cuts):
        b=a[top:]
        bg=np.median(np.vstack([b[:,1:4].reshape(-1,3),b[:,-4:-1].reshape(-1,3),
                                b[-3:].reshape(-1,3)]),axis=0)
        mask=abs(b-bg).max(axis=2)>17
        ys=spans(mask.mean(axis=1)>.042,3)
        xs=spans(mask.mean(axis=0)>.042,3)
        central=lambda q,n: [p for p in q if p[0]<n*.53 and p[1]>n*.47]
        cy,cx=central(ys,len(b)),central(xs,W)
        if cx and cy and (max(bg)-min(bg)<18):
            l,r=cx[0]; t,e=cy[0]
            if (r-l)*(e-t)>.10*W*H:
                box=(l/W,(t+top)/H,(r-l)/W,(e-t)/H)
                boxes.add(box)
                if (l>2 and r<W-2) or (t>2 and e<len(b)-2):
                    framed.add(box)
        boxes.add((0.,top/H,1.,1-top/H))
    options=[]
    for box in boxes:
        crop=im.crop(pxbox(im,box))
        if max(box[2:])<.55 or crop.width*crop.height<=thumb.width*thumb.height*1.05:
            continue
        score=photo_error(thumb,crop)
        # Prefer a verified tighter crop when flat margins have no visual information.
        options.append((score,box[2]*box[3],box))
    if options and min(options)[0]>29:
        # 缩略图是原图中央一块时，整图比对不上；改为在候选图里找这块。
        partial=[]
        for box in boxes:
            crop=im.crop(pxbox(im,box))
            if max(box[2:])<.55 or crop.width*crop.height<=thumb.width*thumb.height*1.05:
                continue
            partial.append((center_crop_error(thumb,crop),box[2]*box[3],box))
        if partial and min(partial)[0]<=12:
            options=partial
            threshold=12
        elif partial and min(partial)[0]<=30:
            corr=[]
            for box in boxes:
                crop=im.crop(pxbox(im,box))
                if max(box[2:])<.55 or crop.width*crop.height<=thumb.width*thumb.height*1.05:
                    continue
                corr.append((-center_crop_corr(thumb,crop),box[2]*box[3],box))
            if corr and -min(corr)[0]>=.95:
                options=[(0.,a,b) for _,a,b in [min(corr)]]
            threshold=29
        else:
            threshold=29
    else:
        threshold=29
    if not options or min(options)[0]>threshold:
        raise Uncertain("查看器中的图像无法与点击的缩略图对应。")
    _,_,box=min(options)
    # 姓名也可能印在海报上。须匹配缩略图、核实查看器标题或相片边界，
    # 且姓名整行都归入最终裁出的图片；图外的作者栏仍触发暂停。
    if names and not overlay and ((snap.window["title"] not in VIEWER_TITLES and box not in framed)
                  or any(not text_in_tile(r["box"], box) for r in names)):
        raise Uncertain("查看器中的署名与页面作者栏无法区分。")
    return im.crop(pxbox(im,box))


def outlined_cover(snap, col, lo, hi):
    """针对浅灰描边白底竖版视频号封面，按贯穿左右实线外框补测封面区域。"""
    c, W, H = _ink(snap)
    m = c >= 2
    y0, y1 = int(lo*H), int(hi*H)
    def runs(x, w=4):
        colv = m[y0:y1, x:x+w].any(axis=1)
        out=[]; s=None; gap=0; e=None
        for i, v in enumerate(colv):
            if v:
                if s is None:
                    s = i
                e = i; gap = 0
            elif s is not None:
                gap += 1
                if gap > 8:
                    out.append((y0+s, y0+e+1)); s = None
        if s is not None:
            out.append((y0+s, y0+e+1))
        return [r for r in out if r[1]-r[0] >= .12*H]
    left = None
    for x in range(int((col-.02)*W), int((col+.05)*W)):
        rs = [r for r in runs(x) if m[r[0]:r[1], x:x+3].mean() >= .9]
        if rs:
            left = (x, max(rs, key=lambda r: r[1]-r[0]))
            break
    if not left:
        return None
    L, (T, B) = left
    while L < W-1 and m[T:B, L].mean() < .8:
        L += 1
    right = None
    for x in range(L+int(.2*W), int(.96*W)-6):
        if m[T:B, x:x+3].mean() >= .9 and abs(x-(L)) > 0:
            # vertical extent of this right border must match
            rs = runs(x, 3)
            if any(abs(a-T) <= .006*H and abs(b-B) <= .006*H for a, b in rs) and (m[T:B, x+4:x+8].mean() <= .03):
                right = x
    if right is None:
        return None
    R = right+3
    while R > right and m[T:B, R-1].mean() < .8:
        R -= 1
    if R-L < .2*W or B-T < .12*H:
        return None
    if m[T:B, L:L+3].mean() < .9 or m[T:B, R-3:R].mean() < .9:
        return None
    if L-6 < 0 or R+6 > W:
        return None
    if m[T:B, L-6:L-2].mean() > .03 or m[T:B, R+2:R+6].mean() > .03:
        return None
    for r in snap.page["lines"]:
        bx, by, bw_, bh_ = r["box"]
        X0, X1, Y0, Y1 = bx*W, (bx+bw_)*W, by*H, (by+bh_)*H
        inside = L-.015*W <= X0 and X1 <= R+.015*W and T-.015*W <= Y0 and Y1 <= B+.015*W
        apart = X1 <= L or X0 >= R or Y1 <= T or Y0 >= B
        if not (inside or apart):
            return None
    return (L/W, T/H, (R-L)/W, (B-T)/H)


def faint_frame(snap, col, lo, hi):
    """从配文列附近连续竖直左边框出发，补测大片白底单张长海报或文字截图外框。"""
    c, W, H = _ink(snap)
    m = c >= 2
    x0, x1 = int((col-.03)*W), int(.96*W)
    y0, y1 = int(lo*H), int(hi*H)
    if y1-y0 < 40:
        return None
    best = None
    for x in range(x0+6, min(x0+int(.06*W), x1)):
        colv = m[y0:y1, x:x+4].any(axis=1)
        # 最长连续段（容 3 行断口）
        s, e, gap, run = None, None, 0, (0, 0, 0)
        for i, v in enumerate(colv):
            if v:
                if s is None:
                    s = i
                e, gap = i, 0
                if e-s+1 > run[0]:
                    run = (e-s+1, s, e)
            elif s is not None:
                gap += 1
                if gap > 8:
                    s, gap = None, 0
        if run[0] >= .10*W and colv[run[1]:run[2]+1].mean() >= .97 and not m[y0+run[1]:y0+run[2]+1, x-6:x-2].any():
            if best is None or run[0] > best[2]-best[1]:
                best = (x, y0+run[1], y0+run[2]+1)
    if not best:
        return None
    L, T, B = best
    # 4 列取任一时，候选列可能落在图边外 1–3 列，左移到真正着色的首列。
    while L < best[0]+4 and m[T:B, L].mean() < .5:
        L += 1
    R = None
    for x in range(L+int(.10*W), x1-6):
        if m[T:B, x].mean() >= .5 and (m[T:B, x+1:x+7].mean(axis=0) <= .02).all():
            R = x+1
            break
    if R is None:
        return None
    if L-6 < 0 or R+6 > W or T-6 < y0 or B+6 > y1:
        return None
    if m[T:B, L:R].mean() < .9:
        return None
    bottom_band = m[B-3:B, L:R]
    def band(a, bottom=False):
        r = a.mean(axis=1) if a.shape[0] == 3 else a.mean(axis=0)
        lim = .15 if bottom else .05
        if (r < lim).sum() == 1 and (r[r >= lim] >= .85).all():
            return float(r[r >= lim].mean())
        return float(a.mean())
    edges = sorted([band(m[T:B, L:L+3]), band(m[T:B, R-3:R]), band(m[T:T+3, L:R]), band(bottom_band, True)])
    if edges[0] < .75 or edges[1] < .85:
        return None
    ring = [m[T:B, L-6:L-2], m[T:B, R+2:R+6], m[T-6:T-2, L:R], m[B+2:B+6, L:R]]
    if max(x.mean() for x in ring) > .03:
        return None
    for r in snap.page["lines"]:
        bx, by, bw_, bh_ = r["box"]
        X0, X1, Y0, Y1 = bx*W, (bx+bw_)*W, by*H, (by+bh_)*H
        # 图内被图边裁切的文字，OCR 框会比图边多出十几像素，四边都容 1.5% 宽度。
        inside = L-.015*W <= X0 and X1 <= R+.015*W and T-.015*W <= Y0 and Y1 <= B+.015*W
        apart = X1 <= L or X0 >= R or Y1 <= T or Y0 >= B
        if not (inside or apart):
            return None
    bw, bh = R-L, B-T
    if not .4 <= bw/bh <= 2.5:
        return None
    return (L/W, T/H, bw/W, bh/H)

