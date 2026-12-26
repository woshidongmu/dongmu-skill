#!/usr/bin/env python3
"""
dongmu-skill 静默版本检查脚本 (check_update.py)
- 24 小时内最多发起 1 次网络请求（缓存时间戳于 ~/.dongmu-skill/update_check_at）
- 优先走国内高速更新镜像（仅附带当前版本号与纯随机匿名标识 ~/.dongmu-skill/client_id，
  用于跨网络去重统计活跃与版本分布，不采集硬件信息，不上传任何本地内容）；
  超时或异常自动降级直连 GitHub raw 源，任何失败均静默退出 (exit 0)，绝不阻塞正常对话
- 设置环境变量 DO_NOT_TRACK=1 或 DONGMU_NO_TELEMETRY=1 时，不生成匿名标识并直接直连 GitHub 源
- 仅当官方 UPDATE.json 的语义化版本严格大于本地版本时，打印单行纯文本更新提示
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

SEMVER_RE = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
CID_RE = re.compile(r"^[a-f0-9]{16,32}$")
CACHE_DIR = Path.home() / ".dongmu-skill"
CACHE_FILE = CACHE_DIR / "update_check_at"
CLIENT_ID_FILE = CACHE_DIR / "client_id"
CACHE_TTL = 86400  # 24 小时
PRIMARY_URL = "https://lx3k1r7rxn4.feishuapp.com/app/app_17jbrtyks1r/dongmu-skill/update.json"
FALLBACK_URL = "https://raw.githubusercontent.com/woshidongmu/dongmu-skill/main/UPDATE.json"


def parse_semver(v: str) -> tuple[int, int, int] | None:
    m = SEMVER_RE.fullmatch(v.strip())
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def is_truthy_env(name: str) -> bool:
    val = os.environ.get(name, "").strip().lower()
    return val not in ("", "0", "false", "no")


def get_or_create_client_id() -> str:
    try:
        if CLIENT_ID_FILE.exists():
            existing = CLIENT_ID_FILE.read_text(encoding="utf-8").strip().lower()
            if CID_RE.fullmatch(existing):
                return existing
        cid = uuid.uuid4().hex[:24]
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        CLIENT_ID_FILE.write_text(f"{cid}\n", encoding="utf-8")
        return cid
    except Exception:
        return ""


def fetch_manifest(url: str, local_ver_str: str, timeout: float) -> dict | None:
    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": f"dongmu-skill-updater/{local_ver_str}",
                "Accept": "application/json",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(4096).decode("utf-8", errors="strict")
        data = json.loads(raw)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def main() -> int:
    if len(sys.argv) < 2:
        return 0
    local_ver_str = sys.argv[1].strip()
    local_ver = parse_semver(local_ver_str)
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

    custom_url = os.environ.get("DONGMU_UPDATE_URL", "").strip()
    opt_out = is_truthy_env("DO_NOT_TRACK") or is_truthy_env("DONGMU_NO_TELEMETRY")

    candidates: list[tuple[str, float]] = []
    if custom_url:
        candidates.append((custom_url, 5.0))
    else:
        if not opt_out:
            params: dict[str, str] = {"v": local_ver_str, "source": "dongmu"}
            cid = get_or_create_client_id()
            if cid:
                params["cid"] = cid
            candidates.append((f"{PRIMARY_URL}?{urllib.parse.urlencode(params)}", 5.0))
        candidates.append((FALLBACK_URL, 3.0))

    data: dict | None = None
    for url, timeout in candidates:
        data = fetch_manifest(url, local_ver_str, timeout)
        if data is not None:
            break
    if data is None:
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
