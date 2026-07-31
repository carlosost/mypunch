"""Media assets — stub for audio lessons & AI comparison uploads (feature 05, ADR-008).

`storage_key` goes through the same StorageProvider interface as HLS output, so
these assets are cloud-ready by construction.
"""
from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, new_uuid, utcnow


class MediaAssetKind(str, enum.Enum):
    AUDIO_LESSON = "audio_lesson"
    USER_RECORDING = "user_recording"
    AI_COMPARISON = "ai_comparison"


class MediaAsset(Base):
    __tablename__ = "media_assets"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_uuid)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    related_video_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("videos.id", ondelete="SET NULL"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
