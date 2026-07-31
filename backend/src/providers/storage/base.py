"""StorageProvider — the storage seam (ADR-001).

Route handlers and services depend ONLY on this interface. Keys are POSIX-style
relative paths (e.g. "hls/{video_id}/index.m3u8"); no caller may assume a key
maps to a local filesystem path.

Future `S3StorageProvider`: put/open/exists/delete via boto3, `public_url`
returns a presigned URL. Swap happens inside `get_storage_provider()` only.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import BinaryIO, Iterator


class StorageObjectNotFound(Exception):
    def __init__(self, key: str):
        super().__init__(f"storage object not found: {key}")
        self.key = key


class StorageProvider(ABC):
    @abstractmethod
    def put(self, key: str, stream: BinaryIO) -> None:
        """Store the stream under `key`, overwriting if present."""

    @abstractmethod
    def open(self, key: str) -> Iterator[bytes]:
        """Return an iterator over the object's bytes in chunks.

        CONTRACT: StorageObjectNotFound is raised AT CALL TIME, never lazily on
        first iteration. Callers (the HLS route) rely on this to return a 404
        before any response bytes are sent. Implementations must therefore not
        be generator functions themselves — check existence eagerly, then
        return an inner generator/stream.
        """

    @abstractmethod
    def exists(self, key: str) -> bool: ...

    @abstractmethod
    def delete_prefix(self, prefix: str) -> None:
        """Delete every object whose key starts with `prefix` (idempotent)."""

    @abstractmethod
    def public_url(self, key: str) -> str | None:
        """Directly consumable URL (e.g. S3 presigned), or None if the API must
        stream the bytes itself (ADR-006). Local storage returns None."""

    @abstractmethod
    def upload_dir(self, local_dir: str, key_prefix: str) -> list[str]:
        """Store every file in `local_dir` under `key_prefix/<filename>`.

        Bridge used by transcoders that produce output on a local scratch dir
        (FFmpeg). Returns the stored keys. A cloud transcoder that writes
        directly to the storage backend (MediaConvert→S3) never calls this.
        """
