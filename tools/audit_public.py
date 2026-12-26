#!/usr/bin/env python3
"""
dongmu-skill 发布前脱敏安检脚本。
在 GitHub Desktop 提交推送前运行 `python3 tools/audit_public.py`，
拦截本机绝对路径、客户/私有标识、API 密钥与非预期大文件。
"""

from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", "node_modules", "dist", ".build"}
MAX_FILE_BYTES = 2 * 1024 * 1024  # 单文件超过 2MB 告警（防误传音视频/大压缩包）

# 精确私有词检查（避免“网格格”这类普通中文词误报，用边界或完整标识）
PRIVATE_SUBSTRINGS = (
    "/users/dongmu",
    "\\users\\dongmu",
    "/home/dongmu",
    "剪辑文稿工作流",
    "东木成片",
    "玉婷",
    "格格教育",
    "兰启昌",
    "启昌私董会",
    "黄有璨",
    "小恩内容中枢",
    "蓓蓓",
    "王欣",
    "卡罗合作",
    "思媛fde",
    "191566077-ai",
    "ou_4cf226",
    "ou_3e061d",
    "ou_ded671",
    "cli_aa",
    "cli_aba",
    "lx3k1r7rxn4.feishu.cn",
    "j6do2700cg",
)

ALLOWED_PUBLIC_UPDATE_ENDPOINT = "https://lx3k1r7rxn4.feishuapp.com/app/app_17jbrtyks1r/dongmu-skill/update.json"

PRIVATE_FILENAME_RE = re.compile(
    r"(?i)(?:^|[._-])(?:credentials?|secrets?|cookies?|token|password|id_rsa|id_ed25519)(?:$|[._-])"
)

SECRET_PATTERNS = (
    re.compile(
        r"(?i)\b(?:AKID[a-z0-9]{20,}|(?:AKIA|ASIA)[A-Z0-9]{16}|gh[pousr]_[a-z0-9]{25,}"
        r"|github_pat_[a-z0-9_]{25,}|sk-(?:proj-)?[a-z0-9_-]{24,}|AIza[a-z0-9_-]{30,})\b"
    ),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(
        r"(?i)(?<![a-z0-9])(?:secret(?:[_-]?(?:id|key|token))?|access[_-]?token|api[_-]?key|password)"
        r"""["']?\s*[:=]\s*["']?[a-z0-9_+@!$%&*/.=-]{18,}(?:["']|\s|$)"""
    ),
    re.compile(r"(?i)\b(?:authorization\s*:\s*)?bearer\s+[a-z0-9._=-]{24,}\b"),
)

WINDOWS_USER_PATH_RE = re.compile(r"(?i)\b[a-z]:[\\/]+users[\\/]+(?!example\b|yourname\b)[^\\/\s`'\"<>]+")


def main():
    errors: list[str] = []
    checked = 0

    for path in sorted(ROOT.rglob("*")):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if not path.is_file() or path.name == ".DS_Store":
            continue

        rel = path.relative_to(ROOT)
        checked += 1

        if PRIVATE_FILENAME_RE.search(path.name):
            errors.append(f"[高危文件名] {rel}")

        size = path.stat().st_size
        if size > MAX_FILE_BYTES:
            errors.append(f"[文件过大 {size/1024/1024:.1f}MB] {rel}")

        # 跳过安检脚本自身包含的正则词表
        if rel == Path("tools/audit_public.py"):
            continue

        try:
            raw_text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            errors.append(f"[非UTF-8二进制文件] {rel}")
            continue

        norm = unicodedata.normalize("NFKC", raw_text).lower()
        for word in PRIVATE_SUBSTRINGS:
            if word.lower() in norm:
                errors.append(f"[命中私密词 `{word}`] {rel}")

        # 严控租户标识：除公开更新清单端点外，禁止任何其他 lx3k1r7rxn4 引用混入仓库
        scrubbed = norm.replace(ALLOWED_PUBLIC_UPDATE_ENDPOINT.lower(), "")
        if "lx3k1r7rxn4" in scrubbed:
            errors.append(f"[命中非白名单租户域名 `lx3k1r7rxn4`] {rel}")

        if WINDOWS_USER_PATH_RE.search(raw_text):
            errors.append(f"[命中本机 Windows 路径] {rel}")

        for pat in SECRET_PATTERNS:
            if pat.search(raw_text):
                errors.append(f"[命中疑似密钥模式] {rel}")

    # 校验 marketplace.json 语法与所有 skills 路径均存在
    mp = ROOT / ".claude-plugin" / "marketplace.json"
    if mp.exists():
        try:
            data = json.loads(mp.read_text(encoding="utf-8"))
            for pl in data.get("plugins", []):
                for sk in pl.get("skills", []):
                    sk_dir = (ROOT / sk).resolve()
                    if not (sk_dir / "SKILL.md").exists():
                        errors.append(f"[marketplace 路径缺失 SKILL.md] {sk}")
        except Exception as e:
            errors.append(f"[marketplace.json 解析失败] {e}")

    if errors:
        print(f"❌ 脱敏安检未通过（扫描 {checked} 个文件，发现 {len(errors)} 处问题）：", file=sys.stderr)
        for e in errors:
            print("  -", e, file=sys.stderr)
        sys.exit(1)

    print(f"✅ 脱敏安检全部通过！共检查 {checked} 个文件，零敏感词、零密钥、零断链。")


if __name__ == "__main__":
    main()
