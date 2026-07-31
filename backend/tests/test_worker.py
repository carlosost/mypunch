"""Worker tests — drive the REAL production entry point `process_one` (AP-11).

Mocks sit only at factory boundaries in src.worker.main (AP-02):
get_session_factory and get_transcoder_provider.
"""
from __future__ import annotations

from unittest.mock import Mock, patch

from src.models import JobStatus, TranscodeJob, Video, VideoStatus
from src.providers.transcoder.base import TranscodeError, TranscodeOutput
from src.worker.main import process_one


def seed(session_factory) -> tuple:
    with session_factory() as session:
        video = Video(title="Jab Drill", source_filename="jab.mp4")
        session.add(video)
        session.flush()
        job = TranscodeJob(video_id=video.id)
        session.add(job)
        session.commit()
        return video.id, job.id


@patch("src.worker.main.get_transcoder_provider")
@patch("src.worker.main.get_session_factory")
def test_successful_job_marks_video_ready(mock_sf, mock_tp, session_factory):
    video_id, job_id = seed(session_factory)
    mock_sf.return_value = session_factory
    transcoder = Mock()
    transcoder.transcode_to_hls.return_value = TranscodeOutput(
        playlist_key=f"hls/{video_id}/index.m3u8", duration_seconds=61.2
    )
    mock_tp.return_value = transcoder

    assert process_one() is True

    call = transcoder.transcode_to_hls.call_args
    assert call.kwargs["source_path"].endswith("jab.mp4")
    assert call.kwargs["output_prefix"] == f"hls/{video_id}"
    with session_factory() as session:
        video = session.get(Video, video_id)
        job = session.get(TranscodeJob, job_id)
        assert video.status == VideoStatus.READY.value
        assert video.hls_playlist_key == f"hls/{video_id}/index.m3u8"
        assert video.duration_seconds == 61.2
        assert job.status == JobStatus.DONE.value
        assert job.attempts == 1


@patch("src.worker.main.get_transcoder_provider")
@patch("src.worker.main.get_session_factory")
def test_failed_transcode_records_error_never_swallows(mock_sf, mock_tp, session_factory):
    video_id, job_id = seed(session_factory)
    mock_sf.return_value = session_factory
    transcoder = Mock()
    transcoder.transcode_to_hls.side_effect = TranscodeError("ffmpeg exited 1")
    mock_tp.return_value = transcoder

    assert process_one() is True

    with session_factory() as session:
        video = session.get(Video, video_id)
        job = session.get(TranscodeJob, job_id)
        assert video.status == VideoStatus.FAILED.value
        assert job.status == JobStatus.FAILED.value
        assert job.error_message == "ffmpeg exited 1"


@patch("src.worker.main.get_transcoder_provider")
@patch("src.worker.main.get_session_factory")
def test_no_queued_jobs_returns_false(mock_sf, mock_tp, session_factory):
    mock_sf.return_value = session_factory
    assert process_one() is False
    mock_tp.return_value.transcode_to_hls.assert_not_called()


@patch("src.worker.main.get_transcoder_provider")
@patch("src.worker.main.get_session_factory")
def test_job_is_not_reclaimed_after_completion(mock_sf, mock_tp, session_factory):
    video_id, _ = seed(session_factory)
    mock_sf.return_value = session_factory
    transcoder = Mock()
    transcoder.transcode_to_hls.return_value = TranscodeOutput(
        playlist_key=f"hls/{video_id}/index.m3u8", duration_seconds=None
    )
    mock_tp.return_value = transcoder

    assert process_one() is True
    assert process_one() is False  # queue drained
    assert transcoder.transcode_to_hls.call_count == 1
