"""JSON, Markdown, and terminal formatters for vertical-video-qa."""

from __future__ import annotations

import json
from pathlib import Path

from vertical_video_qa.models import BatchReport


def render_json(report: BatchReport) -> str:
    return json.dumps(report.to_dict(), indent=2, ensure_ascii=False)


def render_markdown(report: BatchReport) -> str:
    lines: list[str] = [
        f"# Vertical Video QA — `{report.status}`",
        "",
        f"- **Target:** `{report.target}`",
        f"- **Timestamp (UTC):** `{report.timestamp_utc}`",
        f"- **Videos Audited:** `{len(report.videos)}`",
        "",
    ]
    for vid in report.videos:
        lines.append(f"## `{vid.file}` — {vid.status}")
        lines.append("")
        lines.append("| Check | Status | Details |")
        lines.append("|---|---|---|")
        for chk in vid.checks:
            icon = "PASS" if chk.passed else ("WARN" if chk.severity == "warning" else "FAIL")
            msg = chk.message.replace("|", "\\|")
            lines.append(f"| {chk.name} | `{icon}` | {msg} |")
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def render_terminal(report: BatchReport) -> str:
    lines: list[str] = [
        f"vertical-video-qa | {report.status} | target={report.target}",
        f"videos={len(report.videos)} | passed={sum(1 for v in report.videos if v.passed)}",
        "",
    ]
    for vid in report.videos:
        lines.append(f"[{vid.file}] {vid.status}")
        for chk in vid.checks:
            tag = "PASS" if chk.passed else ("WARN" if chk.severity == "warning" else "FAIL")
            lines.append(f"  - [{tag}] {chk.name}: {chk.message}")
        if vid.contact_sheet_path:
            lines.append(f"  - contact_sheet: {vid.contact_sheet_path}")
        lines.append("")
    return "\n".join(lines).strip()


def write_outputs(
    report: BatchReport,
    *,
    json_out: Path | None = None,
    md_out: Path | None = None,
) -> None:
    if json_out is not None:
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(render_json(report), encoding="utf-8")
    if md_out is not None:
        md_out.parent.mkdir(parents=True, exist_ok=True)
        md_out.write_text(render_markdown(report), encoding="utf-8")
