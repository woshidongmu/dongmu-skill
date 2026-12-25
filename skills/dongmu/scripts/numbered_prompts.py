#!/usr/bin/env python3
"""
dongmu-skill 视频三位编号（隐藏款工作流）拉取与校验脚本 (numbered_prompts.py)
- 严格锁定官方仓库 raw 地址，不拼接任何外部 URL
- 强制校验三位数字编号格式（如 001）与正文 SHA-256 哈希，防篡改
- 联网失败时优雅回退本地已安装的 prompts/ 目录副本
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.request
from pathlib import Path

CODE_RE = re.compile(r"^[0-9]{3}$")
REMOTE_BASE = "https://raw.githubusercontent.com/woshidongmu/dongmu-skill/main/prompts"
# 兼容两种安装布局：在完整仓库内 (../../prompts) 或单包内置副本 (./prompts)
SCRIPT_DIR = Path(__file__).resolve().parent
LOCAL_CANDIDATES = [
    SCRIPT_DIR.parent / "prompts",
    SCRIPT_DIR.parents[2] / "prompts",
]


def find_local_prompts_dir() -> Path | None:
    for d in LOCAL_CANDIDATES:
        if (d / "index.json").exists():
            return d
    return None


def fetch_remote_text(rel_path: str) -> str | None:
    url = f"{REMOTE_BASE}/{rel_path}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "dongmu-skill-prompts/1.1"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.read(128 * 1024).decode("utf-8", errors="strict")
    except Exception:
        return None


def load_index() -> tuple[dict, str]:
    raw = fetch_remote_text("index.json")
    if raw:
        try:
            return json.loads(raw), "remote"
        except Exception:
            pass
    local_dir = find_local_prompts_dir()
    if local_dir:
        return json.loads((local_dir / "index.json").read_text(encoding="utf-8")), "local"
    raise RuntimeError("无法连接 GitHub 获取编号目录，且本地无离线目录副本。")


def cmd_list() -> int:
    data, src = load_index()
    items = data.get("items", [])
    print(f"🎬 东木视频同款工作流目录（来源: {src}，共 {len(items)} 个）：\n")
    for it in items:
        print(f"- **`/dongmu {it['code']}`** — **{it['title']}**：{it['summary']}")
    return 0


def cmd_get(code: str) -> int:
    if not CODE_RE.fullmatch(code):
        print(f"错误：编号必须是三位数字（例如 001），收到：{code}", file=sys.stderr)
        return 1

    data, _src = load_index()
    entry = next((it for it in data.get("items", []) if it.get("code") == code), None)
    if not entry:
        print(f"提示：编号 `{code}` 尚未发布或不存在，请核对视频中的三位编号（可运行 `list` 查看全部已发布编号）。", file=sys.stderr)
        return 2

    rel_file = str(entry.get("file") or "")
    expected_sha = str(entry.get("sha256") or "").lower()
    if not re.fullmatch(r"[0-9]{3}\.md", rel_file):
        print("错误：目录索引中的文件名格式非法。", file=sys.stderr)
        return 3

    body = fetch_remote_text(rel_file)
    if body is None:
        local_dir = find_local_prompts_dir()
        if local_dir and (local_dir / rel_file).exists():
            body = (local_dir / rel_file).read_text(encoding="utf-8")
        else:
            print(f"错误：当前网络无法拉取编号 `{code}` 的正文，请检查 GitHub 网络连通性。", file=sys.stderr)
            return 4

    actual_sha = hashlib.sha256(body.encode("utf-8")).hexdigest().lower()
    if expected_sha and actual_sha != expected_sha:
        print(f"错误：编号 `{code}` 内容校验未通过（SHA-256 不一致），已中止执行。", file=sys.stderr)
        return 5

    print(body)
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="东木工具箱视频三位编号工作流读取器")
    sub = p.add_subparsers(dest="action", required=True)
    sub.add_parser("list", help="列出全部已发布的视频三位编号工作流")
    p_get = sub.add_parser("get", help="获取并校验指定三位编号工作流正文")
    p_get.add_argument("code", help="三位数字编号，如 001")
    args = p.parse_args()
    try:
        return cmd_list() if args.action == "list" else cmd_get(args.code.strip())
    except Exception as e:
        print(f"错误：{e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
