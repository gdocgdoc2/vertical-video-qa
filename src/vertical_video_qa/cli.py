"""Command-line interface for vertical-video-qa."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from vertical_video_qa import __version__
from vertical_video_qa.analyzer import QAConfig, audit_path
from vertical_video_qa.reporters import render_json, render_markdown, render_terminal, write_outputs


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vertical-video-qa",
        description=(
            "Automated pre-flight QA for 9:16 short-form vertical videos "
            "(Reels, YouTube Shorts, TikTok): resolution, SAR/DAR, FPS, EBU R128 LUFS, "
            "dead silence gaps, letterboxing black bars, and visual contact sheets."
        ),
    )
    parser.add_argument(
        "target",
        type=Path,
        help="Path to a video file (.mp4/.mov/.mkv/.webm) or directory of videos.",
    )
    parser.add_argument("--width", type=int, default=1080, help="Expected width (default: 1080).")
    parser.add_argument("--height", type=int, default=1920, help="Expected height (default: 1920).")
    parser.add_argument("--min-fps", type=float, default=23.9, help="Minimum FPS (default: 23.9).")
    parser.add_argument(
        "--min-duration",
        type=float,
        default=1.0,
        help="Minimum duration in seconds (default: 1.0).",
    )
    parser.add_argument(
        "--max-duration",
        type=float,
        default=180.0,
        help="Maximum duration in seconds (default: 180.0).",
    )
    parser.add_argument(
        "--min-lufs",
        type=float,
        default=-18.0,
        help="Minimum integrated loudness in LUFS (default: -18.0).",
    )
    parser.add_argument(
        "--max-lufs",
        type=float,
        default=-10.0,
        help="Maximum integrated loudness in LUFS (default: -10.0).",
    )
    parser.add_argument(
        "--max-true-peak",
        type=float,
        default=-0.3,
        help="Maximum true peak in dBTP (default: -0.3).",
    )
    parser.add_argument(
        "--silence-db",
        type=float,
        default=-38.0,
        help="Silence threshold in dB (default: -38.0).",
    )
    parser.add_argument(
        "--max-silence-sec",
        type=float,
        default=0.25,
        help="Maximum allowed dead-silence duration in seconds (default: 0.25).",
    )
    parser.add_argument(
        "--max-border-ratio",
        type=float,
        default=0.08,
        help="Maximum allowed black-bar border ratio (default: 0.08).",
    )
    parser.add_argument(
        "--allow-silent",
        action="store_true",
        help="Allow videos with no audio track.",
    )
    parser.add_argument(
        "--contact-sheet-dir",
        type=Path,
        default=None,
        help="Directory to write 6-frame visual contact sheet PNGs.",
    )
    parser.add_argument("--json-out", type=Path, default=None, help="Write JSON report to path.")
    parser.add_argument("--md-out", type=Path, default=None, help="Write Markdown report to path.")
    parser.add_argument(
        "--format",
        choices=("text", "json", "markdown"),
        default="text",
        help="Stdout output format (default: text).",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    cfg = QAConfig(
        expected_width=args.width,
        expected_height=args.height,
        min_fps=args.min_fps,
        min_duration_sec=args.min_duration,
        max_duration_sec=args.max_duration,
        min_lufs=args.min_lufs,
        max_lufs=args.max_lufs,
        max_true_peak_dbtp=args.max_true_peak,
        silence_noise_db=args.silence_db,
        max_silence_sec=args.max_silence_sec,
        max_border_ratio=args.max_border_ratio,
        allow_silent=args.allow_silent,
        contact_sheet_dir=args.contact_sheet_dir,
    )

    try:
        report = audit_path(args.target, cfg)
    except Exception as exc:
        print(f"vertical-video-qa error: {exc}", file=sys.stderr)
        return 2

    write_outputs(report, json_out=args.json_out, md_out=args.md_out)

    if args.format == "json":
        print(render_json(report))
    elif args.format == "markdown":
        print(render_markdown(report))
    else:
        print(render_terminal(report))

    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
