#!/usr/bin/env python3
"""社媒对标数据 -> XLSX 导出（纯 Python 标准库，零第三方依赖）。

把抓取并归一化后的 rows.json 导出成带「数据明细 + 汇总」两个 sheet 的 .xlsx。

用法：
  python3 scripts/build_workbook.py \
    --input  /path/to/rows.json \
    --output /path/to/账号名.xlsx \
    --title  "账号名"
"""

import argparse
import csv
import json
import re
import sys
import zipfile
from pathlib import Path


def _num(value):
    """把 '1,234' / '1.2万' / '3万+' 等计数转成数字；无法转则返回 0。"""
    if isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        return value
    text = str(value if value is not None else "").strip().replace(",", "")
    if not text:
        return 0
    match = re.match(r"^([\d.]+)\s*[万wW]\+?$", text)
    if match:
        return int(round(float(match.group(1)) * 10_000))
    match = re.match(r"^([\d.]+)\s*亿\+?$", text)
    if match:
        return int(round(float(match.group(1)) * 100_000_000))
    cleaned = re.sub(r"[^\d.\-]", "", text)
    if cleaned in ("", "-", ".", "-."):
        return 0
    try:
        num = float(cleaned)
        return int(num) if num.is_integer() else num
    except ValueError:
        return 0


def _first(row, *keys):
    for key in keys:
        val = row.get(key)
        if val not in (None, ""):
            return val
    return ""


def _tags(row):
    tags = row.get("tags", "")
    if isinstance(tags, list):
        return ", ".join(str(x) for x in tags)
    return tags or ""


COLUMNS = [
    ("序号", lambda r, i: r.get("index", i + 1), True),
    ("平台", lambda r, i: r.get("platform", ""), False),
    ("发布日期", lambda r, i: r.get("publishDate", ""), False),
    ("标题", lambda r, i: r.get("title", ""), False),
    ("视频链接", lambda r, i: _first(r, "videoUrl", "url"), False),
    ("点赞", lambda r, i: _num(_first(r, "likeCount", "likedCount", "likes")), True),
    ("收藏", lambda r, i: _num(_first(r, "favoriteCount", "collectedCount", "favorites")), True),
    ("评论", lambda r, i: _num(_first(r, "commentCount", "comments")), True),
    ("分享", lambda r, i: _num(_first(r, "shareCount", "shares")), True),
    ("时长秒", lambda r, i: _num(_first(r, "durationSec", "duration")), True),
    ("Tags", lambda r, i: _tags(r), False),
    ("描述", lambda r, i: _first(r, "description", "desc"), False),
    ("笔记/视频ID", lambda r, i: _first(r, "postId", "noteId", "videoId", "id"), False),
    ("来源主页链接", lambda r, i: _first(r, "sourceProfileUrl", "profileLink", "profileUrl"), False),
    ("错误", lambda r, i: r.get("error", ""), False),
]


def build_detail(rows):
    matrix = [[(col[0], "h") for col in COLUMNS]]
    for idx, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        cells = []
        for _name, getter, is_num in COLUMNS:
            val = getter(row, idx)
            if is_num:
                cells.append((val if isinstance(val, (int, float)) else _num(val), "n"))
            else:
                cells.append(("" if val in (None, "") else str(val), "s"))
        matrix.append(cells)
    return matrix


def build_summary(rows):
    dicts = [r for r in rows if isinstance(r, dict)]
    dates = sorted(
        str(r.get("publishDate", "")).strip()
        for r in dicts
        if str(r.get("publishDate", "")).strip()
    )

    def col_sum(*keys):
        return sum(_num(_first(r, *keys)) for r in dicts)

    return [
        [("指标", "h"), ("值", "h")],
        [("作品数量", "s"), (len(dicts), "n")],
        [("最早发布日期", "s"), (dates[0] if dates else "", "s")],
        [("最新发布日期", "s"), (dates[-1] if dates else "", "s")],
        [("总点赞", "s"), (col_sum("likeCount", "likedCount", "likes"), "n")],
        [("总收藏", "s"), (col_sum("favoriteCount", "collectedCount", "favorites"), "n")],
        [("总评论", "s"), (col_sum("commentCount", "comments"), "n")],
        [("总分享", "s"), (col_sum("shareCount", "shares"), "n")],
        [("解析错误", "s"), (sum(1 for r in dicts if str(r.get("error", "")).strip()), "n")],
    ]


def _esc(text):
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _col_letter(n):
    out = ""
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


_STYLES_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<numFmts count="1"><numFmt numFmtId="164" formatCode="#,##0"/></numFmts>'
    '<fonts count="2">'
    '<font><sz val="10"/><name val="Calibri"/></font>'
    '<font><b/><sz val="10"/><color rgb="FF111111"/><name val="Calibri"/></font>'
    "</fonts>"
    '<fills count="3">'
    '<fill><patternFill patternType="none"/></fill>'
    '<fill><patternFill patternType="gray125"/></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FFFCE4EC"/><bgColor indexed="64"/></patternFill></fill>'
    "</fills>"
    '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="3">'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
    '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment horizontal="center"/></xf>'
    '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
    "</cellXfs>"
    '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
    "</styleSheet>"
)


def write_xlsx(out_path, sheets):
    shared = {}
    shared_list = []

    def sid(text):
        if text not in shared:
            shared[text] = len(shared_list)
            shared_list.append(text)
        return shared[text]

    sheet_xmls = []
    for _name, matrix in sheets:
        rows_xml = []
        for ri, row in enumerate(matrix, 1):
            cells_xml = []
            for ci, (val, kind) in enumerate(row, 1):
                ref = f"{_col_letter(ci)}{ri}"
                if kind == "n":
                    num = val if isinstance(val, (int, float)) else _num(val)
                    cells_xml.append(f'<c r="{ref}" s="2"><v>{num}</v></c>')
                else:
                    text = "" if val is None else str(val)
                    if text == "":
                        continue
                    style = ' s="1"' if kind == "h" else ""
                    cells_xml.append(f'<c r="{ref}"{style} t="s"><v>{sid(text)}</v></c>')
            rows_xml.append(f'<row r="{ri}">{"".join(cells_xml)}</row>')
        sheet_xmls.append(
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'<sheetData>{"".join(rows_xml)}</sheetData></worksheet>'
        )

    sst_items = "".join(f'<si><t xml:space="preserve">{_esc(s)}</t></si>' for s in shared_list)
    sst_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        f'count="{len(shared_list)}" uniqueCount="{len(shared_list)}">{sst_items}</sst>'
    )

    count = len(sheets)
    sheets_tags = "".join(
        f'<sheet name="{_esc(nm)}" sheetId="{idx}" r:id="rId{idx}"/>'
        for idx, (nm, _) in enumerate(sheets, 1)
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f"<sheets>{sheets_tags}</sheets></workbook>"
    )

    rel_ns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    rels = [
        f'<Relationship Id="rId{i}" Type="{rel_ns}/worksheet" Target="worksheets/sheet{i}.xml"/>'
        for i in range(1, count + 1)
    ]
    rels.append(f'<Relationship Id="rId{count + 1}" Type="{rel_ns}/styles" Target="styles.xml"/>')
    rels.append(f'<Relationship Id="rId{count + 2}" Type="{rel_ns}/sharedStrings" Target="sharedStrings.xml"/>')
    wb_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'{"".join(rels)}</Relationships>'
    )

    overrides = "".join(
        f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        for i in range(1, count + 1)
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        + overrides
        + '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
        "</Types>"
    )

    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'<Relationship Id="rId1" Type="{rel_ns}/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    )

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", root_rels)
        archive.writestr("xl/workbook.xml", workbook_xml)
        archive.writestr("xl/_rels/workbook.xml.rels", wb_rels_xml)
        archive.writestr("xl/styles.xml", _STYLES_XML)
        archive.writestr("xl/sharedStrings.xml", sst_xml)
        for idx, xml in enumerate(sheet_xmls, 1):
            archive.writestr(f"xl/worksheets/sheet{idx}.xml", xml)


def _safe_sheet_name(name, fallback):
    cleaned = re.sub(r"[\[\]:*?/\\]", "_", str(name or "")).strip()
    return (cleaned or fallback)[:31]


def main():
    parser = argparse.ArgumentParser(description="社媒视频数据 -> XLSX（纯标准库，零依赖）")
    parser.add_argument("--input", required=True, help="归一化后的 rows.json")
    parser.add_argument("--output", default="对标数据.xlsx", help="输出 .xlsx 路径")
    parser.add_argument("--title", default="数据明细", help="明细 sheet 名")
    parser.add_argument("--also-csv", action="store_true", help="同时输出一份 .csv 留档")
    args = parser.parse_args()

    try:
        rows = json.loads(Path(args.input).read_text(encoding="utf-8"))
    except FileNotFoundError:
        sys.exit(f"找不到输入文件：{args.input}")
    except json.JSONDecodeError as exc:
        sys.exit(f"rows.json 不是合法 JSON：{exc}")
    if not isinstance(rows, list):
        sys.exit("rows.json 顶层应是数组（list）")

    detail = build_detail(rows)
    summary = build_summary(rows)
    sheet_title = _safe_sheet_name(args.title, "数据明细")
    out = Path(args.output)
    write_xlsx(out, [(sheet_title, detail), ("汇总", summary)])

    if args.also_csv:
        csv_path = out.with_suffix(".csv")
        with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            for row in detail:
                writer.writerow([cell[0] for cell in row])

    dicts = [r for r in rows if isinstance(r, dict)]
    dates = sorted(
        str(r.get("publishDate", "")).strip()
        for r in dicts
        if str(r.get("publishDate", "")).strip()
    )
    print(
        json.dumps(
            {
                "outputPath": str(out),
                "rows": len(dicts),
                "parseErrors": sum(1 for r in dicts if str(r.get("error", "")).strip()),
                "dateRange": [dates[0] if dates else "", dates[-1] if dates else ""],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
