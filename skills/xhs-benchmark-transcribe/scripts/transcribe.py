#!/usr/bin/env python3
"""对标视频拉流提取原声 + 本机免费转文字 + 生成文案素材库（Apple Silicon Mac / MLX Qwen3-ASR）。

核心用法（从 rows.json 一键生成全量文案素材库）：
  ~/.xhs-benchmark-asr/venv/bin/python scripts/transcribe.py \
    --rows   /path/to/rows.json \
    --author "账号名" \
    --output /path/to/输出目录 \
    --offline

其他用法：
  --check                      检查本机 M 芯片、ffmpeg、mlx-audio 与模型缓存
  --download-model             预下载 Qwen3-ASR-0.6B-8bit 模型到本地缓存
  --url <视频直链> --id <ID>   单条公开视频直链拉流并转文字
  --media <本地音视频文件>     单条本地音视频文件转文字
"""

import argparse
import concurrent.futures as cf
import hashlib
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import wave
from dataclasses import asdict
from pathlib import Path

DEFAULT_MODEL = "mlx-community/Qwen3-ASR-0.6B-8bit"
DEFAULT_HF_MIRROR = "https://hf-mirror.com"


def ensure_brew_path():
    current = os.environ.get("PATH", "")
    parts = current.split(os.pathsep) if current else []
    for candidate in (str(Path.home() / ".local" / "bin"), "/opt/homebrew/bin", "/usr/local/bin"):
        if os.path.isdir(candidate) and candidate not in parts:
            parts.insert(0, candidate)
    os.environ["PATH"] = os.pathsep.join(parts)


def dump_json(path, payload):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def log_event(**kwargs):
    print(json.dumps(kwargs, ensure_ascii=False), flush=True)


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_id(value, fallback="item"):
    cleaned = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in str(value or "").strip())
    return cleaned.strip("_") or fallback


def safe_filename(title, fallback):
    text = (title or "").strip()
    if not text:
        return fallback
    text = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", text).strip(" ._")
    return text[:50] or fallback


def first_non_empty(row, *keys):
    for key in keys:
        val = row.get(key)
        if val not in (None, ""):
            return val
    return ""


def parse_duration(val):
    if val in (None, ""):
        return None
    if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val):
        return float(val)
    raw = str(val).strip()
    if raw.isdigit():
        return float(raw)
    parts = raw.split(":")
    if all(p.isdigit() for p in parts) and 2 <= len(parts) <= 3:
        return float(sum(int(v) * (60**i) for i, v in enumerate(reversed(parts))))
    return None


def check_environment(model_id, offline=False):
    ensure_brew_path()
    is_apple_silicon = platform.system() == "Darwin" and platform.machine() == "arm64"
    ffmpeg_path = shutil.which("ffmpeg")
    mlx_ok = False
    mlx_error = None
    try:
        import mlx_audio  # noqa: F401
        mlx_ok = True
    except Exception as exc:
        mlx_error = str(exc)

    model_cached = False
    if Path(model_id).exists():
        model_cached = True
    else:
        cache_dir = Path.home() / ".cache" / "huggingface" / "hub" / f"models--{model_id.replace('/', '--')}"
        snapshots = cache_dir / "snapshots"
        if snapshots.is_dir() and any(snapshots.iterdir()):
            model_cached = True

    return {
        "apple_silicon_mac": is_apple_silicon,
        "platform": f"{platform.system()}/{platform.machine()}",
        "ffmpeg": ffmpeg_path,
        "mlx_audio": mlx_ok,
        "mlx_error": mlx_error,
        "model": model_id,
        "model_cached": model_cached,
        "offline": offline,
        "ready": bool(is_apple_silicon and ffmpeg_path and mlx_ok and (model_cached or not offline)),
    }


def require_runtime(model_id, offline=False):
    info = check_environment(model_id, offline=offline)
    if not info["apple_silicon_mac"]:
        raise RuntimeError(f"本机 MLX 转写仅支持 M 芯片 Mac，当前环境为 {info['platform']}。")
    if not info["ffmpeg"]:
        raise RuntimeError("未找到 ffmpeg。请先双击运行「安装-Mac.command」或执行 brew install ffmpeg。")
    if not info["mlx_audio"]:
        raise RuntimeError("当前 Python 未安装 mlx-audio。请使用 ~/.xhs-benchmark-asr/venv/bin/python 运行。")
    if offline and not info["model_cached"]:
        raise RuntimeError(f"离线模式下未找到本地模型缓存：{model_id}。请先联网运行安装脚本预下载模型。")


def extract_audio_to_wav(source, wav_path, receipt_path, item_id, source_page="", expected_duration=None):
    if wav_path.exists() and receipt_path.exists():
        old = json.loads(receipt_path.read_text(encoding="utf-8"))
        if old.get("complete"):
            return item_id, True

    partial = wav_path.with_suffix(".partial.wav")
    started = time.time()
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-y"]
    src_str = str(source)
    if src_str.startswith(("http://", "https://")):
        cmd += [
            "-rw_timeout", "30000000",
            "-user_agent", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        ]
        lower_src = src_str.lower()
        if any(k in lower_src for k in ("douyin", "douyinvod", "iesdouyin", "zjcdn", "snssdk", "byte")):
            cmd += ["-headers", "Referer: https://www.douyin.com/\r\n"]
        elif any(k in lower_src for k in ("xiaohongshu", "xhscdn")):
            cmd += ["-headers", "Referer: https://www.xiaohongshu.com/\r\n"]
    cmd += [
        "-i", src_str,
        "-map", "0:a:0",
        "-vn",
        "-ac", "1",
        "-ar", "16000",
        "-c:a", "pcm_s16le",
        str(partial),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    if proc.returncode != 0:
        partial.unlink(missing_ok=True)
        dump_json(receipt_path, {
            "id": item_id,
            "complete": False,
            "error": proc.stderr[-2500:],
            "source": str(source),
        })
        return item_id, False

    with wave.open(str(partial), "rb") as wav:
        duration = wav.getnframes() / wav.getframerate()

    if expected_duration is not None and expected_duration > 0:
        complete = duration > 0 and abs(duration - expected_duration) <= 3.0
    else:
        complete = duration > 0

    partial.replace(wav_path)
    dump_json(receipt_path, {
        "id": item_id,
        "source": str(source),
        "source_page": source_page,
        "audio": wav_path.name,
        "sha256": sha256_file(wav_path),
        "duration": round(duration, 3),
        "page_duration": expected_duration,
        "complete": complete,
        "elapsed_seconds": round(time.time() - started, 2),
    })
    log_event(event="audio", id=item_id, seconds=round(duration, 2), complete=complete)
    return item_id, complete


def transcribe_wav(model, model_id, work_dir, item_id, language="Chinese"):
    wav_path = work_dir / "原始音频" / f"{item_id}.wav"
    receipt_path = work_dir / "下载记录" / f"{item_id}.json"
    raw_path = work_dir / "转写原始" / f"{item_id}.json"

    if raw_path.exists():
        raw = json.loads(raw_path.read_text(encoding="utf-8"))
        return (raw.get("text") or "").strip(), True

    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    duration = float(receipt["duration"])
    max_tokens = max(8192, math.ceil(duration * 16))
    generated = model.generate(
        str(wav_path),
        language=language,
        chunk_duration=45,
        max_tokens=max_tokens,
        batch_size=4,
        verbose=False,
    )
    raw = asdict(generated) if hasattr(generated, "__dataclass_fields__") else dict(generated)
    dump_json(raw_path, raw)
    text = (raw.get("text") or "").strip()
    log_event(event="asr", id=item_id, characters=len(text))
    return text, bool(text)


def load_asr_model(model_id, offline=False):
    if offline:
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"
    else:
        os.environ.setdefault("HF_ENDPOINT", DEFAULT_HF_MIRROR)
    from mlx_audio.stt.utils import load_model
    return load_model(model_id)


def normalize_row(row, idx):
    post_id = safe_id(first_non_empty(row, "postId", "noteId", "videoId", "id"), f"item-{idx:03d}")
    tags = row.get("tags", [])
    if isinstance(tags, list):
        tags_str = ", ".join(str(t) for t in tags if str(t).strip())
    else:
        tags_str = str(tags or "")
    return {
        "index": row.get("index", idx),
        "postId": post_id,
        "platform": str(row.get("platform", "")),
        "publishDate": str(row.get("publishDate", "")),
        "title": str(row.get("title", "")).strip() or "（无标题）",
        "videoUrl": str(first_non_empty(row, "videoUrl", "url")),
        "videoMediaUrl": str(first_non_empty(row, "audioMediaUrl", "videoMediaUrl", "mediaUrl", "ogVideo")),
        "likeCount": first_non_empty(row, "likeCount", "likedCount", "likes"),
        "favoriteCount": first_non_empty(row, "favoriteCount", "collectedCount", "favorites"),
        "commentCount": first_non_empty(row, "commentCount", "comments"),
        "shareCount": first_non_empty(row, "shareCount", "shares"),
        "durationSec": parse_duration(first_non_empty(row, "durationSec", "duration")),
        "tags": tags_str,
        "description": str(first_non_empty(row, "description", "desc")),
        "sourceProfileUrl": str(first_non_empty(row, "sourceProfileUrl", "profileLink", "profileUrl")),
    }


def write_corpus_outputs(out_dir, author, records):
    """输出每条独立 .md、_合集.md（按发布日期倒序）与 _数据.jsonl。"""
    md_dir = out_dir / "文案"
    md_dir.mkdir(parents=True, exist_ok=True)

    ordered = sorted(records, key=lambda r: (r.get("publishDate", ""), r.get("postId", "")), reverse=True)
    used_names = set()

    for rec in ordered:
        date_prefix = rec["publishDate"] or "未知日期"
        base_name = safe_filename(f"{date_prefix}_{rec['title']}", rec["postId"])
        file_stem = base_name if base_name not in used_names else f"{base_name}_{rec['postId']}"
        used_names.add(file_stem)

        lines = [
            f"# {rec['title']}",
            "",
            f"- 账号: {author}",
            f"- 平台: {rec['platform']}",
            f"- 发布日期: {rec['publishDate']}",
            f"- 点赞: {rec['likeCount']}  收藏: {rec['favoriteCount']}  评论: {rec['commentCount']}  分享: {rec['shareCount']}",
            f"- 时长: {rec['durationSec'] if rec['durationSec'] is not None else ''} 秒",
            f"- 标签: {rec['tags']}",
            f"- 原链接: {rec['videoUrl']}",
            f"- 作品ID: {rec['postId']}",
            "",
            "## 正文 / 简介",
            "",
            rec["description"] or "（无）",
            "",
            "## 口播文案（本机免费转写）",
            "",
            rec["transcript"] or "（无口播文案或非视频）",
            "",
        ]
        (md_dir / f"{file_stem}.md").write_text("\n".join(lines), encoding="utf-8")

    # _数据.jsonl
    with (out_dir / "_数据.jsonl").open("w", encoding="utf-8") as handle:
        for rec in ordered:
            payload = {"author": author, **rec}
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")

    # _合集.md
    parts = [
        f"# {author or '对标账号'} 数据与文案合集",
        "",
        f"共 {len(ordered)} 条（按发布日期倒序）",
        "",
    ]
    for idx, rec in enumerate(ordered, 1):
        parts += [
            "---",
            "",
            f"## {idx}. {rec['title']}",
            "",
            f"- 发布: {rec['publishDate']}  时长: {rec['durationSec'] if rec['durationSec'] is not None else ''}s  平台: {rec['platform']}",
            f"- 点赞 {rec['likeCount']}  收藏 {rec['favoriteCount']}  评论 {rec['commentCount']}  分享 {rec['shareCount']}",
            f"- 链接: {rec['videoUrl']}",
            "",
        ]
        if rec["description"]:
            parts += [f"**正文/简介**：{rec['description']}", ""]
        if rec["transcript"]:
            parts += ["**口播文案**：", "", rec["transcript"], ""]
    (out_dir / "_合集.md").write_text("\n".join(parts), encoding="utf-8")


def main():
    ensure_brew_path()
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="检查本机环境与模型缓存")
    mode.add_argument("--download-model", action="store_true", help="预下载 Qwen3-ASR 模型")
    mode.add_argument("--rows", type=Path, help="抓取生成的 rows.json（批量提取音频、转文字并输出素材库）")
    mode.add_argument("--url", help="单条公开视频媒体直链")
    mode.add_argument("--media", type=Path, help="单条本地音视频文件")

    parser.add_argument("--author", default="对标账号", help="账号名（写入素材库标题与记录）")
    parser.add_argument("--id", help="单条模式下的作品 ID")
    parser.add_argument("--output", type=Path, help="输出目录")
    parser.add_argument("--model", default=os.environ.get("XHS_ASR_MODEL", DEFAULT_MODEL), help="MLX 模型 ID")
    parser.add_argument("--language", default="Chinese", help="识别语言，默认 Chinese")
    parser.add_argument("--workers", type=int, default=4, help="音频拉流并发数，默认 4")
    parser.add_argument("--offline", action="store_true", help="离线模式（仅用已缓存模型）")
    args = parser.parse_args()

    if args.check:
        info = check_environment(args.model, offline=args.offline)
        print(json.dumps(info, ensure_ascii=False, indent=2))
        sys.exit(0 if info["ready"] else 1)

    if args.download_model:
        require_runtime(args.model, offline=False)
        log_event(event="downloading_model", model=args.model, hf_endpoint=os.environ.get("HF_ENDPOINT", DEFAULT_HF_MIRROR))
        load_asr_model(args.model, offline=False)
        log_event(event="model_ready", model=args.model)
        return

    if not args.output:
        parser.error("必须指定 --output <输出目录>")

    out_dir = args.output
    work_dir = out_dir / "_工作缓存"
    for sub in ("原始音频", "下载记录", "转写原始"):
        (work_dir / sub).mkdir(parents=True, exist_ok=True)

    # 统一组装 records
    if args.rows:
        raw_rows = json.loads(args.rows.read_text(encoding="utf-8"))
        if not isinstance(raw_rows, list):
            parser.error("rows.json 顶层应为数组")
        records = [normalize_row(r, i) for i, r in enumerate(raw_rows, 1) if isinstance(r, dict)]
    elif args.url:
        item_id = safe_id(args.id or "video-001")
        records = [normalize_row({"postId": item_id, "title": item_id, "videoMediaUrl": args.url}, 1)]
    else:
        if not args.media.is_file():
            parser.error(f"找不到媒体文件：{args.media}")
        item_id = safe_id(args.id or args.media.stem)
        records = [normalize_row({"postId": item_id, "title": args.media.stem, "videoMediaUrl": str(args.media.resolve())}, 1)]

    media_records = [r for r in records if r["videoMediaUrl"]]
    errors = {}
    transcribed_count = 0

    if media_records:
        require_runtime(args.model, offline=args.offline)
        model = load_asr_model(args.model, offline=args.offline)
        log_event(event="model_loaded", model=args.model, media_tasks=len(media_records))

        with cf.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            future_map = {
                pool.submit(
                    extract_audio_to_wav,
                    rec["videoMediaUrl"],
                    work_dir / "原始音频" / f"{rec['postId']}.wav",
                    work_dir / "下载记录" / f"{rec['postId']}.json",
                    rec["postId"],
                    rec["videoUrl"],
                    rec["durationSec"],
                ): rec
                for rec in media_records
            }
            for future in cf.as_completed(future_map):
                rec = future_map[future]
                pid = rec["postId"]
                try:
                    _, audio_ok = future.result()
                    if not audio_ok:
                        rec["transcript"] = ""
                        errors[pid] = "音频拉流失败或时长不完整"
                        continue
                    text, ok = transcribe_wav(model, args.model, work_dir, pid, language=args.language)
                    rec["transcript"] = text
                    if ok:
                        transcribed_count += 1
                    else:
                        errors[pid] = "转写结果为空"
                except Exception as exc:
                    rec["transcript"] = ""
                    errors[pid] = str(exc)
                    log_event(event="error", id=pid, error=str(exc))

    for rec in records:
        rec.setdefault("transcript", "")

    write_corpus_outputs(out_dir, args.author, records)
    summary = {
        "author": args.author,
        "total": len(records),
        "with_media": len(media_records),
        "transcribed": transcribed_count,
        "failed": len(errors),
        "errors": errors,
        "output_dir": str(out_dir.resolve()),
    }
    dump_json(out_dir / "_运行摘要.json", summary)
    log_event(event="finished", **summary)


if __name__ == "__main__":
    main()
