"""Contract tests for FfmpegTranscoderProvider.

Mocked at the designated subprocess chokepoint `_run` — the documented seam —
never at `subprocess.run` (AP-02 spirit: mock the boundary we own).
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from src.providers.transcoder.base import TranscodeError
from src.providers.transcoder.local import FfmpegTranscoderProvider


def fake_run_ok(cmd, cwd=None):
    if cmd[0] == "ffprobe":
        return subprocess.CompletedProcess(
            cmd, 0, stdout='{"format": {"duration": "12.5"}}', stderr=""
        )
    # ffmpeg: emit a playlist with RELATIVE segment refs into the scratch cwd (ADR-006)
    scratch = Path(cwd)
    (scratch / "index.m3u8").write_text("#EXTM3U\n#EXTINF:4.0,\nseg_0000.ts\n#EXT-X-ENDLIST\n")
    (scratch / "seg_0000.ts").write_bytes(b"\x47\x00")
    return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")


def fake_run_fail(cmd, cwd=None):
    if cmd[0] == "ffprobe":
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="probe failed")
    return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="ffmpeg blew up")


@pytest.fixture
def source(tmp_path) -> str:
    f = tmp_path / "drill.mp4"
    f.write_bytes(b"fake-mp4")
    return str(f)


def test_successful_transcode_uploads_hls_and_returns_playlist_key(
    storage, source, monkeypatch
):
    monkeypatch.setattr(FfmpegTranscoderProvider, "_run", staticmethod(fake_run_ok))
    provider = FfmpegTranscoderProvider(storage=storage, segment_seconds=4)

    out = provider.transcode_to_hls(source, "hls/vid-1")

    assert out.playlist_key == "hls/vid-1/index.m3u8"
    assert out.duration_seconds == 12.5
    assert storage.exists("hls/vid-1/index.m3u8")
    assert storage.exists("hls/vid-1/seg_0000.ts")
    playlist = b"".join(storage.open("hls/vid-1/index.m3u8")).decode()
    assert "seg_0000.ts" in playlist and "/" not in playlist.splitlines()[2], \
        "playlist must reference segments by relative name (ADR-006)"


def test_ffmpeg_failure_raises_transcode_error_with_stderr(storage, source, monkeypatch):
    monkeypatch.setattr(FfmpegTranscoderProvider, "_run", staticmethod(fake_run_fail))
    provider = FfmpegTranscoderProvider(storage=storage)
    with pytest.raises(TranscodeError, match="ffmpeg blew up"):
        provider.transcode_to_hls(source, "hls/vid-1")


def test_missing_source_raises_before_running_ffmpeg(storage, monkeypatch):
    def explode(cmd, cwd=None):  # _run must never be reached
        raise AssertionError("subprocess should not run for a missing source")

    monkeypatch.setattr(FfmpegTranscoderProvider, "_run", staticmethod(explode))
    provider = FfmpegTranscoderProvider(storage=storage)
    with pytest.raises(TranscodeError, match="source file not found"):
        provider.transcode_to_hls("/nowhere/gone.mp4", "hls/vid-1")


def test_probe_failure_is_nonfatal_duration_none(storage, source, monkeypatch):
    def run(cmd, cwd=None):
        if cmd[0] == "ffprobe":
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="no probe")
        return fake_run_ok(cmd, cwd)

    monkeypatch.setattr(FfmpegTranscoderProvider, "_run", staticmethod(run))
    provider = FfmpegTranscoderProvider(storage=storage)
    out = provider.transcode_to_hls(source, "hls/vid-1")
    assert out.duration_seconds is None
    assert out.playlist_key == "hls/vid-1/index.m3u8"
