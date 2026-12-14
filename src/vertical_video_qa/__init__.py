"""vertical-video-qa: Short-form 9:16 vertical video pre-flight QA CLI powered by FFmpeg."""

from vertical_video_qa.analyzer import QAConfig, audit_path, audit_video
from vertical_video_qa.models import BatchReport, CheckResult, VideoReport

__all__ = [
    "BatchReport",
    "CheckResult",
    "QAConfig",
    "VideoReport",
    "audit_path",
    "audit_video",
    "__version__",
]

__version__ = "0.2.0"
