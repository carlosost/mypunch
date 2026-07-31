"""Ingest service tests — mirrors features/ingest_hls.feature scan scenarios.

Uses in-memory repositories obtained through the SAME factories production uses
(no session argument → in-memory branch)."""
from __future__ import annotations

from src.repositories.job_repository import get_job_repository
from src.repositories.video_repository import get_video_repository
from src.services.ingest import scan_inbox, title_from_filename


def test_new_mp4_is_registered_and_queued(inbox):
    (inbox / "jab-cross-drill.mp4").write_bytes(b"x")
    videos, jobs = get_video_repository(), get_job_repository()

    result = scan_inbox(str(inbox), videos, jobs)

    assert len(result.registered) == 1 and result.skipped == 0
    video = videos.find_by_source_filename("jab-cross-drill.mp4")
    assert video is not None
    assert video.title == "Jab Cross Drill"
    assert video.status == "pending"
    assert jobs.has_pending_for_video(video.id)


def test_rescan_is_idempotent(inbox):
    (inbox / "jab-cross-drill.mp4").write_bytes(b"x")
    videos, jobs = get_video_repository(), get_job_repository()

    scan_inbox(str(inbox), videos, jobs)
    result = scan_inbox(str(inbox), videos, jobs)

    assert len(result.registered) == 0 and result.skipped == 1
    assert len(videos.list_all()) == 1


def test_mov_files_are_registered(inbox):
    # iPhone/QuickTime clips (ADR-002 amendment) — extension match is case-insensitive.
    (inbox / "1.1. Manopla combo 1.MOV").write_bytes(b"x")
    videos, jobs = get_video_repository(), get_job_repository()

    result = scan_inbox(str(inbox), videos, jobs)

    assert len(result.registered) == 1
    assert result.registered[0].title == "1.1. Manopla Combo 1"


def test_non_video_files_are_ignored(inbox):
    (inbox / "notes.txt").write_text("keep your hands up")
    videos, jobs = get_video_repository(), get_job_repository()

    result = scan_inbox(str(inbox), videos, jobs)

    assert result.registered == [] and result.skipped == 0
    assert videos.list_all() == []


def test_missing_inbox_dir_is_graceful():
    videos, jobs = get_video_repository(), get_job_repository()
    result = scan_inbox("/nowhere/inbox", videos, jobs)
    assert result.registered == [] and result.skipped == 0


def test_title_from_filename():
    assert title_from_filename("footwork_ladder-2.mp4") == "Footwork Ladder 2"
