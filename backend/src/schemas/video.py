"""API response/request schemas (contract-first, PMA §3.2). Additive-only.

=== Pydantic (for newcomers) ===
Pydantic models are classes that declare "this data has exactly these fields,
with these types". They do two jobs in FastAPI:

1. REQUESTS: incoming JSON is parsed into the model; wrong types or missing
   fields are rejected with a 422 before your route code even runs. That's why
   route handlers never write `if not isinstance(...)` checks.
2. RESPONSES: your return value is validated against `response_model` and
   serialized to JSON. UUIDs, datetimes etc. are converted automatically.

Note these are SEPARATE from the SQLAlchemy models in src/models/. The DB
models mirror tables; these mirror the API contract. Keeping them separate
lets the DB schema evolve without silently changing the public API.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from ..models import Video
from ..providers.storage.base import StorageProvider


class VideoOut(BaseModel):
    """What the API returns for one video (the mobile app consumes this)."""
    id: uuid.UUID
    title: str
    status: str
    duration_seconds: float | None   # `| None` = the field may be null in JSON
    playback_url: str | None
    created_at: datetime

    @classmethod
    def from_model(cls, video: Video, storage: StorageProvider) -> "VideoOut":
        """Convert a DB row into an API response object.

        This is also where playback_url gets resolved through the storage
        interface (ADR-006) — the ONE piece of logic in this module.
        """
        playback_url: str | None = None
        if video.status == "ready" and video.hls_playlist_key:
            playback_url = storage.public_url(video.hls_playlist_key)
            if playback_url is None:  # local backend: API streams it itself
                playback_url = f"/v1/hls/{video.id}/index.m3u8"
        return cls(
            id=video.id,
            title=video.title,
            status=video.status,
            duration_seconds=video.duration_seconds,
            playback_url=playback_url,
            created_at=video.created_at,
        )


class ScanOut(BaseModel):
    """Response of POST /v1/videos/scan."""
    registered: list[VideoOut]
    skipped: int


class HistoryIn(BaseModel):
    """Request body of POST /v1/videos/{id}/history.

    Field(ge=0) means "greater or equal to 0" — a negative position is rejected
    with a 422 VALIDATION_ERROR automatically. Validation lives at the API
    boundary, not inside business logic (§4.2).
    """
    position_seconds: float = Field(ge=0)


class ErrorOut(BaseModel):
    """Error envelope (ADR-007) — every non-2xx response has this shape."""
    code: str
    message: str
    field: str | None = None
