"""Video repository (playbook §3.2). Business logic never writes ORM queries."""
from __future__ import annotations

import uuid
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Video


class VideoRepository(Protocol):
    def get(self, video_id: uuid.UUID) -> Video | None: ...
    def list_all(self) -> list[Video]: ...
    def find_by_source_filename(self, filename: str) -> Video | None: ...
    def add(self, video: Video) -> Video: ...


class SqlAlchemyVideoRepository:
    def __init__(self, session: Session):
        self._session = session

    def get(self, video_id: uuid.UUID) -> Video | None:
        return self._session.get(Video, video_id)

    def list_all(self) -> list[Video]:
        return list(
            self._session.scalars(select(Video).order_by(Video.created_at.desc()))
        )

    def find_by_source_filename(self, filename: str) -> Video | None:
        return self._session.scalars(
            select(Video).where(Video.source_filename == filename)
        ).first()

    def add(self, video: Video) -> Video:
        self._session.add(video)
        self._session.flush()
        return video


class InMemoryVideoRepository:
    """Deterministic-tier stand-in. Same interface, no persistence engine."""

    def __init__(self):
        self._store: dict[uuid.UUID, Video] = {}

    def get(self, video_id: uuid.UUID) -> Video | None:
        return self._store.get(video_id)

    def list_all(self) -> list[Video]:
        return sorted(self._store.values(), key=lambda v: v.created_at, reverse=True)

    def find_by_source_filename(self, filename: str) -> Video | None:
        return next(
            (v for v in self._store.values() if v.source_filename == filename), None
        )

    def add(self, video: Video) -> Video:
        if video.id is None:
            video.id = uuid.uuid4()
        self._store[video.id] = video
        return video


def get_video_repository(session: Session | None = None) -> VideoRepository:
    """Factory chokepoint (§3.1). Tests mock THIS, never the classes (AP-02)."""
    if session is not None:
        return SqlAlchemyVideoRepository(session)
    return InMemoryVideoRepository()
