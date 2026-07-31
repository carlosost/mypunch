"""Contract tests for LocalDiskStorageProvider (ADR-001)."""
from __future__ import annotations

import io

import pytest

from src.providers.storage.base import StorageObjectNotFound


def read_all(stream) -> bytes:
    return b"".join(stream)


def test_put_open_roundtrip(storage):
    storage.put("hls/v1/index.m3u8", io.BytesIO(b"#EXTM3U"))
    assert read_all(storage.open("hls/v1/index.m3u8")) == b"#EXTM3U"


def test_exists(storage):
    assert not storage.exists("hls/v1/index.m3u8")
    storage.put("hls/v1/index.m3u8", io.BytesIO(b"x"))
    assert storage.exists("hls/v1/index.m3u8")


def test_open_missing_raises_typed_error_eagerly(storage):
    # The raise must happen AT CALL TIME — no next()/iteration here. A lazy
    # generator implementation would pass a next()-based test but ship 200
    # responses for missing files in production (see base.py contract).
    with pytest.raises(StorageObjectNotFound):
        storage.open("hls/nope/index.m3u8")


def test_delete_prefix_removes_all_objects(storage):
    storage.put("hls/v1/index.m3u8", io.BytesIO(b"a"))
    storage.put("hls/v1/seg_0000.ts", io.BytesIO(b"b"))
    storage.delete_prefix("hls/v1")
    assert not storage.exists("hls/v1/index.m3u8")
    assert not storage.exists("hls/v1/seg_0000.ts")


def test_delete_prefix_is_idempotent(storage):
    storage.delete_prefix("hls/never-existed")  # no raise


def test_public_url_is_none_for_local_backend(storage):
    # ADR-006: None means the API streams the bytes itself.
    storage.put("hls/v1/index.m3u8", io.BytesIO(b"x"))
    assert storage.public_url("hls/v1/index.m3u8") is None


def test_upload_dir_stores_every_file_under_prefix(storage, tmp_path):
    src = tmp_path / "scratch"
    src.mkdir()
    (src / "index.m3u8").write_text("#EXTM3U")
    (src / "seg_0000.ts").write_bytes(b"\x00\x01")
    keys = storage.upload_dir(str(src), "hls/v9")
    assert keys == ["hls/v9/index.m3u8", "hls/v9/seg_0000.ts"]
    assert read_all(storage.open("hls/v9/seg_0000.ts")) == b"\x00\x01"


def test_path_traversal_is_rejected(storage):
    with pytest.raises(ValueError):
        storage.exists("../../etc/passwd")
