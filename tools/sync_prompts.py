#!/usr/bin/env python3
"""
自动扫描 prompts/[0-9][0-9][0-9].md，提取首行标题并计算 SHA-256，
幂等生成 prompts/index.json（并同步离线兜底至 skills/dongmu/prompts/）。
每次新增视频三位编号工作流后运行一次即可。
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROMPTS_DIR = ROOT / "prompts"
SKILL_FALLBACK_DIR = ROOT / "skills" / "dongmu" / "prompts"


def extract_title_and_summary(md_text: str, code: str) -> tuple[str, str]:
    title = f"工作流 #{code}"
    summary = ""
    for ln in md_text.splitlines():
        s = ln.strip()
        if s.startswith("# "):
            raw_t = s[2:].strip()
            # 去掉开头的 "001 · " 前缀
            title = re.sub(rf"^{re.escape(code)}\s*[·\-:：]\s*", "", raw_t)
            break
    # 提取 ## 目标 下的第一段作为摘要
    m = re.search(r"##\s*目标\s*\n+(.*?)(?:\n##|\Z)", md_text, flags=re.S)
    if m:
        first_para = " ".join(
            ln.strip().lstrip("-1234567890. ") for ln in m.group(1).strip().splitlines()[:2] if ln.strip()
        )
        summary = re.sub(r"[*_`]", "", first_para)[:80]
    return title, summary or title


def main():
    PROMPTS_DIR.mkdir(parents=True, exist_ok=True)
    items = []
    for fp in sorted(PROMPTS_DIR.glob("[0-9][0-9][0-9].md")):
        code = fp.stem
        body = fp.read_text(encoding="utf-8")
        sha = hashlib.sha256(body.encode("utf-8")).hexdigest().lower()
        title, summary = extract_title_and_summary(body, code)
        items.append({
            "code": code,
            "title": title,
            "summary": summary,
            "file": fp.name,
            "sha256": sha,
        })

    index_data = {"version": 1, "items": items}
    index_json = json.dumps(index_data, ensure_ascii=False, indent=2) + "\n"
    (PROMPTS_DIR / "index.json").write_text(index_json, encoding="utf-8")

    # 同步一份轻量离线兜底到 skills/dongmu/prompts/，保证单装技能在断网时也能用内置编号
    if SKILL_FALLBACK_DIR.exists():
        shutil.rmtree(SKILL_FALLBACK_DIR)
    shutil.copytree(PROMPTS_DIR, SKILL_FALLBACK_DIR)
    print(f"✅ 已同步 {len(items)} 个视频三位编号工作流至 prompts/index.json 及离线兜底目录。")


if __name__ == "__main__":
    main()
