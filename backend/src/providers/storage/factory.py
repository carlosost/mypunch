"""Sole construction path for StorageProvider (§3.1, ADR-001).

Mock target in tests: @patch("<consumer module>.get_storage_provider")
Never mock LocalDiskStorageProvider directly (AP-02).
"""
from __future__ import annotations

from ...config import get_settings
from .base import StorageProvider
from .local import LocalDiskStorageProvider

_instance: StorageProvider | None = None


def get_storage_provider() -> StorageProvider:
    """Returns the process-wide provider. Singleton so every read and write path
    shares one backend instance (AP-04, AP-06)."""
    global _instance
    if _instance is None:
        settings = get_settings()
        if settings.storage_backend == "local":
            _instance = LocalDiskStorageProvider(settings.hls_data_dir)
        # elif settings.storage_backend == "s3":
        #     _instance = S3StorageProvider(bucket=..., region=...)   # future, zero call-site changes
        else:
            raise ValueError(f"Unknown STORAGE_BACKEND: {settings.storage_backend}")
    return _instance
