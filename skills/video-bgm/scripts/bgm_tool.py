#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""video-bgm 技能配套 CLI 工具（开源通用版）：
1. scan        —— 检索本地曲库清单与纯器乐文件夹（自动过滤疑似人声唱词目录与文件名）
2. measure     —— 用 ffmpeg ebur128 实测音频时长、Integrated LUFS、LRA、True Peak 与基准补偿 offset_db
3. register    —— 将新生成的 AI 配乐或精选本地纯器乐修正 0644 权限、实测 ref_lufs 并幂等写入 bgm_catalog.json
4. mix-preview —— 按 2600Hz 人声让位 EQ + (-19.5+gain_db) LUFS + 动态包络闪避 + -16 LUFS 母带一键合成混音轨
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ["PATH"] = f"/opt/homebrew/bin:/usr/local/bin:{os.path.expanduser('~/.local/bin')}:" + os.environ.get("PATH", "")

TARGET_STAGE_REF_LUFS = -35.5
DEFAULT_CATALOG = os.environ.get("VIDEO_BGM_CATALOG", "")
DEFAULT_BGM_DIR = os.environ.get("VIDEO_BGM_DIR", "")

# 默认排除带明显人声演唱的目录或文件名关键词，防止与口播人声打架
VOCAL_DIR_BLACKLIST = {"歌", "歌曲", "人声", "vocals", "songs"}
VOCAL_NAME_KEYWORDS = ("vocal", "演唱", "原唱", "歌词", "singing", "feat.")


def fix_world_readable(fp: Path) -> None:
    """确保音频具备 0644 可读权限（修复部分 CLI 默认 0600 导致本地预览服务无法读取）。"""
    try:
        cur = fp.stat().st_mode & 0o777
        if (cur & 0o444) != 0o444:
            os.chmod(fp, cur | 0o644)
    except OSError:
        pass


def measure_audio(fp: Path, fix_perm: bool = True) -> dict:
    """调用 ffprobe 与 ffmpeg ebur128 测量音频真实时长、采样率、Integrated LUFS、LRA 与 True Peak。"""
    fp = fp.expanduser().resolve()
    if not fp.exists():
        raise FileNotFoundError(f"找不到音频文件: {fp}")
    if fix_perm:
        fix_world_readable(fp)

    probe_raw = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(fp)
    ]).decode("utf-8")
    pinfo = json.loads(probe_raw)
    astream = next((s for s in pinfo.get("streams", []) if s.get("codec_type") == "audio"), {})
    dur = float(astream.get("duration") or pinfo.get("format", {}).get("duration") or 0.0)
    sr = int(astream.get("sample_rate") or 0)
    ch = int(astream.get("channels") or 0)

    proc = subprocess.run(
        ["ffmpeg", "-nostats", "-i", str(fp), "-af", "ebur128=peak=true", "-f", "null", "-"],
        capture_output=True, text=True, check=False,
    )
    stderr = proc.stderr or ""
    m_i = re.findall(r"I:\s*([-\d.]+)\s*LUFS", stderr)
    m_lra = re.findall(r"LRA:\s*([-\d.]+)\s*LU", stderr)
    m_tp = re.findall(r"Peak:\s*([-\d.]+)\s*dBFS", stderr)

    lufs = round(float(m_i[-1]), 2) if m_i else -24.0
    lra = round(float(m_lra[-1]), 2) if m_lra else 0.0
    tp = round(float(m_tp[-1]), 2) if m_tp else 0.0
    offset_db = round(TARGET_STAGE_REF_LUFS - lufs, 2)
    return {
        "path": str(fp),
        "name": fp.name,
        "duration_sec": round(dur, 2),
        "sample_rate": sr,
        "channels": ch,
        "ref_lufs": lufs,
        "lra_lu": lra,
        "true_peak_db": tp,
        "stage_offset_db": offset_db,
        "mode_octal": oct(fp.stat().st_mode & 0o777),
    }


def cmd_scan(args: argparse.Namespace) -> int:
    kw = (args.mood or "").strip().lower()
    items = []

    if args.catalog:
        cat_path = Path(args.catalog).expanduser().resolve()
        if cat_path.exists():
            cat_dir = cat_path.parent
            for row in json.loads(cat_path.read_text("utf-8")):
                fp = cat_dir / Path(row.get("file", "")).name
                dur = None
                if fp.exists():
                    try:
                        raw = subprocess.check_output([
                            "ffprobe", "-v", "error", "-show_entries", "format=duration",
                            "-of", "default=noprint_wrappers=1:nokey=1", str(fp),
                        ]).decode().strip()
                        dur = round(float(raw), 1)
                    except Exception:
                        dur = None
                entry = {
                    "source": "catalog",
                    "id": row.get("id", ""),
                    "group": row.get("group", ""),
                    "name": row.get("name", ""),
                    "desc": row.get("desc", ""),
                    "ref_lufs": row.get("ref_lufs"),
                    "duration_sec": dur,
                    "path": str(fp) if fp.exists() else row.get("src", ""),
                }
                blob = f"{entry['id']} {entry['group']} {entry['name']} {entry['desc']}".lower()
                if not kw or kw in blob:
                    items.append(entry)

    if args.bgm_dir and not args.catalog_only:
        bgm_root = Path(args.bgm_dir).expanduser().resolve()
        if bgm_root.exists():
            for root, _dirs, files in os.walk(bgm_root):
                rel_parts = Path(root).relative_to(bgm_root).parts
                if not args.include_vocals and any(p.lower() in VOCAL_DIR_BLACKLIST for p in rel_parts):
                    continue
                for fn in sorted(files):
                    if not fn.lower().endswith((".mp3", ".m4a", ".wav", ".flac")):
                        continue
                    if not args.include_vocals and any(vk in fn.lower() for vk in VOCAL_NAME_KEYWORDS):
                        continue
                    fp = Path(root) / fn
                    grp = "/".join(rel_parts) if rel_parts else "本地曲库根目录"
                    entry = {
                        "source": "local_pool",
                        "id": f"local:{fn}",
                        "group": f"本地/{grp}",
                        "name": Path(fn).stem,
                        "desc": f"本地纯器乐 ({grp})",
                        "ref_lufs": None,
                        "duration_sec": None,
                        "path": str(fp),
                    }
                    blob = f"{entry['id']} {entry['group']} {entry['name']}".lower()
                    if not kw or kw in blob:
                        items.append(entry)

    if not args.catalog and not args.bgm_dir:
        print("提示：请通过 --bgm-dir <纯器乐目录> 或 --catalog <bgm_catalog.json> 指定曲库路径（也可设置环境变量 VIDEO_BGM_DIR / VIDEO_BGM_CATALOG）。")
        return 0

    if args.json:
        print(json.dumps(items, ensure_ascii=False, indent=2))
    else:
        print(f"🎵 共检索到 {len(items)} 首可用纯器乐候选" + (f"（筛选词: {kw}）" if kw else "") + "：")
        for it in items:
            lufs_str = f"{it['ref_lufs']:+6.2f} LUFS" if isinstance(it["ref_lufs"], (int, float)) else "  待测 LUFS"
            dur_str = f"{it['duration_sec']:5.1f}s" if isinstance(it["duration_sec"], (int, float)) else "   -  "
            print(f"  - [{it['group']}] {it['id']:24s} | {dur_str} | {lufs_str} | {it['name']} — {it['desc']}")
    return 0


def cmd_measure(args: argparse.Namespace) -> int:
    info = measure_audio(Path(args.file), fix_perm=not args.no_chmod)
    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
    else:
        print(f"📏 音频实测结果: {info['name']}")
        print(f"   路径       : {info['path']} (perm={info['mode_octal']})")
        print(f"   规格/时长  : {info['duration_sec']:.2f}s | {info['sample_rate']} Hz | {info['channels']} ch")
        print(f"   整体响度 I : {info['ref_lufs']:+.2f} LUFS (LRA={info['lra_lu']:.2f} LU, TruePeak={info['true_peak_db']:+.2f} dBTP)")
        print(f"   响度补偿   : offset_db = {info['stage_offset_db']:+.2f} dB (对齐 -35.5 LUFS 基准)")
    return 0


def cmd_register(args: argparse.Namespace) -> int:
    if not args.catalog:
        raise ValueError("请通过 --catalog 或环境变量 VIDEO_BGM_CATALOG 指定目标 bgm_catalog.json 路径")
    src_fp = Path(args.file).expanduser().resolve()
    if not src_fp.exists():
        raise FileNotFoundError(f"找不到待注册音频: {src_fp}")
    cat_path = Path(args.catalog).expanduser().resolve()
    cat_dir = cat_path.parent
    cat_dir.mkdir(parents=True, exist_ok=True)

    ext = src_fp.suffix.lower()
    if args.transcode_m4a or ext in (".flac", ".wav"):
        dst_name = f"{args.id}.m4a"
        dst_fp = cat_dir / dst_name
        subprocess.run([
            "ffmpeg", "-y", "-v", "error", "-i", str(src_fp),
            "-vn", "-ar", "48000", "-ac", "2", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", str(dst_fp),
        ], check=True)
    else:
        dst_name = f"{args.id}{ext}"
        dst_fp = cat_dir / dst_name
        if src_fp != dst_fp:
            shutil.copy2(src_fp, dst_fp)

    fix_world_readable(dst_fp)
    m = measure_audio(dst_fp, fix_perm=True)

    rows = json.loads(cat_path.read_text("utf-8")) if cat_path.exists() else []
    # 若已有清单含目录前缀则自动沿用，否则使用相对文件名
    file_entry = dst_name
    if rows and "/" in str(rows[0].get("file", "")):
        rel_prefix = str(Path(rows[0]["file"]).parent)
        file_entry = f"{rel_prefix}/{dst_name}"

    new_row = {
        "id": args.id,
        "group": args.group,
        "name": args.name,
        "desc": args.desc,
        "file": file_entry,
        "src": str(src_fp),
        "ref_lufs": m["ref_lufs"],
    }

    replaced = False
    for idx, r in enumerate(rows):
        if r.get("id") == args.id:
            rows[idx] = new_row
            replaced = True
            break
    if not replaced:
        rows.insert(0, new_row)

    cat_path.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    action = "更新" if replaced else "新增入库"
    print(f"✅ 已{action} [{args.id}] -> {dst_fp.name} ({m['duration_sec']:.1f}s, ref_lufs={m['ref_lufs']:+.2f} LUFS, perm={m['mode_octal']})")
    return 0


def cmd_mix_preview(args: argparse.Namespace) -> int:
    try:
        import numpy as np
        import soundfile as sf
    except ImportError:
        print("错误：mix-preview 需要 numpy 与 soundfile，请先运行 `pip install -r requirements.txt`", file=sys.stderr)
        return 1

    voice_fp = Path(args.voice).expanduser().resolve()
    bgm_fp = Path(args.bgm).expanduser().resolve()
    out_fp = Path(args.out).expanduser().resolve()
    out_fp.parent.mkdir(parents=True, exist_ok=True)

    v_sig, sr = sf.read(voice_fp, dtype="float32")
    if v_sig.ndim == 1:
        v_sig = np.stack([v_sig, v_sig], axis=1)
    total_samples = len(v_sig)
    dur_s = total_samples / sr

    gain_db = float(args.gain_db)
    target_lufs = max(-45.0, min(-20.0, -19.5 + gain_db))

    with tempfile.TemporaryDirectory(prefix="vbgm_mix_") as td:
        td_p = Path(td)
        bgm_norm = td_p / "bgm_norm.wav"
        fade_out_st = max(0.0, dur_s - float(args.fade_out))
        af_chain = (
            f"equalizer=f=2600:t=q:w=1.2:g=-2.5,"
            f"loudnorm=I={target_lufs:.1f}:TP=-6.0:LRA=8,"
            f"afade=t=in:st=0:d={float(args.fade_in):.2f},"
            f"afade=t=out:st={fade_out_st:.3f}:d={float(args.fade_out):.2f}"
        )
        subprocess.run([
            "ffmpeg", "-y", "-v", "error", "-stream_loop", "-1", "-i", str(bgm_fp),
            "-t", f"{dur_s:.6f}", "-ar", str(sr), "-ac", "2",
            "-af", af_chain, "-c:a", "pcm_f32le", str(bgm_norm),
        ], check=True)

        b_sig, _ = sf.read(bgm_norm, dtype="float32")
        if b_sig.ndim == 1:
            b_sig = np.stack([b_sig, b_sig], axis=1)
        if len(b_sig) < total_samples:
            b_sig = np.pad(b_sig, ((0, total_samples - len(b_sig)), (0, 0)))
        else:
            b_sig = b_sig[:total_samples]

        # 人声包络侧链闪避：讲话段平滑压至 duck_ratio (默认 0.72 = -2.85dB)，气口/留白处自然回升
        v_mono = np.abs(v_sig.mean(axis=1))
        w_fast = max(1, int(0.08 * sr))
        w_smooth = max(1, int(0.18 * sr))
        v_env = np.convolve(v_mono, np.ones(w_fast, dtype=np.float32) / w_fast, mode="same")
        duck = np.where(v_env > 0.012, float(args.duck_ratio), 1.0).astype(np.float32)
        duck = np.convolve(duck, np.ones(w_smooth, dtype=np.float32) / w_smooth, mode="same")

        mix_raw = td_p / "mix_raw.wav"
        sf.write(mix_raw, v_sig + b_sig * duck[:, None], sr, subtype="FLOAT")

        codec_args = ["-c:a", "pcm_s16le"] if out_fp.suffix.lower() == ".wav" else ["-c:a", "libmp3lame", "-b:a", "192k"]
        subprocess.run([
            "ffmpeg", "-y", "-v", "error", "-i", str(mix_raw),
            "-af", "loudnorm=I=-16.0:TP=-1.8:LRA=7,alimiter=limit=0.80:attack=5:release=60:level=disabled",
            "-ar", str(sr), "-ac", "2", *codec_args, str(out_fp),
        ], check=True)

    m = measure_audio(out_fp, fix_perm=True)
    print(
        f"🎚️ 混音完成: {out_fp} | 时长={m['duration_sec']:.2f}s | "
        f"BGM基准={target_lufs:.1f} LUFS (gain_db={gain_db:+.1f}) | "
        f"终混实测={m['ref_lufs']:+.2f} LUFS / {m['true_peak_db']:+.2f} dBTP"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="video-bgm 短视频专属配乐检索、LUFS 校准与人声让位混音工具")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_scan = sub.add_parser("scan", help="检索本地曲库清单或纯器乐文件夹（自动过滤人声目录）")
    p_scan.add_argument("--mood", default="", help="按情绪/配器/名称关键词过滤（如：大提琴、钢琴、吉他）")
    p_scan.add_argument("--bgm-dir", default=DEFAULT_BGM_DIR, help="本地纯器乐根目录（可用环境变量 VIDEO_BGM_DIR）")
    p_scan.add_argument("--catalog", default=DEFAULT_CATALOG, help="可选 bgm_catalog.json 路径（可用环境变量 VIDEO_BGM_CATALOG）")
    p_scan.add_argument("--catalog-only", action="store_true", help="仅列出已标定 LUFS 的 catalog 曲目")
    p_scan.add_argument("--include-vocals", action="store_true", help="包含疑似带人声唱词的曲目（默认过滤）")
    p_scan.add_argument("--json", action="store_true", help="以 JSON 输出")
    p_scan.set_defaults(func=cmd_scan)

    p_meas = sub.add_parser("measure", help="用 ebur128 实测单曲时长、LUFS、真峰值与响度补偿 offset_db")
    p_meas.add_argument("file", help="音频文件路径")
    p_meas.add_argument("--no-chmod", action="store_true", help="不自动修正 0644 读权限")
    p_meas.add_argument("--json", action="store_true", help="以 JSON 输出")
    p_meas.set_defaults(func=cmd_measure)

    p_reg = sub.add_parser("register", help="将新配乐修正权限、实测 LUFS 并幂等注册进 bgm_catalog.json")
    p_reg.add_argument("--file", required=True, help="源音频文件路径")
    p_reg.add_argument("--id", required=True, help="唯一曲目 ID（如 ai_01_cello_piano）")
    p_reg.add_argument("--group", default="AI原创配乐", help="曲库分组名")
    p_reg.add_argument("--name", required=True, help="展示名称")
    p_reg.add_argument("--desc", required=True, help="配器、BPM 与情绪简述")
    p_reg.add_argument("--catalog", default=DEFAULT_CATALOG, help="目标 bgm_catalog.json 路径")
    p_reg.add_argument("--transcode-m4a", action="store_true", help="强制转码为 48kHz 192kbps AAC .m4a 入库")
    p_reg.set_defaults(func=cmd_register)

    p_mix = sub.add_parser("mix-preview", help="生成 2600Hz 人声让位 + 动态闪避 + -16 LUFS 广播级混音轨")
    p_mix.add_argument("--voice", required=True, help="干净人声干声 .wav")
    p_mix.add_argument("--bgm", required=True, help="配乐音频路径")
    p_mix.add_argument("--gain-db", type=float, default=-8.5, help="配乐相对增益 dB（默认 -8.5 => -28.0 LUFS 基准）")
    p_mix.add_argument("--duck-ratio", type=float, default=0.72, help="开口讲话段闪避比例（默认 0.72 = -2.85dB）")
    p_mix.add_argument("--fade-in", type=float, default=0.6, help="片头淡入秒数（默认 0.6s）")
    p_mix.add_argument("--fade-out", type=float, default=1.5, help="片尾淡出秒数（默认 1.5s）")
    p_mix.add_argument("--out", required=True, help="输出混音文件路径（.wav 或 .mp3）")
    p_mix.set_defaults(func=cmd_mix_preview)

    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
