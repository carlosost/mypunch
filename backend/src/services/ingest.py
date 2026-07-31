"""Inbox scan service (ADR-002): register pre-placed video files, enqueue jobs.

Pure orchestration over repository interfaces — no ORM, no filesystem semantics
beyond listing the inbox (which IS this service's contract: the inbox is a local
read-only mount by definition, not an abstract store).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from ..models import Video, VideoStatus
from ..observability import log
from ..repositories.job_repository import JobRepository
from ..repositories.video_repository import VideoRepository

logger = logging.getLogger(__name__)

# Container formats FFmpeg reliably decodes; .mov covers iPhone/QuickTime clips.
# (ADR-002, amended 2026-07-31.) The transcoder normalizes everything to HLS
# anyway, so accepting more inputs costs nothing downstream.
ACCEPTED_EXTENSIONS = {".mp4", ".mov", ".m4v"}


@dataclass
class ScanResult:
    registered: list[Video] = field(default_factory=list)
    skipped: int = 0


def title_from_filename(filename: str) -> str:
    """'jab-cross_drill 2.mp4' -> 'Jab Cross Drill 2'."""
    stem = Path(filename).stem.replace("-", " ").replace("_", " ")
    return " ".join(w.capitalize() for w in stem.split())


def scan_inbox(
    inbox_dir: str, videos: VideoRepository, jobs: JobRepository
) -> ScanResult:
    """Idempotent: unknown video files are registered + queued; known ones skipped."""
    result = ScanResult()
    inbox = Path(inbox_dir)
    if not inbox.is_dir():
        log(logger, logging.WARNING, "inbox_missing", inbox_dir=inbox_dir)
        return result

    for entry in sorted(inbox.iterdir()):
        if not entry.is_file() or entry.suffix.lower() not in ACCEPTED_EXTENSIONS:
            continue
        if videos.find_by_source_filename(entry.name) is not None:
            result.skipped += 1
            continue
        video = videos.add(
            Video(
                title=title_from_filename(entry.name),
                source_filename=entry.name,
                status=VideoStatus.PENDING.value,
            )
        )
        jobs.enqueue(video.id)
        result.registered.append(video)
        log(logger, logging.INFO, "video_registered",
            video_id=str(video.id), source_filename=entry.name)
    return result
