"""Deterministic-tier fixtures (§2.2): no network, no Postgres, no ffmpeg.

Persistence uses in-process sqlite purely as an ORM substrate; all mocking
happens at factory/DI boundaries (AP-02), never at library internals.
"""
from __future__ import annotations

import os

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.config import Settings, get_settings
from src.db import get_db_session
from src.models import Base
from src.providers.storage.factory import get_storage_provider
from src.providers.storage.local import LocalDiskStorageProvider


@pytest.fixture
def session_factory():
    engine = create_engine(
        "sqlite+pysqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)  # tests only; runtime uses Alembic (ADR-010)
    yield sessionmaker(bind=engine, expire_on_commit=False)
    engine.dispose()


@pytest.fixture
def storage(tmp_path):
    return LocalDiskStorageProvider(str(tmp_path / "hls"))


@pytest.fixture
def inbox(tmp_path):
    d = tmp_path / "inbox"
    d.mkdir()
    return d


@pytest.fixture
def client(session_factory, storage, inbox):
    """TestClient with every factory dependency overridden at the boundary."""
    from src.main import app

    def override_session():
        session = session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    app.dependency_overrides[get_db_session] = override_session
    app.dependency_overrides[get_storage_provider] = lambda: storage
    app.dependency_overrides[get_settings] = lambda: Settings(
        database_url="sqlite+pysqlite:///:memory:", inbox_dir=str(inbox)
    )
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.clear()
