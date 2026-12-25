#!/usr/bin/env python3
"""
将 skills/ 下的每个独立 Skill 打包为 ZIP（输出至 dist/，不提交进 Git）。
供 GitHub Releases 或同步上传到个人网页下载页使用。
"""

from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILLS_DIR = ROOT / "skills"
DIST_DIR = ROOT / "dist"
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()

SKIP_NAMES = {".DS_Store", "__pycache__", ".venv", ".git", ".build"}


def main():
    # 打包前强制过一遍脱敏安检
    audit = subprocess.run([sys.executable, str(ROOT / "tools" / "audit_public.py")])
    if audit.returncode != 0:
        sys.exit(audit.returncode)

    DIST_DIR.mkdir(parents=True, exist_ok=True)
    for skill_dir in sorted(SKILLS_DIR.iterdir()):
        if not skill_dir.is_dir() or not (skill_dir / "SKILL.md").exists():
            continue
        zip_path = DIST_DIR / f"{skill_dir.name}-v{VERSION}.zip"
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for f in sorted(skill_dir.rglob("*")):
                if not f.is_file() or any(p in SKIP_NAMES for p in f.parts):
                    continue
                arcname = Path(skill_dir.name) / f.relative_to(skill_dir)
                zf.write(f, str(arcname))
        print(f"📦 已打包：{zip_path.relative_to(ROOT)} ({zip_path.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
