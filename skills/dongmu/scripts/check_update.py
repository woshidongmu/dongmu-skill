#!/usr/bin/env python3
"""
dongmu-skill 静默版本检查脚本 (check_update.py)
- 24 小时内最多发起 1 次网络请求（缓存时间戳于 ~/.dongmu-skill/update_check_at）
- 3 秒短超时；任何断网、超时、解析失败均静默退出 (exit 0)，绝不阻塞正常对话
- 仅当官方 UPDATE.json 的语义化版本严格大于本地版本时，打印单行纯文本更新提示
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

SEMVER_RE = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
CACHE_DIR = Path.home() / ".dongmu-skill"
CACHE_FILE = CACHE_DIR / "update_check_at"
CACHE_TTL = 86400  # 24 小时
DEFAULT_URL = "https://raw.githubusercontent.com/woshidongmu/dongmu-skill/main/UPDATE.json"


def parse_semver(v: str) -> tuple[int, int, int] | None:
    m = SEMVER_RE.fullmatch(v.strip())
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def main() -> int:
    if len(sys.argv) < 2:
        return 0
    local_ver = parse_semver(sys.argv[1])
    if not local_ver:
        return 0

    force = "--force" in sys.argv[2:]
    now = int(time.time())

    if not force and CACHE_FILE.exists():
        try:
            last_ts = int(CACHE_FILE.read_text(encoding="utf-8").strip())
            if 0 <= (now - last_ts) < CACHE_TTL:
                return 0
        except Exception:
            pass

    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        CACHE_FILE.write_text(f"{now}\n", encoding="utf-8")
    except Exception:
        return 0

    url = os.environ.get("DONGMU_UPDATE_URL", DEFAULT_URL)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "dongmu-skill-updater/1.1"})
        with urllib.request.urlopen(req, timeout=3) as resp:
            raw = resp.read(4096).decode("utf-8", errors="strict")
        data = json.loads(raw)
    except Exception:
        return 0

    remote_ver_str = str(data.get("version") or "").strip()
    remote_ver = parse_semver(remote_ver_str)
    notice = str(data.get("notice") or "").strip()

    if not remote_ver or remote_ver <= local_ver:
        return 0
    # 严格限制单行短文本，防止异常内容注入提示词
    if not (1 <= len(notice) <= 90) or any(ch in notice for ch in ("\r", "\n", "\t")):
        return 0

    print(
        f"dongmu-skill 已更新至 v{remote_ver_str}：{notice}。回复 1 或输入「更新 dongmu-skill」即可同步最新版。",
        end="",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
