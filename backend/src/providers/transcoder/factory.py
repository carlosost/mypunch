"""Sole construction path for TranscoderProvider (§3.1, ADR-001).

Mock target in tests: @patch("<consumer module>.get_transcoder_provider")
"""
from __future__ import annotations

from ...config import get_settings
from ..storage.factory import get_storage_provider
from .base import TranscoderProvider
from .local import FfmpegTranscoderProvider

_instance: TranscoderProvider | None = None


def get_transcoder_provider() -> TranscoderProvider:
    global _instance
    if _instance is None:
        settings = get_settings()
        if settings.transcoder_backend == "ffmpeg":
            _instance = FfmpegTranscoderProvider(
                storage=get_storage_provider(),
                segment_seconds=settings.hls_segment_seconds,
            )
        # elif settings.transcoder_backend == "mediaconvert":
        #     _instance = MediaConvertProvider(...)   # future, zero call-site changes
        else:
            raise ValueError(f"Unknown TRANSCODER_BACKEND: {settings.transcoder_backend}")
    return _instance
