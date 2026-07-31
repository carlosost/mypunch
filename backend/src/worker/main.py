"""FFmpeg worker (ADR-003/ADR-004): claim → transcode → record outcome.

=== What this program is (for newcomers) ===
This is NOT part of the web server. It's a separate long-running Python
process (its own Docker container) whose whole life is a loop:

    forever:
        is there a queued transcode job in the database?
        yes → run FFmpeg on that video, save the HLS output, record the result
        no  → sleep a couple of seconds, look again

Why a separate process? Transcoding a video takes minutes of heavy CPU. If the
API did it inside a request, the phone would sit waiting on a frozen HTTP call
and the server couldn't serve anything else. Instead the API just inserts a
"job" row (fast) and this worker picks it up whenever it can. The database
table acts as the queue between them (ADR-003).

`process_one` is the single production entry point AND the tested entry point
(AP-11 — no parallel abstraction). All collaborators come from factories, so
the deterministic tests patch `get_session_factory` / `get_transcoder_provider`
only (AP-02). Failures are recorded on the job, never swallowed (AP-09).
"""
from __future__ import annotations

import logging
import time
from pathlib import Path

from ..config import get_settings
from ..db import get_session_factory
from ..models import TranscodeJob, VideoStatus
from ..observability import configure_logging, log, new_trace_id, set_trace_id
from ..providers.transcoder.base import TranscodeError
from ..providers.transcoder.factory import get_transcoder_provider
from ..repositories.job_repository import get_job_repository
from ..repositories.video_repository import get_video_repository

logger = logging.getLogger(__name__)


def process_one() -> bool:
    """Claim and process at most one queued job. Returns True if a job was processed.

    The work is split into three phases with SEPARATE database transactions.
    That's deliberate: phase 2 (FFmpeg) can take minutes, and holding a DB
    transaction open that long is a classic mistake — it blocks other queries
    and can time out. So: short transaction, long work, short transaction.
    """
    session_factory = get_session_factory()
    settings = get_settings()

    # --- Phase 1: CLAIM (own transaction) -----------------------------------
    # Mark the job RUNNING and commit immediately, so other workers see it's
    # taken, and so the status survives even if the transcode crashes.
    with session_factory() as session:
        job = get_job_repository(session).claim_next()
        if job is None:
            session.commit()
            return False  # queue is empty — caller will sleep and retry
        video = get_video_repository(session).get(job.video_id)
        if video is None:
            # Defensive: a job pointing at a deleted video. Record and move on.
            get_job_repository(session).mark_failed(job, "video row missing")
            session.commit()
            return True
        video.status = VideoStatus.TRANSCODING.value
        # Copy plain values out of the ORM objects BEFORE the session closes —
        # after commit/close, lazy attribute access on them is unreliable.
        job_id, video_id = job.id, video.id
        source_path = str(Path(settings.inbox_dir) / video.source_filename)
        session.commit()

    # Give this job its own trace id so all its log lines correlate (§4.1).
    set_trace_id(new_trace_id())
    log(logger, logging.INFO, "transcode_started", job_id=job_id, video_id=str(video_id))

    # --- Phase 2: TRANSCODE (no DB transaction open) ------------------------
    # We don't call FFmpeg directly — we call the TranscoderProvider interface
    # (ADR-001). Locally that's a subprocess; on AWS it would be MediaConvert.
    error: str | None = None
    output = None
    try:
        output = get_transcoder_provider().transcode_to_hls(
            source_path=source_path, output_prefix=f"hls/{video_id}"
        )
    except TranscodeError as exc:
        error = str(exc)
    except Exception as exc:  # noqa: BLE001 — recorded, not swallowed (AP-09)
        error = f"unexpected: {exc!r}"

    # --- Phase 3: RECORD OUTCOME (fresh transaction) ------------------------
    with session_factory() as session:
        jobs = get_job_repository(session)
        videos = get_video_repository(session)
        # Re-fetch fresh rows in THIS session (the phase-1 objects are stale).
        job = session.get(TranscodeJob, job_id)
        video = videos.get(video_id)
        if error is None and output is not None:
            video.status = VideoStatus.READY.value
            video.hls_playlist_key = output.playlist_key  # app can now stream it
            video.duration_seconds = output.duration_seconds
            jobs.mark_done(job)
            log(logger, logging.INFO, "transcode_done",
                job_id=job_id, video_id=str(video_id), playlist_key=output.playlist_key)
        else:
            video.status = VideoStatus.FAILED.value
            jobs.mark_failed(job, error or "unknown error")
            log(logger, logging.ERROR, "transcode_failed",
                job_id=job_id, video_id=str(video_id), reason=error)
        session.commit()
    return True


def run_forever() -> None:
    """The container's entry point: poll until the process is stopped."""
    settings = get_settings()
    configure_logging(settings.log_level)
    log(logger, logging.INFO, "worker_started", poll_seconds=settings.worker_poll_seconds)
    while True:
        try:
            worked = process_one()
        except Exception:  # keep the loop alive; the failure is logged (AP-09)
            logger.exception("worker_iteration_crashed")
            worked = False
        if not worked:
            # Nothing to do — sleep briefly instead of hammering the DB.
            time.sleep(settings.worker_poll_seconds)


# `python -m src.worker.main` runs this block (see docker-compose.yml).
if __name__ == "__main__":
    run_forever()
