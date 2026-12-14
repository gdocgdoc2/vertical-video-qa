"""Structured data models for vertical video QA reports."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(slots=True)
class CheckResult:
    """Outcome of a single deterministic video QA check."""

    id: str
    name: str
    passed: bool
    severity: str = "error"  # "error" | "warning"
    message: str = ""
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class VideoReport:
    """QA results for a single video file."""

    file: str
    path: str
    size_bytes: int
    duration_sec: float | None
    width: int | None
    height: int | None
    sar: str | None
    dar: str | None
    fps: float | None
    integrated_lufs: float | None
    true_peak_dbtp: float | None
    silence_spans: list[dict[str, float]]
    max_border_ratio: float
    contact_sheet_path: str | None
    checks: list[CheckResult] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(c.passed or c.severity == "warning" for c in self.checks)

    @property
    def status(self) -> str:
        return "PASS" if self.passed else "FAIL"

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["passed"] = self.passed
        data["status"] = self.status
        return data


@dataclass(slots=True)
class BatchReport:
    """Top-level report across one or more audited video files."""

    target: str
    timestamp_utc: str
    videos: list[VideoReport]

    @property
    def passed(self) -> bool:
        return bool(self.videos) and all(v.passed for v in self.videos)

    @property
    def status(self) -> str:
        return "PASS" if self.passed else "FAIL"

    def to_dict(self) -> dict[str, Any]:
        passed_count = sum(1 for v in self.videos if v.passed)
        failed_count = len(self.videos) - passed_count
        return {
            "status": self.status,
            "passed": self.passed,
            "target": self.target,
            "timestamp_utc": self.timestamp_utc,
            "summary": {
                "total_videos": len(self.videos),
                "passed_videos": passed_count,
                "failed_videos": failed_count,
            },
            "videos": [v.to_dict() for v in self.videos],
        }
