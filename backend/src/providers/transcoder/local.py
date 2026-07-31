"""FFmpeg subprocess implementation of TranscoderProvider (MVP, ADR-001).

Writes HLS into a scratch dir, then hands the files to the StorageProvider via
`upload_dir` — so this module also never assumes where storage lives.
Segment filenames are RELATIVE (ADR-006) so playlists work behind any base URL.
"""
from __future__ import annotations

import json
import logging
import subprocess
import tempfile
from pathlib import Path

from ..storage.base import StorageProvider
from .base import TranscodeError, TranscodeOutput, TranscoderProvider

logger = logging.getLogger(__name__)

_TIMEOUT_SECONDS = 1800  # provisional, §4.5


class FfmpegTranscoderProvider(TranscoderProvider):
    def __init__(self, storage: StorageProvider, segment_seconds: int = 4):
        self._storage = storage
        self._segment_seconds = segment_seconds

    def transcode_to_hls(self, source_path: str, output_prefix: str) -> TranscodeOutput:
        if not Path(source_path).is_file():
            raise TranscodeError(f"source file not found: {source_path}")

        duration = self._probe_duration(source_path)

        with tempfile.TemporaryDirectory(prefix="mypunch-hls-") as scratch:
            # Run WITH cwd=scratch and relative output names so the playlist
            # references segments as "seg_0000.ts", not absolute paths (ADR-006).
            cmd = [
                "ffmpeg", "-y", "-i", source_path,
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                "-c:a", "aac", "-b:a", "128k",
                "-hls_time", str(self._segment_seconds),
                "-hls_playlist_type", "vod",
                "-hls_segment_filename", "seg_%04d.ts",
                "index.m3u8",
            ]
            result = self._run(cmd, cwd=scratch)
            if result.returncode != 0:
                tail = (result.stderr or "")[-2000:]
                raise TranscodeError(f"ffmpeg exited {result.returncode}: {tail}")

            self._storage.delete_prefix(output_prefix)  # idempotent retries (§3.3)
            self._storage.upload_dir(scratch, output_prefix)

        return TranscodeOutput(
            playlist_key=f"{output_prefix}/index.m3u8",
            duration_seconds=duration,
        )

    def _probe_duration(self, source_path: str) -> float | None:
        cmd = [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "json", source_path,
        ]
        result = self._run(cmd)
        if result.returncode != 0:
            return None  # duration is optional metadata; transcode still proceeds
        try:
            return float(json.loads(result.stdout)["format"]["duration"])
        except (KeyError, ValueError, json.JSONDecodeError):
            return None

    @staticmethod
    def _run(cmd: list[str], cwd: str | None = None) -> subprocess.CompletedProcess:
        """Single subprocess chokepoint — the mock target for deterministic tests."""
        return subprocess.run(
            cmd, cwd=cwd, capture_output=True, text=True, timeout=_TIMEOUT_SECONDS,
        )
