"""Transcode job repository — the queue seam (ADR-003).

`claim_next` uses FOR UPDATE SKIP LOCKED on Postgres so concurrent workers never
double-claim. On dialects without row locking (sqlite in the deterministic test
tier) the claim degrades to a plain select, which is safe single-threaded.
A future SQS-backed queue implements this same interface.
"""
from __future__ import annotations

import uuid
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import JobStatus, TranscodeJob
from ..models.base import utcnow


class JobRepository(Protocol):
    def enqueue(self, video_id: uuid.UUID) -> TranscodeJob: ...
    def has_pending_for_video(self, video_id: uuid.UUID) -> bool: ...
    def claim_next(self) -> TranscodeJob | None: ...
    def mark_done(self, job: TranscodeJob) -> None: ...
    def mark_failed(self, job: TranscodeJob, error_message: str) -> None: ...


class SqlAlchemyJobRepository:
    def __init__(self, session: Session):
        self._session = session

    def enqueue(self, video_id: uuid.UUID) -> TranscodeJob:
        job = TranscodeJob(video_id=video_id, status=JobStatus.QUEUED.value)
        self._session.add(job)
        self._session.flush()
        return job

    def has_pending_for_video(self, video_id: uuid.UUID) -> bool:
        stmt = select(TranscodeJob.id).where(
            TranscodeJob.video_id == video_id,
            TranscodeJob.status.in_([JobStatus.QUEUED.value, JobStatus.RUNNING.value]),
        )
        return self._session.scalars(stmt).first() is not None

    def claim_next(self) -> TranscodeJob | None:
        stmt = (
            select(TranscodeJob)
            .where(TranscodeJob.status == JobStatus.QUEUED.value)
            .order_by(TranscodeJob.id)
            .limit(1)
        )
        if self._session.get_bind().dialect.name == "postgresql":
            stmt = stmt.with_for_update(skip_locked=True)
        job = self._session.scalars(stmt).first()
        if job is None:
            return None
        job.status = JobStatus.RUNNING.value
        job.attempts += 1
        job.started_at = utcnow()
        self._session.flush()
        return job

    def mark_done(self, job: TranscodeJob) -> None:
        job.status = JobStatus.DONE.value
        job.finished_at = utcnow()
        self._session.flush()

    def mark_failed(self, job: TranscodeJob, error_message: str) -> None:
        job.status = JobStatus.FAILED.value
        job.error_message = error_message
        job.finished_at = utcnow()
        self._session.flush()


class InMemoryJobRepository:
    def __init__(self):
        self._jobs: list[TranscodeJob] = []
        self._next_id = 1

    def enqueue(self, video_id: uuid.UUID) -> TranscodeJob:
        job = TranscodeJob(video_id=video_id, status=JobStatus.QUEUED.value, attempts=0)
        job.id = self._next_id
        self._next_id += 1
        self._jobs.append(job)
        return job

    def has_pending_for_video(self, video_id: uuid.UUID) -> bool:
        return any(
            j.video_id == video_id
            and j.status in (JobStatus.QUEUED.value, JobStatus.RUNNING.value)
            for j in self._jobs
        )

    def claim_next(self) -> TranscodeJob | None:
        job = next((j for j in self._jobs if j.status == JobStatus.QUEUED.value), None)
        if job is None:
            return None
        job.status = JobStatus.RUNNING.value
        job.attempts = (job.attempts or 0) + 1
        job.started_at = utcnow()
        return job

    def mark_done(self, job: TranscodeJob) -> None:
        job.status = JobStatus.DONE.value
        job.finished_at = utcnow()

    def mark_failed(self, job: TranscodeJob, error_message: str) -> None:
        job.status = JobStatus.FAILED.value
        job.error_message = error_message
        job.finished_at = utcnow()


def get_job_repository(session: Session | None = None) -> JobRepository:
    """Factory chokepoint (§3.1)."""
    if session is not None:
        return SqlAlchemyJobRepository(session)
    return InMemoryJobRepository()
