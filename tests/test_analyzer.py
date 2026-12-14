"""Unit and end-to-end FFmpeg tests for vertical-video-qa."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from vertical_video_qa.analyzer import QAConfig, audit_video, detect_letterbox_frame, parse_ratio
from vertical_video_qa.cli import main

FFMPEG = shutil.which("ffmpeg")


def _run_ffmpeg(args: list[str]) -> None:
    assert FFMPEG is not None, "ffmpeg must be installed to run video tests"
    res = subprocess.run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", *args], check=False)
    assert res.returncode == 0, f"ffmpeg failed with args: {args}"


def test_parse_ratio() -> None:
    assert parse_ratio("1:1") == pytest.approx(1.0)
    assert parse_ratio("9:16") == pytest.approx(0.5625)
    assert parse_ratio("30000/1001") == pytest.approx(29.97, rel=1e-3)
    assert parse_ratio("N/A") is None
    assert parse_ratio("") is None


def test_detect_letterbox_frame() -> None:
    # Full colorful frame -> 0% border
    clean = np.full((200, 100), 128, dtype=np.float32)
    rep_clean = detect_letterbox_frame(clean)
    assert rep_clean["border_ratio"] == 0.0

    # 20% top + 20% bottom black bars -> 0.40 border ratio
    letterboxed = np.full((200, 100), 128, dtype=np.float32)
    letterboxed[:40, :] = 0.0
    letterboxed[-40:, :] = 0.0
    rep_lb = detect_letterbox_frame(letterboxed)
    assert rep_lb["tb_ratio"] == pytest.approx(0.4, abs=0.02)
    assert rep_lb["border_ratio"] == pytest.approx(0.4, abs=0.02)


@pytest.mark.skipif(FFMPEG is None, reason="ffmpeg not available")
def test_clean_vertical_video_passes(tmp_path: Path) -> None:
    vid = tmp_path / "good_reel.mp4"
    # 1080x1920 30fps testsrc2 + continuous -14 LUFS audio
    _run_ffmpeg(
        [
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=1080x1920:rate=30:duration=3",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=3",
            "-af",
            "loudnorm=I=-14:TP=-1.0:LRA=7",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-shortest",
            str(vid),
        ]
    )

    sheets_dir = tmp_path / "sheets"
    report = audit_video(vid, QAConfig(contact_sheet_dir=sheets_dir))
    assert report.passed is True, [c.message for c in report.checks if not c.passed]
    assert report.width == 1080
    assert report.height == 1920
    assert report.contact_sheet_path is not None
    assert Path(report.contact_sheet_path).exists()


@pytest.mark.skipif(FFMPEG is None, reason="ffmpeg not available")
def test_broken_vertical_video_fails_geometry_silence_and_letterbox(tmp_path: Path) -> None:
    vid = tmp_path / "bad_video.mp4"
    # Wrong resolution (720x1280), 25% black letterbox top/bottom, and dead silence in the middle
    _run_ffmpeg(
        [
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=720x640:rate=24:duration=3",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=48000:cl=stereo:d=3",
            "-vf",
            "pad=720:1280:0:320:black",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(vid),
        ]
    )

    report = audit_video(vid)
    assert report.passed is False
    by_id = {c.id: c for c in report.checks}
    assert by_id["aspect-geometry"].passed is False
    assert by_id["loudness-r128"].passed is False
    assert by_id["dead-silence"].passed is False
    assert by_id["letterbox-bars"].passed is False


@pytest.mark.skipif(FFMPEG is None, reason="ffmpeg not available")
def test_cli_json_and_markdown_outputs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    vid = tmp_path / "clip.mp4"
    _run_ffmpeg(
        [
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=1080x1920:rate=30:duration=2",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=2",
            "-af",
            "loudnorm=I=-14:TP=-1.0:LRA=7",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(vid),
        ]
    )

    json_out = tmp_path / "report.json"
    md_out = tmp_path / "report.md"
    rc = main(
        [
            str(vid),
            "--json-out",
            str(json_out),
            "--md-out",
            str(md_out),
            "--format",
            "json",
        ]
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "PASS"
    assert json_out.exists()
    assert md_out.exists()

    assert main([str(tmp_path / "does-not-exist.mp4")]) == 2
