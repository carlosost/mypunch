"""Watch-history repository (future feature 04; endpoint shipped now)."""
from __future__ import annotations

import uuid
from typing import Protocol

from sqlalchemy.orm import Session

from ..models import WatchHistory


class HistoryRepository(Protocol):
    def record(
        self, video_id: uuid.UUID, position_seconds: float, user_id: uuid.UUID | None
    ) -> WatchHistory: ...


class SqlAlchemyHistoryRepository:
    def __init__(self, session: Session):
        self._session = session

    def record(
        self, video_id: uuid.UUID, position_seconds: float, user_id: uuid.UUID | None = None
    ) -> WatchHistory:
        entry = WatchHistory(
            video_id=video_id, position_seconds=position_seconds, user_id=user_id
        )
        self._session.add(entry)
        self._session.flush()
        return entry


class InMemoryHistoryRepository:
    def __init__(self):
        self.entries: list[WatchHistory] = []

    def record(
        self, video_id: uuid.UUID, position_seconds: float, user_id: uuid.UUID | None = None
    ) -> WatchHistory:
        entry = WatchHistory(
            video_id=video_id, position_seconds=position_seconds, user_id=user_id
        )
        self.entries.append(entry)
        return entry


def get_history_repository(session: Session | None = None) -> HistoryRepository:
    """Factory chokepoint (§3.1)."""
    if session is not None:
        return SqlAlchemyHistoryRepository(session)
    return InMemoryHistoryRepository()
