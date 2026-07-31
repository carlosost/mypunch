"""TranscoderProvider — the video-processing seam (ADR-001).

Invoked only by the worker (ADR-003/004). API route handlers never see this.

Future `MediaConvertProvider`: submits an AWS MediaConvert job reading from and
writing to S3, polls until complete, returns the same TranscodeOutput. Swap
happens inside `get_transcoder_provider()` only.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


class TranscodeError(Exception):
    """Raised when transcoding fails. Message is stored on the job (never swallowed, AP-09)."""


@dataclass(frozen=True)
class TranscodeOutput:
    playlist_key: str            # e.g. "hls/{video_id}/index.m3u8"
    duration_seconds: float | None


class TranscoderProvider(ABC):
    @abstractmethod
    def transcode_to_hls(self, source_path: str, output_prefix: str) -> TranscodeOutput:
        """Transcode the source video into HLS under `output_prefix` in storage.

        `source_path` is a provider-interpretable source reference — a local file
        path for the FFmpeg impl, an s3:// URI for MediaConvert.
        Raises TranscodeError on failure.
        """
