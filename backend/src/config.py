"""Application settings.

=== How configuration works here (for newcomers) ===
The app never hardcodes URLs, ports, or paths. Everything comes from
environment variables, which docker-compose.yml injects into each container.
That's what lets the SAME code run locally today and on AWS later — only the
environment changes.

`pydantic-settings` does the heavy lifting: each field on the Settings class
is automatically filled from the env var with the same (upper-cased) name,
e.g. `database_url` ← env var `DATABASE_URL`. The value after `=` is the
default used when the env var is absent (handy for tests).

`check_env()` runs at startup and fails fast on missing required vars (AP-05)
— far better to crash with a clear message at boot than to fail mysteriously
on the first request.
"""
from __future__ import annotations

import os

from pydantic_settings import BaseSettings

REQUIRED_VARS = ["DATABASE_URL"]


def check_env() -> None:
    """Fail before accepting traffic if required env vars are unset (AP-05)."""
    missing = [v for v in REQUIRED_VARS if not os.environ.get(v)]
    if missing:
        raise EnvironmentError(f"Required env vars not set: {', '.join(missing)}")


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://mypunch:mypunch@localhost:5432/mypunch"
    storage_backend: str = "local"       # ADR-001: switches the storage factory
    transcoder_backend: str = "ffmpeg"   # ADR-001: switches the transcoder factory
    hls_data_dir: str = "/data/hls"      # where HLS output lives (Docker volume)
    inbox_dir: str = "/data/inbox"       # where .mp4 files arrive (ADR-002)
    worker_poll_seconds: float = 2.0     # provisional, §4.5
    hls_segment_seconds: int = 4         # provisional, §4.5 / PMA Q4
    log_level: str = "INFO"


# Built once, cached forever (AP-06). The whole codebase calls get_settings()
# instead of constructing Settings() — the factory pattern again (§3.1),
# which also makes it trivially overridable in tests.
_settings: Settings | None = None


def get_settings() -> Settings:
    """Factory chokepoint for configuration (§3.1)."""
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
