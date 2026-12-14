"""FFmpeg/FFprobe video QA analysis engine for 9:16 short-form video."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from vertical_video_qa.models import BatchReport, CheckResult, VideoReport

VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}


@dataclass(slots=True)
class QAConfig:
    """Thresholds and options for vertical video QA checks."""

    expected_width: int = 1080
    expected_height: int = 1920
    expected_sar: float = 1.0
    expected_dar: float = 9.0 / 16.0
    aspect_tolerance: float = 0.015
    min_fps: float = 23.9
    min_duration_sec: float = 1.0
    max_duration_sec: float = 180.0
    min_lufs: float = -18.0
    max_lufs: float = -10.0
    max_true_peak_dbtp: float = -0.3
    silence_noise_db: float = -38.0
    max_silence_sec: float = 0.25
    max_border_ratio: float = 0.08
    sample_frames: int = 6
    allow_silent: bool = False
    contact_sheet_dir: Path | None = None


def parse_ratio(raw: str | None) -> float | None:
    """Parse `W:H`, `N/D`, or float ratio strings into a positive float."""
    if not raw or not isinstance(raw, str):
        return None
    s = raw.strip()
    if not s or s.upper() == "N/A":
        return None
    for sep in (":", "/"):
        if sep in s:
            left, right = s.split(sep, 1)
            try:
                num, den = float(left), float(right)
                return num / den if num > 0 and den > 0 else None
            except ValueError:
                return None
    try:
        val = float(s)
        return val if val > 0 else None
    except ValueError:
        return None


def _leading_true_count(mask: np.ndarray) -> int:
    count = 0
    for val in mask:
        if bool(val):
            count += 1
        else:
            break
    return count


def detect_letterbox_frame(
    gray: np.ndarray,
    *,
    black_mean_max: float = 14.0,
    black_std_max: float = 8.0,
    black_p95_max: float = 26.0,
) -> dict[str, Any]:
    """Detect uniform black letterbox (top/bottom) or pillarbox (left/right) bars on one frame."""
    arr = np.asarray(gray, dtype=np.float32)
    if arr.ndim != 2 or arr.shape[0] < 4 or arr.shape[1] < 4:
        return {"border_ratio": 0.0, "tb_ratio": 0.0, "lr_ratio": 0.0, "is_all_black": False}

    h, w = arr.shape
    is_all_black = bool(float(arr.mean()) < 10.0 and float(arr.std()) < 6.0)
    if is_all_black:
        return {"border_ratio": 0.0, "tb_ratio": 0.0, "lr_ratio": 0.0, "is_all_black": True}

    row_mean = arr.mean(axis=1)
    row_std = arr.std(axis=1)
    row_p95 = np.percentile(arr, 95, axis=1)
    black_rows = (
        (row_mean <= black_mean_max)
        & (row_std <= black_std_max)
        & (row_p95 <= black_p95_max)
    )
    top_rows = _leading_true_count(black_rows)
    bottom_rows = _leading_true_count(black_rows[::-1])
    tb_ratio = round(min(1.0, (top_rows + bottom_rows) / float(h)), 4)

    col_mean = arr.mean(axis=0)
    col_std = arr.std(axis=0)
    col_p95 = np.percentile(arr, 95, axis=0)
    black_cols = (
        (col_mean <= black_mean_max)
        & (col_std <= black_std_max)
        & (col_p95 <= black_p95_max)
    )
    left_cols = _leading_true_count(black_cols)
    right_cols = _leading_true_count(black_cols[::-1])
    lr_ratio = round(min(1.0, (left_cols + right_cols) / float(w)), 4)

    return {
        "border_ratio": round(max(tb_ratio, lr_ratio), 4),
        "tb_ratio": tb_ratio,
        "lr_ratio": lr_ratio,
        "is_all_black": False,
    }


def _parse_silence_spans(stderr: str) -> list[dict[str, float]]:
    spans: list[dict[str, float]] = []
    cur_start: float | None = None
    for line in stderr.splitlines():
        m_start = re.search(r"silence_start:\s*([0-9.]+)", line)
        if m_start:
            cur_start = float(m_start.group(1))
            continue
        m_end = re.search(
            r"silence_end:\s*([0-9.]+)\s*\|\s*silence_duration:\s*([0-9.]+)", line
        )
        if m_end:
            end_s = float(m_end.group(1))
            dur_s = float(m_end.group(2))
            start_s = cur_start if cur_start is not None else max(0.0, end_s - dur_s)
            spans.append(
                {
                    "start_sec": round(start_s, 3),
                    "end_sec": round(end_s, 3),
                    "duration_sec": round(dur_s, 3),
                }
            )
            cur_start = None
    return spans


def _parse_loudnorm_json(stderr: str) -> tuple[float | None, float | None]:
    matches = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", stderr, flags=re.DOTALL)
    if not matches:
        return None, None
    try:
        payload = json.loads(matches[-1])
        raw_i = str(payload.get("input_i", ""))
        raw_tp = str(payload.get("input_tp", ""))
        lufs = None if raw_i.lower() in ("-inf", "inf", "nan", "") else float(raw_i)
        tp = None if raw_tp.lower() in ("-inf", "inf", "nan", "") else float(raw_tp)
        return lufs, tp
    except (ValueError, json.JSONDecodeError):
        return None, None


def _require_tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise RuntimeError(
            f"Required binary '{name}' not found on PATH. Install FFmpeg to run vertical-video-qa."
        )
    return path


def _build_contact_sheet(
    frames: list[tuple[float, Image.Image]],
    *,
    title: str,
    passed: bool,
    out_path: Path,
) -> str:
    thumb_w, thumb_h = 216, 384
    header_h = 44
    footer_h = 26
    cols = max(1, len(frames))
    sheet = Image.new("RGB", (cols * thumb_w, header_h + thumb_h + footer_h), (20, 22, 28))
    draw = ImageDraw.Draw(sheet)

    badge_color = (22, 163, 74) if passed else (220, 38, 38)
    draw.rectangle([10, 10, 76, 34], fill=badge_color)
    draw.text((22, 16), "PASS" if passed else "FAIL", fill=(255, 255, 255))
    draw.text((88, 16), title[:90], fill=(235, 238, 245))

    for idx, (ts, im) in enumerate(frames):
        x0 = idx * thumb_w
        resized = im.convert("RGB").resize((thumb_w - 4, thumb_h - 4), Image.Resampling.LANCZOS)
        sheet.paste(resized, (x0 + 2, header_h + 2))
        draw.text((x0 + 8, header_h + thumb_h + 6), f"t={ts:.2f}s", fill=(190, 196, 210))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG", optimize=True)
    return str(out_path)


def audit_video(video_path: Path, config: QAConfig | None = None) -> VideoReport:
    """Run all deterministic 9:16 pre-flight QA checks on a single video file."""
    cfg = config or QAConfig()
    vp = Path(video_path).resolve()
    if not vp.is_file():
        raise FileNotFoundError(f"Video file not found: {vp}")

    ffprobe = _require_tool("ffprobe")
    ffmpeg = _require_tool("ffmpeg")
    size_bytes = vp.stat().st_size

    probe = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            (
                "format=duration:"
                "stream=index,codec_type,codec_name,width,height,"
                "sample_aspect_ratio,display_aspect_ratio,r_frame_rate,avg_frame_rate"
            ),
            "-of",
            "json",
            str(vp),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if probe.returncode != 0:
        return VideoReport(
            file=vp.name,
            path=str(vp),
            size_bytes=size_bytes,
            duration_sec=None,
            width=None,
            height=None,
            sar=None,
            dar=None,
            fps=None,
            integrated_lufs=None,
            true_peak_dbtp=None,
            silence_spans=[],
            max_border_ratio=0.0,
            contact_sheet_path=None,
            checks=[
                CheckResult(
                    id="ffprobe",
                    name="Container & Streams",
                    passed=False,
                    message=f"ffprobe failed: {probe.stderr.strip()[:160]}",
                )
            ],
        )

    pdata = json.loads(probe.stdout or "{}")
    streams = pdata.get("streams", [])
    vstreams = [s for s in streams if s.get("codec_type") == "video"]
    astreams = [s for s in streams if s.get("codec_type") == "audio"]
    dur = float((pdata.get("format") or {}).get("duration") or 0.0)

    vw = int(vstreams[0].get("width") or 0) if vstreams else None
    vh = int(vstreams[0].get("height") or 0) if vstreams else None
    sar_raw = str(vstreams[0].get("sample_aspect_ratio") or "") if vstreams else None
    dar_raw = str(vstreams[0].get("display_aspect_ratio") or "") if vstreams else None
    fps_raw = (
        str(vstreams[0].get("avg_frame_rate") or vstreams[0].get("r_frame_rate") or "")
        if vstreams
        else None
    )
    fps = parse_ratio(fps_raw)
    if fps is not None:
        fps = round(fps, 3)

    checks: list[CheckResult] = []

    # 1. Streams & duration
    stream_ok = bool(vstreams) and (bool(astreams) or cfg.allow_silent)
    dur_ok = cfg.min_duration_sec <= dur <= cfg.max_duration_sec
    checks.append(
        CheckResult(
            id="streams-duration",
            name="Streams & Duration",
            passed=stream_ok and dur_ok,
            message=(
                f"video={len(vstreams)} audio={len(astreams)} duration={dur:.2f}s"
                if (stream_ok and dur_ok)
                else (
                    f"Stream/duration failure: video={len(vstreams)}, audio={len(astreams)}, "
                    f"duration={dur:.2f}s (allowed {cfg.min_duration_sec}-{cfg.max_duration_sec}s)"
                )
            ),
            details={
                "video_streams": len(vstreams),
                "audio_streams": len(astreams),
                "duration": dur,
            },
        )
    )

    # 2. Resolution & aspect ratio (1080x1920, SAR 1:1, DAR 9:16)
    sar_val = parse_ratio(sar_raw)
    dar_val = parse_ratio(dar_raw)
    if dar_val is None and vw and vh:
        dar_val = vw / float(vh)
    if sar_val is None and vw and vh:
        sar_val = 1.0

    geom_errors: list[str] = []
    if vw != cfg.expected_width or vh != cfg.expected_height:
        geom_errors.append(
            f"resolution={vw}x{vh} (expected {cfg.expected_width}x{cfg.expected_height})"
        )
    if sar_val is None or abs(sar_val - cfg.expected_sar) > cfg.aspect_tolerance:
        geom_errors.append(f"SAR={sar_raw or 'missing'} (expected 1:1)")
    if dar_val is None or abs(dar_val - cfg.expected_dar) > cfg.aspect_tolerance:
        geom_errors.append(f"DAR={dar_raw or 'missing'} (expected 9:16)")

    checks.append(
        CheckResult(
            id="aspect-geometry",
            name="9:16 Geometry & SAR/DAR",
            passed=not geom_errors,
            message=(
                f"{vw}x{vh} SAR={sar_raw or '1:1'} DAR={dar_raw or '9:16'}"
                if not geom_errors
                else "; ".join(geom_errors)
            ),
            details={"width": vw, "height": vh, "sar": sar_raw, "dar": dar_raw},
        )
    )

    # 3. Frame rate
    fps_ok = fps is not None and fps >= cfg.min_fps
    checks.append(
        CheckResult(
            id="fps",
            name="Frame Rate",
            passed=fps_ok,
            message=(
                f"{fps} fps (>= {cfg.min_fps})"
                if fps_ok
                else f"FPS {fps} below minimum {cfg.min_fps}"
            ),
            details={"fps": fps, "min_fps": cfg.min_fps},
        )
    )

    # 4. Audio loudness (EBU R128 LUFS + True Peak) & 5. Dead silence detection
    integrated_lufs: float | None = None
    true_peak_dbtp: float | None = None
    silence_spans: list[dict[str, float]] = []

    if astreams and dur > 0:
        loud_proc = subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-nostdin",
                "-i",
                str(vp),
                "-vn",
                "-af",
                "loudnorm=I=-14:TP=-1.0:LRA=11:print_format=json",
                "-f",
                "null",
                os.devnull,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        integrated_lufs, true_peak_dbtp = _parse_loudnorm_json(loud_proc.stderr)

        lufs_errors: list[str] = []
        if integrated_lufs is None:
            lufs_errors.append("unable to measure integrated LUFS (silent or invalid audio)")
        else:
            if integrated_lufs < cfg.min_lufs or integrated_lufs > cfg.max_lufs:
                lufs_errors.append(
                    f"integrated={integrated_lufs:.1f} LUFS outside "
                    f"[{cfg.min_lufs:.1f}, {cfg.max_lufs:.1f}] LUFS"
                )
        if true_peak_dbtp is not None and true_peak_dbtp > cfg.max_true_peak_dbtp:
            lufs_errors.append(
                f"true_peak={true_peak_dbtp:.1f} dBTP > {cfg.max_true_peak_dbtp:.1f} dBTP"
            )
        checks.append(
            CheckResult(
                id="loudness-r128",
                name="EBU R128 Loudness",
                passed=not lufs_errors,
                message=(
                    f"{integrated_lufs:.1f} LUFS / {true_peak_dbtp:.1f} dBTP"
                    if not lufs_errors
                    and integrated_lufs is not None
                    and true_peak_dbtp is not None
                    else "; ".join(lufs_errors)
                ),
                details={
                    "integrated_lufs": integrated_lufs,
                    "true_peak_dbtp": true_peak_dbtp,
                    "min_lufs": cfg.min_lufs,
                    "max_lufs": cfg.max_lufs,
                    "max_true_peak_dbtp": cfg.max_true_peak_dbtp,
                },
            )
        )

        sil_proc = subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-nostdin",
                "-i",
                str(vp),
                "-vn",
                "-af",
                f"silencedetect=noise={cfg.silence_noise_db}dB:d={cfg.max_silence_sec}",
                "-f",
                "null",
                os.devnull,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        silence_spans = _parse_silence_spans(sil_proc.stderr)
        checks.append(
            CheckResult(
                id="dead-silence",
                name="No Dead Silence",
                passed=len(silence_spans) == 0,
                message=(
                    f"0 dead silence gaps >= {cfg.max_silence_sec}s"
                    if not silence_spans
                    else (
                        f"{len(silence_spans)} silence gap(s) >= {cfg.max_silence_sec}s "
                        f"(first at {silence_spans[0]['start_sec']}s)"
                    )
                ),
                details={"silence_spans": silence_spans},
            )
        )
    elif not cfg.allow_silent:
        checks.append(
            CheckResult(
                id="loudness-r128",
                name="EBU R128 Loudness",
                passed=False,
                message="No audio stream found",
            )
        )

    # 6. Letterboxing / black bars detection + contact sheet sampling
    max_border_ratio = 0.0
    flagged_frames: list[int] = []
    sampled_images: list[tuple[float, Image.Image]] = []

    if vstreams and dur > 0:
        n_samples = max(2, cfg.sample_frames)
        timestamps = [
            max(0.05, min(max(0.05, dur - 0.08), dur * (i + 0.5) / n_samples))
            for i in range(n_samples)
        ]
        with tempfile.TemporaryDirectory(prefix="vvqa_") as tmpdir:
            tmp = Path(tmpdir)
            for idx, ts in enumerate(timestamps, 1):
                frame_file = tmp / f"frame_{idx:02d}.jpg"
                subprocess.run(
                    [
                        ffmpeg,
                        "-y",
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-ss",
                        f"{ts:.3f}",
                        "-i",
                        str(vp),
                        "-frames:v",
                        "1",
                        "-q:v",
                        "3",
                        str(frame_file),
                    ],
                    capture_output=True,
                    check=False,
                )
                if frame_file.exists():
                    with Image.open(frame_file) as im:
                        rgb_copy = im.convert("RGB").copy()
                        gray = np.asarray(im.convert("L"), dtype=np.float32)
                    sampled_images.append((ts, rgb_copy))
                    rep = detect_letterbox_frame(gray)
                    if not rep["is_all_black"]:
                        br = float(rep["border_ratio"])
                        max_border_ratio = max(max_border_ratio, br)
                        if br > cfg.max_border_ratio:
                            flagged_frames.append(idx)

    checks.append(
        CheckResult(
            id="letterbox-bars",
            name="No Letterboxing / Black Bars",
            passed=len(flagged_frames) == 0,
            message=(
                f"Max border ratio {max_border_ratio:.1%} <= {cfg.max_border_ratio:.0%}"
                if not flagged_frames
                else (
                    f"Black bars detected ({max_border_ratio:.1%} > {cfg.max_border_ratio:.0%}) "
                    f"in sample frame(s) {flagged_frames}"
                )
            ),
            details={
                "max_border_ratio": round(max_border_ratio, 4),
                "threshold": cfg.max_border_ratio,
                "flagged_frames": flagged_frames,
            },
        )
    )

    overall_passed = all(c.passed or c.severity == "warning" for c in checks)
    contact_sheet_path: str | None = None
    if cfg.contact_sheet_dir is not None and sampled_images:
        sheet_out = cfg.contact_sheet_dir / f"{vp.stem}_contact_sheet.png"
        contact_sheet_path = _build_contact_sheet(
            sampled_images,
            title=f"{vp.name} ({vw}x{vh}, {dur:.1f}s)",
            passed=overall_passed,
            out_path=sheet_out,
        )

    return VideoReport(
        file=vp.name,
        path=str(vp),
        size_bytes=size_bytes,
        duration_sec=round(dur, 3),
        width=vw,
        height=vh,
        sar=sar_raw,
        dar=dar_raw,
        fps=fps,
        integrated_lufs=round(integrated_lufs, 2) if integrated_lufs is not None else None,
        true_peak_dbtp=round(true_peak_dbtp, 2) if true_peak_dbtp is not None else None,
        silence_spans=silence_spans,
        max_border_ratio=round(max_border_ratio, 4),
        contact_sheet_path=contact_sheet_path,
        checks=checks,
    )


def audit_path(target: Path | str, config: QAConfig | None = None) -> BatchReport:
    """Audit a single video file or all video files inside a directory."""
    p = Path(target).resolve()
    if not p.exists():
        raise FileNotFoundError(f"Target path does not exist: {p}")

    if p.is_dir():
        files = sorted(
            f for f in p.iterdir() if f.is_file() and f.suffix.lower() in VIDEO_EXTENSIONS
        )
        if not files:
            raise FileNotFoundError(f"No supported video files found in directory: {p}")
    else:
        files = [p]

    reports = [audit_video(f, config) for f in files]
    return BatchReport(
        target=str(target),
        timestamp_utc=datetime.now(timezone.utc).isoformat(),
        videos=reports,
    )
