# vertical-video-qa

[![CI](https://github.com/gdocgdoc2/vertical-video-qa/actions/workflows/ci.yml/badge.svg)](https://github.com/gdocgdoc2/vertical-video-qa/actions/workflows/ci.yml)
[![PyPI version](https://img.shields.io/pypi/v/vertical-video-qa.svg)](https://pypi.org/project/vertical-video-qa/)
[![Python versions](https://img.shields.io/pypi/pyversions/vertical-video-qa.svg)](https://pypi.org/project/vertical-video-qa/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

Automated pre-flight QA CLI and GitHub Action for **9:16 vertical short-form videos** (Instagram Reels, YouTube Shorts, TikTok, and Meta video pipelines), powered by FFmpeg.

Catch broken renders before publishing or uploading:
- **Exact 9:16 geometry** (`1080x1920`, `SAR 1:1`, `DAR 9:16` — catches stretched exports)
- **Frame rate & stream integrity** (`>= 23.9 fps`, video + audio streams, duration bounds)
- **EBU R128 loudness & true peak** (integrated LUFS window + true peak dBTP guard)
- **Dead-silence detection** (flags muted gaps `>= 0.25s` below `-38 dB`)
- **Letterboxing & pillarbox black-bar detection** (samples frames across the timeline and catches black borders `> 8%`)
- **6-frame visual contact sheet PNG** (`--contact-sheet-dir`) + **JSON & Markdown reports**

---

## Requirements

- Python `>= 3.10`
- `ffmpeg` and `ffprobe` available on `PATH`

## Installation

```bash
pip install vertical-video-qa
```

## Quick Start (CLI)

Audit a single 9:16 video and generate a contact sheet plus JSON/Markdown reports:

```bash
vertical-video-qa ./exports/reel_01.mp4 \
  --contact-sheet-dir ./qa-sheets \
  --json-out ./qa-report.json \
  --md-out ./qa-report.md
```

Audit an entire folder of rendered shorts:

```bash
vertical-video-qa ./exports/ \
  --min-lufs -17.0 \
  --max-lufs -11.0 \
  --max-silence-sec 0.25 \
  --contact-sheet-dir ./qa-sheets
```

### Exit Codes

| Exit Code | Meaning |
|---|---|
| `0` | All videos passed every blocking check |
| `1` | One or more videos failed QA |
| `2` | Missing file, missing `ffmpeg`, or invalid CLI usage |

---

## Sample CLI Output

```text
vertical-video-qa | PASS | target=exports/reel_01.mp4
videos=1 | passed=1

[reel_01.mp4] PASS
  - [PASS] Streams & Duration: video=1 audio=1 duration=28.40s
  - [PASS] 9:16 Geometry & SAR/DAR: 1080x1920 SAR=1:1 DAR=9:16
  - [PASS] Frame Rate: 30.0 fps (>= 23.9)
  - [PASS] EBU R128 Loudness: -14.2 LUFS / -1.1 dBTP
  - [PASS] No Dead Silence: 0 dead silence gaps >= 0.25s
  - [PASS] No Letterboxing / Black Bars: Max border ratio 0.0% <= 8%
  - contact_sheet: qa-sheets/reel_01_contact_sheet.png
```

---

## GitHub Action Usage

```yaml
name: Video Pre-Flight QA

on: [push, pull_request]

jobs:
  video-qa:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - name: Run 9:16 Video Pre-Flight QA
        uses: gdocgdoc2/vertical-video-qa@v0.2.0
        with:
          target: "./renders"
          min-lufs: "-18.0"
          max-lufs: "-10.0"
          max-silence-sec: "0.25"
          contact-sheet-dir: "video-qa-sheets"
```

---

## Checks Reference

| Check ID | What It Verifies | Default Threshold |
|---|---|---|
| `streams-duration` | Video + audio streams present, duration within bounds | `1.0s – 180.0s` |
| `aspect-geometry` | Resolution, `SAR`, and `DAR` match vertical 9:16 | `1080x1920`, `SAR 1:1`, `DAR 9:16` |
| `fps` | Video frame rate | `>= 23.9 fps` |
| `loudness-r128` | EBU R128 integrated loudness and true peak | `-18.0` to `-10.0 LUFS`, `<= -0.3 dBTP` |
| `dead-silence` | Zero dead-air gaps on audio track | `0` gaps `>= 0.25s` below `-38 dB` |
| `letterbox-bars` | No top/bottom or left/right black bars | Border ratio `<= 8%` |

---

## Python API

```python
from pathlib import Path
from vertical_video_qa import QAConfig, audit_video

report = audit_video(
    Path("exports/reel_01.mp4"),
    QAConfig(contact_sheet_dir=Path("qa-sheets")),
)
assert report.passed, report.to_dict()
```

---

## Contributing

Contributions are welcome! See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT — see [LICENSE](LICENSE).
