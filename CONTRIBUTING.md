# Contributing to vertical-video-qa

Thanks for contributing to `vertical-video-qa`!

## Development Setup

```bash
git clone https://github.com/gdocgdoc2/vertical-video-qa.git
cd vertical-video-qa
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

Make sure `ffmpeg` and `ffprobe` are installed and available on your `PATH`.

## Running Checks Locally

```bash
ruff check src tests
pytest --cov=vertical_video_qa
python -m build
```
