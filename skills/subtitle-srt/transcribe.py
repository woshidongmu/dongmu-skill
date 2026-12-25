#!/usr/bin/env python3
"""Transcribe audio/video files to SRT subtitles using Tencent Cloud ASR,
then re-segment into 口播-style short lines suitable for vertical video.

Pipeline:
  audio file → ffmpeg (normalise to 16kHz mono WAV)
             → Tencent ASR (CreateRecTask + DescribeTaskStatus)
             → cache raw response JSON
             → write raw SRT (Tencent's sentence-by-punctuation chunks)
             → re-segment via segment.py (short lines, substitutions, etc.)
             → write final SRT

Outputs alongside the input (or wherever -o points):
  <name>.srt       — final re-segmented subtitles
  <name>.raw.srt   — Tencent's raw sentence-level output, for comparison
  <name>.json      — cached API response so you can re-run segmentation
                     without paying for another ASR call
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit

# Local module for re-segmentation. Same directory as this file.
sys.path.insert(0, str(Path(__file__).parent))
import segment as segment_mod  # noqa: E402


# Audio formats accepted by Tencent ASR (non-phone engines).
SUPPORTED_INPUT_EXTS = {
    ".wav", ".mp3", ".m4a", ".flv", ".mp4", ".wma", ".3gp",
    ".amr", ".aac", ".ogg", ".opus", ".flac", ".aif", ".aiff",
    ".mov", ".mkv", ".webm",
}

# Tencent base64 inline upload limit is 5 MB (of raw audio bytes).
MAX_INLINE_BYTES = 5 * 1024 * 1024


def load_credentials() -> tuple[str, str]:
    """Read credentials injected into the process environment."""
    sid = os.environ.get("TENCENTCLOUD_SECRET_ID", "").strip()
    skey = os.environ.get("TENCENTCLOUD_SECRET_KEY", "").strip()
    if not sid or not skey:
        print(
            "error: set TENCENTCLOUD_SECRET_ID and TENCENTCLOUD_SECRET_KEY; see README.md",
            file=sys.stderr,
        )
        sys.exit(2)
    return sid, skey


def normalise_audio(src: Path, dst: Path) -> None:
    """Convert any audio/video input to 16kHz mono 16-bit PCM WAV.

    Tencent ASR accepts other formats, but normalising means we always know
    the sample rate (required by the engine) and we strip out video tracks
    so we don't waste bytes on the 5 MB inline upload budget.
    """
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(src),
        "-vn",                # drop any video stream
        "-ac", "1",           # mono
        "-ar", "16000",       # 16kHz
        "-acodec", "pcm_s16le",
        str(dst),
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True)
    except FileNotFoundError:
        print("error: ffmpeg not found on PATH. brew install ffmpeg", file=sys.stderr)
        sys.exit(3)
    except subprocess.CalledProcessError as e:
        print(f"error: ffmpeg failed:\n{e.stderr}", file=sys.stderr)
        sys.exit(4)


def format_timestamp(ms: int) -> str:
    h, ms = divmod(int(ms), 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def submit_and_wait(client, models_mod, *,
                    engine: str, source_type: int, res_text_format: int,
                    data: str | None = None, data_len: int | None = None,
                    url: str | None = None, hotword_id: str | None = None,
                    filter_punc: int = 0) -> object:
    """Create the task and poll until it succeeds or fails.

    Note: ``CreateRecTask`` (录音文件识别) auto-detects the audio format
    from the bytes; unlike ``SentenceRecognition`` it does NOT accept a
    ``VoiceFormat`` parameter."""
    req = models_mod.CreateRecTaskRequest()
    req.EngineModelType = engine
    req.ChannelNum = 1
    req.ResTextFormat = res_text_format
    req.SourceType = source_type
    if hotword_id:
        req.HotwordId = hotword_id
    if filter_punc:
        req.FilterPunc = filter_punc
    if source_type == 1:
        req.Data = data
        req.DataLen = data_len
    else:
        req.Url = url

    resp = client.CreateRecTask(req)
    task_id = resp.Data.TaskId
    print(f"submitted task_id={task_id}", file=sys.stderr, flush=True)

    poll = models_mod.DescribeTaskStatusRequest()
    poll.TaskId = task_id

    started = time.monotonic()
    while time.monotonic() - started < 3 * 60 * 60:
        time.sleep(3)
        waited = int(time.monotonic() - started)
        st = client.DescribeTaskStatus(poll)
        status = st.Data.Status
        status_str = st.Data.StatusStr
        if status == 2:
            print(f"done in ~{waited}s", file=sys.stderr, flush=True)
            return st.Data
        if status == 3:
            print(f"error: Tencent ASR task failed; inspect task_id={task_id} in the service console", file=sys.stderr)
            sys.exit(5)
        print(f"  [{waited:>3}s] status={status_str}", file=sys.stderr, flush=True)
    print(f"error: polling timed out; check task_id={task_id} before submitting again", file=sys.stderr)
    sys.exit(5)


def write_raw_srt(result_detail, out_path: Path) -> int:
    """Write Tencent's sentence-level output verbatim, no re-segmentation."""
    count = 0
    with out_path.open("w", encoding="utf-8") as f:
        for i, seg in enumerate(result_detail, start=1):
            text = (getattr(seg, "FinalSentence", None) or
                    getattr(seg, "SliceSentence", "") or "").strip()
            if not text:
                continue
            start_ms = int(seg.StartMs)
            end_ms = int(seg.EndMs)
            if end_ms <= start_ms:
                end_ms = start_ms + 500
            count += 1
            f.write(f"{count}\n")
            f.write(f"{format_timestamp(start_ms)} --> {format_timestamp(end_ms)}\n")
            f.write(f"{text}\n\n")
    return count


def result_detail_to_sentences(result_detail) -> list[dict]:
    """Convert SDK SentenceDetail objects into the plain-dict shape that
    segment.re_segment expects. Word `OffsetStartMs`/`OffsetEndMs` are
    offsets *within* the sentence, so we add the sentence's StartMs to get
    absolute timestamps."""
    out = []
    for sd in result_detail:
        text = (getattr(sd, "FinalSentence", None) or
                getattr(sd, "SliceSentence", "") or "")
        sent_start = int(getattr(sd, "StartMs", 0) or 0)
        sent_end = int(getattr(sd, "EndMs", 0) or 0)
        words_raw = getattr(sd, "Words", None) or []
        words = []
        for w in words_raw:
            words.append({
                "word": getattr(w, "Word", ""),
                "start_ms": sent_start + int(getattr(w, "OffsetStartMs", 0) or 0),
                "end_ms": sent_start + int(getattr(w, "OffsetEndMs", 0) or 0),
            })
        out.append({
            "text": text,
            "start_ms": sent_start,
            "end_ms": sent_end,
            "words": words,
        })
    return out


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Transcribe audio to 口播-style SRT subtitles via Tencent ASR + re-segmenter."
    )
    parser.add_argument("input", nargs="?", default=None,
                        help="Path to audio/video file, or http(s) URL. "
                             "Optional when --from-cache is given.")
    parser.add_argument(
        "-o", "--output", type=Path,
        help="Final SRT path (default: same name as input, .srt extension). "
             "The .json cache is written to a hidden .cache/ subdir alongside.",
    )
    parser.add_argument(
        "--keep-raw", action="store_true",
        help="Also write <name>.raw.srt (Tencent's pre-segmenter output, "
             "for debugging/comparison). Off by default.",
    )
    parser.add_argument(
        "-e", "--engine", default="16k_zh",
        help=(
            "Engine model: 16k_zh (default, Mandarin), 16k_zh_large "
            "(higher accuracy), 16k_zh_video (tuned for media), "
            "16k_zh-PY (Chinese+English mixed), 16k_en (English), "
            "16k_yue (Cantonese), 16k_ja (Japanese), ..."
        ),
    )
    parser.add_argument("--hotword-id", default=None,
                        help="Tencent hot-word library ID to bias recognition.")
    parser.add_argument("--filter-punc", type=int, default=0,
                        help="1 = drop punctuation, 0 = keep (default).")
    parser.add_argument(
        "--res-text-format", type=int, default=3,
        help=(
            "Tencent ResTextFormat. 3 (default) = word-level data + segment "
            "by punctuation, ideal for subtitles. Use 0 for engines that don't "
            "support 3 (e.g. 16k_multi_lang, 16k_ja, 16k_ko, 16k_vi, 16k_ms, "
            "16k_id, 16k_fil, 16k_th, 16k_pt, 16k_tr, 16k_ar, 16k_es, 16k_hi, "
            "16k_fr, 16k_zh_medical, 16k_de)."
        ),
    )
    parser.add_argument("--region", default="ap-shanghai",
                        help="Tencent Cloud region (default: ap-shanghai).")

    # Re-segmenter tuning
    seg = parser.add_argument_group("re-segmenter")
    seg.add_argument("--no-segment", action="store_true",
                     help="Skip re-segmentation; the .srt = raw Tencent output.")
    seg.add_argument("--keep-punct", action="store_true",
                     help="Don't strip internal punctuation during re-segmentation.")
    seg.add_argument("--no-substitute", action="store_true",
                     help="Skip sensitive-word substitution (e.g. 投资→tz).")
    seg.add_argument("--no-correct", action="store_true",
                     help="Skip ASR error corrections (Anthropic, Agent, Demo, …).")
    seg.add_argument("--target-len", type=int, default=segment_mod.TARGET_LEN_DEFAULT,
                     help=f"Target chars per subtitle line (default {segment_mod.TARGET_LEN_DEFAULT}).")
    seg.add_argument("--max-len", type=int, default=segment_mod.MAX_LEN_DEFAULT,
                     help=f"Soft ceiling chars per line (default {segment_mod.MAX_LEN_DEFAULT}).")
    seg.add_argument("--max-exception", type=int, default=segment_mod.MAX_LEN_EXCEPTION,
                     help=f"Hard cap for rule 1–4 exceptions (default {segment_mod.MAX_LEN_EXCEPTION}).")

    # Cache-only mode (skip ASR)
    parser.add_argument(
        "--from-cache", type=Path, default=None,
        help="Skip ASR; re-segment from a previously-written .json cache. "
             "Useful for iterating on segmentation rules without paying again.",
    )

    args = parser.parse_args()

    # --------- cache replay path ---------
    if args.from_cache:
        cache_path = args.from_cache
        # Allow passing either a direct .json path OR the audio file path
        # (we'll resolve to .cache/<stem>.json next to it).
        if not cache_path.exists():
            alt = cache_path.parent / ".cache" / (cache_path.stem + ".json")
            if alt.exists():
                cache_path = alt
            else:
                print(f"error: cache not found: {cache_path}", file=sys.stderr)
                return 2
        # Default output: SRT next to the audio file (one level up from .cache/).
        if args.output:
            out_path = args.output
        elif cache_path.parent.name == ".cache":
            out_path = cache_path.parent.parent / (cache_path.stem + ".srt")
        else:
            out_path = cache_path.with_suffix(".srt")
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
        sentences = segment_mod.parse_cache(cache)

        # Write raw SRT only if explicitly requested.
        if args.keep_raw or args.no_segment:
            raw_path = out_path.with_suffix(".raw.srt")
            with raw_path.open("w", encoding="utf-8") as f:
                for i, sd in enumerate(sentences, start=1):
                    txt = sd["text"].strip()
                    if not txt:
                        continue
                    start_ms = sd["start_ms"]
                    end_ms = sd["end_ms"] if sd["end_ms"] > start_ms else start_ms + 500
                    f.write(f"{i}\n{format_timestamp(start_ms)} --> {format_timestamp(end_ms)}\n{txt}\n\n")
            if args.keep_raw:
                print(f"wrote raw SRT: {raw_path}", file=sys.stderr)

        if args.no_segment:
            out_path.write_text(raw_path.read_text(encoding="utf-8"), encoding="utf-8")
        else:
            subs = [] if args.no_substitute else segment_mod.load_substitutions()
            corrs = ({"unconditional": [], "contextual": [],
                      "number_normalization": {"rules": []}}
                     if args.no_correct else segment_mod.load_corrections())
            dur_ms = segment_mod.audio_duration_from_cache(cache)
            chunks, report = segment_mod.re_segment(
                sentences,
                target=args.target_len,
                max_len=args.max_len,
                max_exception=args.max_exception,
                substitutions=subs,
                corrections=corrs,
                strip_punct=not args.keep_punct,
                audio_duration_ms=dur_ms,
                return_report=True,
            )
            n = segment_mod.write_srt(chunks, out_path)
            print(f"wrote re-segmented SRT: {out_path} ({n} lines)", file=sys.stderr)
            segment_mod.print_qa_report(report)
        print(str(out_path))
        return 0

    # --------- normal ASR path ---------
    if not args.input:
        print("error: input file/URL is required (or use --from-cache)",
              file=sys.stderr)
        return 2

    try:
        from tencentcloud.common import credential
        from tencentcloud.common.exception.tencent_cloud_sdk_exception import TencentCloudSDKException
        from tencentcloud.common.profile.client_profile import ClientProfile
        from tencentcloud.common.profile.http_profile import HttpProfile
        from tencentcloud.asr.v20190614 import asr_client, models as asr_models
    except ImportError:
        print(
            "error: tencentcloud-sdk-python is not installed in this Python env.\n"
            "Activate the skill venv or run: pip install tencentcloud-sdk-python-asr",
            file=sys.stderr,
        )
        return 3

    sid, skey = load_credentials()

    is_url = args.input.lower().startswith(("http://", "https://"))
    if is_url:
        url = args.input
        try:
            parts = urlsplit(url)
            if not parts.hostname or parts.username or parts.password:
                raise ValueError("invalid URL")
        except ValueError:
            print("error: input must be an HTTP(S) media URL without embedded login information", file=sys.stderr)
            return 2
        name = Path(unquote(parts.path.rsplit("/", 1)[-1])).name or "subtitle"
        out_path = args.output or Path(name).with_suffix(".srt")
        source_type = 0
        data, data_len = None, None
        print("input: media URL", file=sys.stderr)
    else:
        src = Path(args.input).expanduser()
        if not src.exists():
            print(f"error: input file not found: {src}", file=sys.stderr)
            return 2
        if src.suffix.lower() not in SUPPORTED_INPUT_EXTS:
            print(f"warn: unusual extension {src.suffix}, trying anyway",
                  file=sys.stderr)

        out_path = args.output or src.with_suffix(".srt")
        source_type = 1

        # Try sending the source file directly if it's already a compressed
        # format Tencent ASR accepts and fits within the 5 MB inline limit.
        # This avoids ffmpeg-to-WAV blowing small MP3s (2 MB) into giant
        # PCM (12 MB) that won't fit inline. Falls back to normalising for
        # everything else.
        DIRECT_FORMATS = {".mp3": "mp3", ".m4a": "m4a", ".aac": "aac",
                          ".flac": "flac", ".wav": "wav", ".ogg": "ogg",
                          ".opus": "opus"}
        ext = src.suffix.lower()
        src_size = src.stat().st_size

        if ext in DIRECT_FORMATS and src_size <= MAX_INLINE_BYTES:
            print(f"sending {src.name} directly ({src_size / 1e6:.2f} MB {DIRECT_FORMATS[ext]})",
                  file=sys.stderr, flush=True)
            audio_bytes = src.read_bytes()
            data = base64.b64encode(audio_bytes).decode("ascii")
            data_len = len(audio_bytes)
            url = None
        else:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                normalised = Path(tmp.name)
            try:
                print(f"normalising {src.name} -> 16kHz mono wav ...",
                      file=sys.stderr, flush=True)
                normalise_audio(src, normalised)
                audio_bytes = normalised.read_bytes()
                size_mb = len(audio_bytes) / (1024 * 1024)
                print(f"normalised size: {size_mb:.2f} MB", file=sys.stderr)

                if len(audio_bytes) > MAX_INLINE_BYTES:
                    print(
                        f"error: normalised audio is {size_mb:.1f} MB, exceeds "
                        f"Tencent's 5 MB inline upload limit.\n"
                        f"Source file {src.name} ({src_size / 1e6:.1f} MB, {ext}) "
                        f"wasn't sent directly because its format / size disqualified it.\n"
                        f"For larger files, upload to a public URL (or Tencent COS) "
                        f"and pass the URL as input instead of a local path.",
                        file=sys.stderr,
                    )
                    return 6

                data = base64.b64encode(audio_bytes).decode("ascii")
                data_len = len(audio_bytes)
                url = None
            finally:
                try:
                    normalised.unlink()
                except OSError:
                    pass

    cred = credential.Credential(sid, skey)
    http_profile = HttpProfile()
    http_profile.endpoint = "asr.tencentcloudapi.com"
    client_profile = ClientProfile()
    client_profile.httpProfile = http_profile
    client = asr_client.AsrClient(cred, args.region, client_profile)

    print(f"engine={args.engine} region={args.region}", file=sys.stderr, flush=True)
    try:
        data_obj = submit_and_wait(
            client, asr_models,
            engine=args.engine,
            source_type=source_type,
            res_text_format=args.res_text_format,
            data=data, data_len=data_len, url=url,
            hotword_id=args.hotword_id,
            filter_punc=args.filter_punc,
        )
    except TencentCloudSDKException as error:
        print(f"error: Tencent ASR {error.get_code()} (request_id={error.get_request_id()})", file=sys.stderr)
        return 5

    # ---- Persist raw response to JSON cache ----
    # Cache goes into a hidden .cache/ subdir alongside the audio file so the
    # user only sees the final .srt deliverable in the main dir. --from-cache
    # auto-discovers files in this location.
    cache_dir = out_path.parent / ".cache"
    cache_dir.mkdir(exist_ok=True)
    cache_path = cache_dir / (out_path.stem + ".json")
    try:
        cache_json = data_obj.to_json_string(indent=2)
        cache_path.write_text(cache_json, encoding="utf-8")
    except Exception as e:
        print(f"warn: failed to cache response: {e}", file=sys.stderr)

    result_detail = getattr(data_obj, "ResultDetail", None) or []
    if not result_detail:
        flat = (getattr(data_obj, "Result", "") or "").strip()
        if not flat:
            print("error: API returned no recognition result", file=sys.stderr)
            return 7
        print("warn: no per-sentence timestamps returned, writing single block",
              file=sys.stderr)
        audio_dur_ms = segment_mod.audio_duration_ms(getattr(data_obj, "AudioDuration", None))
        if not audio_dur_ms:
            print("error: no timestamps or audio duration returned", file=sys.stderr)
            return 7
        with out_path.open("w", encoding="utf-8") as f:
            f.write(f"1\n{format_timestamp(0)} --> {format_timestamp(audio_dur_ms)}\n{flat}\n")
        print(str(out_path))
        return 0

    # ---- Raw SRT (only when explicitly requested or needed for --no-segment) ----
    raw_path = out_path.with_suffix(".raw.srt")
    if args.keep_raw or args.no_segment:
        raw_count = write_raw_srt(result_detail, raw_path)
        if args.keep_raw:
            print(f"wrote raw SRT: {raw_path} ({raw_count} lines)", file=sys.stderr)

    # ---- Re-segmented SRT ----
    if args.no_segment:
        out_path.write_text(raw_path.read_text(encoding="utf-8"), encoding="utf-8")
        print(f"wrote (raw, no segmentation): {out_path}", file=sys.stderr)
    else:
        sentences = result_detail_to_sentences(result_detail)
        subs = [] if args.no_substitute else segment_mod.load_substitutions()
        corrs = ({"unconditional": [], "contextual": [],
                  "number_normalization": {"rules": []}}
                 if args.no_correct else segment_mod.load_corrections())
        dur_ms = segment_mod.audio_duration_ms(getattr(data_obj, "AudioDuration", None))
        chunks, report = segment_mod.re_segment(
            sentences,
            target=args.target_len,
            max_len=args.max_len,
            max_exception=args.max_exception,
            substitutions=subs,
            corrections=corrs,
            strip_punct=not args.keep_punct,
            audio_duration_ms=dur_ms,
            return_report=True,
        )
        n = segment_mod.write_srt(chunks, out_path)
        print(f"wrote re-segmented SRT: {out_path} ({n} lines)", file=sys.stderr)
        # Stream a preview to stderr so the user sees the result live.
        for c in chunks[:30]:
            print(f"  [{format_timestamp(c['start_ms'])}] {c['text']}",
                  file=sys.stderr)
        if len(chunks) > 30:
            print(f"  ... and {len(chunks) - 30} more", file=sys.stderr)
        segment_mod.print_qa_report(report)

    print(str(out_path))  # stdout = final output path
    return 0


if __name__ == "__main__":
    sys.exit(main())
