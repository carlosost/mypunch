from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Float, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, new_uuid, utcnow


class VideoStatus(str, enum.Enum):
    PENDING = "pending"          # registered, awaiting transcode
    TRANSCODING = "transcoding"  # worker is on it
    READY = "ready"              # HLS playable
    FAILED = "failed"


class Video(Base):
    __tablename__ = "videos"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    # Unique: makes inbox re-scans idempotent (ADR-002).
    source_filename: Mapped[str] = mapped_column(String(512), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=VideoStatus.PENDING.value, index=True
    )
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    # Storage key of the playlist, e.g. "hls/{id}/index.m3u8" (PMA §3.3). Set when READY.
    hls_playlist_key: Mapped[str | None] = mapped_column(String(512))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
