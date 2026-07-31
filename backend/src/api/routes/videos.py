"""Video + HLS routes.

=== How a FastAPI route works (for newcomers) ===
The decorator `@router.get("/v1/videos")` means: "when a GET request arrives at
/v1/videos, call the function below". FastAPI reads the function's signature to
do a LOT automatically:

- Path parameters: `{video_id}` in the URL is passed as the `video_id` argument,
  already parsed into a real `uuid.UUID` (bad UUIDs → automatic 422 error).
- `Depends(...)` is DEPENDENCY INJECTION: instead of the function creating its
  own DB session or storage client, FastAPI calls the given factory and hands
  in the result. Why bother? Tests can swap any dependency for a fake by
  overriding the factory — no test ever touches a real DB or disk.
- `response_model=VideoOut` declares the response shape: FastAPI validates the
  return value against it and documents it at /docs.

Playbook/ADR-001 rule: handlers depend ONLY on repository and provider
interfaces, obtained through factories / DI. Nothing here knows about local
disks or FFmpeg — that's why AWS S3 can be swapped in later with zero changes
to this file.

One more subtlety (ADR-005): these handlers are plain `def`, not `async def`.
FastAPI runs plain `def` handlers in a background thread pool, so their
blocking DB calls can't freeze the server's event loop.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from ...config import Settings, get_settings
from ...db import get_db_session
from ...models import VideoStatus
from ...providers.storage.base import StorageObjectNotFound, StorageProvider
from ...providers.storage.factory import get_storage_provider
from ...repositories.history_repository import get_history_repository
from ...repositories.job_repository import get_job_repository
from ...repositories.video_repository import get_video_repository
from ...schemas.video import HistoryIn, ScanOut, VideoOut
from ...services.ingest import scan_inbox
from ..errors import NotFoundError, NotReadyError

# A router is a group of related routes; main.py mounts it onto the app.
router = APIRouter(tags=["videos"])

# HTTP Content-Type values for the two HLS file kinds. The player uses these
# to know how to interpret the bytes it receives.
_MEDIA_TYPES = {
    ".m3u8": "application/vnd.apple.mpegurl",  # the playlist (a small text file)
    ".ts": "video/mp2t",                       # the video segments (binary chunks)
}


@router.post("/v1/videos/scan", response_model=ScanOut, status_code=status.HTTP_202_ACCEPTED)
def scan_videos(
    # Everything below the first line is injected by FastAPI (see module docstring).
    session: Session = Depends(get_db_session),
    storage: StorageProvider = Depends(get_storage_provider),
    settings: Settings = Depends(get_settings),
) -> ScanOut:
    """Look in the inbox folder for new .mp4 files; register + queue them.

    Returns 202 "Accepted" (not 200) because the actual transcoding happens
    LATER, in the worker container — this endpoint only queues the work.
    """
    result = scan_inbox(
        settings.inbox_dir,
        videos=get_video_repository(session),  # repo wraps all DB queries
        jobs=get_job_repository(session),
    )
    return ScanOut(
        registered=[VideoOut.from_model(v, storage) for v in result.registered],
        skipped=result.skipped,
    )


@router.get("/v1/videos", response_model=list[VideoOut])
def list_videos(
    session: Session = Depends(get_db_session),
    storage: StorageProvider = Depends(get_storage_provider),
) -> list[VideoOut]:
    """The mobile app's library screen calls this to show all videos."""
    videos = get_video_repository(session)
    return [VideoOut.from_model(v, storage) for v in videos.list_all()]


@router.get("/v1/videos/{video_id}", response_model=VideoOut)
def get_video(
    video_id: uuid.UUID,  # ← comes from the {video_id} part of the URL
    session: Session = Depends(get_db_session),
    storage: StorageProvider = Depends(get_storage_provider),
) -> VideoOut:
    video = get_video_repository(session).get(video_id)
    if video is None:
        # Raising (not returning) — the ApiError handler in main.py turns this
        # into a 404 JSON response with code="NOT_FOUND" (ADR-007).
        raise NotFoundError(f"video {video_id} does not exist")
    return VideoOut.from_model(video, storage)


@router.get("/v1/hls/{video_id}/{filename}")
def stream_hls(
    video_id: uuid.UUID,
    filename: str,
    session: Session = Depends(get_db_session),
    storage: StorageProvider = Depends(get_storage_provider),
) -> StreamingResponse:
    """Serve one HLS file (the playlist or a video segment).

    How HLS playback works: the player first fetches index.m3u8 (a text file
    listing segment names like seg_0000.ts), then fetches segments one by one
    as playback progresses. So this one route gets called many times per video.
    """
    # Security: the filename comes from the client, so reject anything that
    # tries to walk out of the video's folder ("../../etc/passwd" style).
    if "/" in filename or ".." in filename:
        raise NotFoundError("invalid HLS filename")
    video = get_video_repository(session).get(video_id)
    if video is None:
        raise NotFoundError(f"video {video_id} does not exist")
    if video.status != VideoStatus.READY.value:
        raise NotReadyError(f"video {video_id} is not transcoded yet (status={video.status})")

    key = f"hls/{video_id}/{filename}"
    suffix = "." + filename.rsplit(".", 1)[-1].lower()
    try:
        # storage.open() yields the file in small chunks. Note this handler has
        # NO idea whether those chunks come from a local disk or (later) S3.
        stream = storage.open(key)
    except StorageObjectNotFound:
        raise NotFoundError(f"HLS object not found: {filename}")
    # StreamingResponse sends chunks to the client as they're produced, instead
    # of loading the whole file into memory first — important for video.
    return StreamingResponse(
        stream, media_type=_MEDIA_TYPES.get(suffix, "application/octet-stream")
    )


@router.post("/v1/videos/{video_id}/history", status_code=status.HTTP_201_CREATED)
def record_history(
    video_id: uuid.UUID,
    body: HistoryIn,  # ← the JSON request body, parsed+validated by Pydantic
    session: Session = Depends(get_db_session),
) -> dict:
    """Store 'user watched video X up to second Y' (used later for resume)."""
    if get_video_repository(session).get(video_id) is None:
        raise NotFoundError(f"video {video_id} does not exist")
    # user_id=None until JWT auth lands (ADR-008)
    get_history_repository(session).record(
        video_id=video_id, position_seconds=body.position_seconds, user_id=None
    )
    return {"recorded": True}
