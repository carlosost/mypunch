"""Local-disk implementation of StorageProvider (MVP, ADR-001).

Backed by the shared Docker volume mounted at settings.hls_data_dir. This module
is the ONLY place in the codebase that maps storage keys to filesystem paths.
"""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import BinaryIO, Iterator

from .base import StorageObjectNotFound, StorageProvider

_CHUNK = 64 * 1024


class LocalDiskStorageProvider(StorageProvider):
    def __init__(self, root_dir: str):
        self._root = Path(root_dir)
        self._root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        p = (self._root / key).resolve()
        if not p.is_relative_to(self._root.resolve()):
            raise ValueError(f"key escapes storage root: {key}")  # path traversal guard
        return p

    def put(self, key: str, stream: BinaryIO) -> None:
        dest = self._path(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("wb") as f:
            shutil.copyfileobj(stream, f)

    def open(self, key: str) -> Iterator[bytes]:
        # NOT a generator function itself — deliberately. If this method had a
        # `yield` in its own body, calling it would run NOTHING (generators are
        # lazy) and the StorageObjectNotFound below would only fire on first
        # iteration — AFTER the HTTP 200 status line was already sent. The
        # existence check must run eagerly, at call time; only the chunk
        # reading is lazy (delegated to the inner generator).
        p = self._path(key)
        if not p.is_file():
            raise StorageObjectNotFound(key)
        return self._iter_chunks(p)

    @staticmethod
    def _iter_chunks(p: Path) -> Iterator[bytes]:
        with p.open("rb") as f:
            while chunk := f.read(_CHUNK):
                yield chunk

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def delete_prefix(self, prefix: str) -> None:
        p = self._path(prefix)
        if p.is_dir():
            shutil.rmtree(p)
        elif p.is_file():
            p.unlink()

    def public_url(self, key: str) -> str | None:
        return None  # local objects are streamed by the API (ADR-006)

    def upload_dir(self, local_dir: str, key_prefix: str) -> list[str]:
        keys: list[str] = []
        for f in sorted(Path(local_dir).iterdir()):
            if f.is_file():
                key = f"{key_prefix}/{f.name}"
                with f.open("rb") as stream:
                    self.put(key, stream)
                keys.append(key)
        return keys
