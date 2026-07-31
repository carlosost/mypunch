"""Database engine/session factories (§3.1).

=== SQLAlchemy vocabulary (for newcomers) ===
- ENGINE: the connection pool to Postgres. Expensive to create, so we build it
  ONCE per process and reuse it (AP-06).
- SESSION: a short-lived "unit of work" — you load objects, change them, and
  commit() writes all changes in one transaction (or rollback() discards them).
  One session per HTTP request is the standard pattern.
- SESSIONMAKER: a factory that stamps out new Sessions bound to the engine.

Sync SQLAlchemy per ADR-005; DB-touching FastAPI handlers are `def`, so they
run in the threadpool and can safely block on the database.
"""
from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from .config import get_settings

# Module-level singletons: created lazily on first use, shared afterwards.
_engine: Engine | None = None
_session_factory: sessionmaker | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        # pool_pre_ping: test each pooled connection before using it, so a
        # connection Postgres silently dropped doesn't blow up a request.
        _engine = create_engine(get_settings().database_url, pool_pre_ping=True)
    return _engine


def get_session_factory() -> sessionmaker:
    global _session_factory
    if _session_factory is None:
        # expire_on_commit=False: objects stay usable after commit() instead of
        # forcing a re-fetch from the DB on next attribute access.
        _session_factory = sessionmaker(bind=get_engine(), expire_on_commit=False)
    return _session_factory


def get_db_session() -> Iterator[Session]:
    """FastAPI dependency. Commits on success, rolls back on exception.

    Why `yield` instead of `return`? FastAPI treats generator dependencies as
    setup/teardown pairs: everything BEFORE the yield runs before the route,
    the yielded value is injected into the route, and everything AFTER the
    yield runs when the response is done. So each request gets a fresh session
    that is automatically committed and closed — routes never manage this.
    """
    session: Session = get_session_factory()()
    try:
        yield session      # ← the route function runs while we're "paused" here
        session.commit()   # route finished without error → save everything
    except Exception:
        session.rollback() # route raised → undo everything from this request
        raise
    finally:
        session.close()    # always return the connection to the pool
