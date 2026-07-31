"""API contract tests (§1.4): request shape, response shape, error envelope.

Written against PMA §3.2. All dependencies overridden at their factory/DI
boundaries in conftest — routes run their real code paths.
"""
from __future__ import annotations

import io
import uuid

from src.models import Video, VideoStatus


def seed_video(session_factory, **overrides) -> Video:
    defaults = dict(title="Jab Drill", source_filename=f"{uuid.uuid4()}.mp4",
                    status=VideoStatus.PENDING.value)
    defaults.update(overrides)
    with session_factory() as session:
        video = Video(**defaults)
        session.add(video)
        session.commit()
        return video


def test_health(client):
    r = client.get("/v1/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def test_trace_id_header_on_every_response(client):
    r = client.get("/v1/health")
    assert r.headers.get("X-Trace-Id")
    r2 = client.get("/v1/health", headers={"X-Trace-Id": "abc-123"})
    assert r2.headers["X-Trace-Id"] == "abc-123"


def test_scan_registers_then_skips(client, inbox):
    (inbox / "hook-drill.mp4").write_bytes(b"x")

    r1 = client.post("/v1/videos/scan")
    assert r1.status_code == 202
    body = r1.json()
    assert body["skipped"] == 0 and len(body["registered"]) == 1
    assert body["registered"][0]["title"] == "Hook Drill"
    assert body["registered"][0]["status"] == "pending"
    assert body["registered"][0]["playback_url"] is None  # not ready yet

    r2 = client.post("/v1/videos/scan")
    assert r2.status_code == 202
    assert r2.json() == {"registered": [], "skipped": 1}


def test_list_videos(client, session_factory):
    seed_video(session_factory)
    r = client.get("/v1/videos")
    assert r.status_code == 200
    assert len(r.json()) == 1


def test_get_video_not_found_envelope(client):
    r = client.get(f"/v1/videos/{uuid.uuid4()}")
    assert r.status_code == 404
    body = r.json()
    assert body["code"] == "NOT_FOUND" and "message" in body  # ADR-007


def test_ready_video_playback_url_local_backend(client, session_factory):
    video = seed_video(session_factory, status=VideoStatus.READY.value)
    with session_factory() as session:
        db_video = session.get(Video, video.id)
        db_video.hls_playlist_key = f"hls/{video.id}/index.m3u8"
        session.commit()

    r = client.get(f"/v1/videos/{video.id}")
    assert r.status_code == 200
    # local storage → public_url None → API streaming route (ADR-006)
    assert r.json()["playback_url"] == f"/v1/hls/{video.id}/index.m3u8"


def test_ready_video_playback_url_cloud_backend(client, session_factory, storage):
    video = seed_video(session_factory, status=VideoStatus.READY.value)
    with session_factory() as session:
        db_video = session.get(Video, video.id)
        db_video.hls_playlist_key = f"hls/{video.id}/index.m3u8"
        session.commit()

    from src.main import app
    from src.providers.storage.factory import get_storage_provider

    class PresignedStorage:
        def public_url(self, key):  # future S3 behavior (ADR-006)
            return f"https://cdn.example/{key}"

    app.dependency_overrides[get_storage_provider] = lambda: PresignedStorage()
    r = client.get(f"/v1/videos/{video.id}")
    app.dependency_overrides[get_storage_provider] = lambda: storage
    assert r.json()["playback_url"] == f"https://cdn.example/hls/{video.id}/index.m3u8"


def test_stream_hls_playlist(client, session_factory, storage):
    video = seed_video(session_factory, status=VideoStatus.READY.value)
    storage.put(f"hls/{video.id}/index.m3u8", io.BytesIO(b"#EXTM3U\nseg_0000.ts\n"))

    r = client.get(f"/v1/hls/{video.id}/index.m3u8")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/vnd.apple.mpegurl")
    assert r.content == b"#EXTM3U\nseg_0000.ts\n"


def test_stream_hls_not_ready_is_409(client, session_factory):
    video = seed_video(session_factory, status=VideoStatus.PENDING.value)
    r = client.get(f"/v1/hls/{video.id}/index.m3u8")
    assert r.status_code == 409
    assert r.json()["code"] == "NOT_READY"


def test_stream_hls_missing_object_is_404(client, session_factory):
    video = seed_video(session_factory, status=VideoStatus.READY.value)
    r = client.get(f"/v1/hls/{video.id}/seg_9999.ts")
    assert r.status_code == 404
    assert r.json()["code"] == "NOT_FOUND"


def test_record_history(client, session_factory):
    video = seed_video(session_factory)
    r = client.post(f"/v1/videos/{video.id}/history", json={"position_seconds": 42.5})
    assert r.status_code == 201
    assert r.json() == {"recorded": True}


def test_record_history_validation_envelope(client, session_factory):
    video = seed_video(session_factory)
    r = client.post(f"/v1/videos/{video.id}/history", json={"position_seconds": -1})
    assert r.status_code == 422
    body = r.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert body["field"] == "position_seconds"


def test_record_history_unknown_video_404(client):
    r = client.post(f"/v1/videos/{uuid.uuid4()}/history", json={"position_seconds": 1})
    assert r.status_code == 404
