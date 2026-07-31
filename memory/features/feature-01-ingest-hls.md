# Feature 01 — Inbox Scan → HLS Transcode Pipeline

**Status:** Done
**ADRs:** ADR-001, ADR-002, ADR-003, ADR-004, ADR-005, ADR-006, ADR-010
**Gherkin:** `backend/features/ingest_hls.feature`

## Contracts

- Reads: inbox directory (read-only mount, `.mp4` only), `videos`, `transcode_jobs`.
- Writes: `videos`, `transcode_jobs`, HLS objects under `hls/{video_id}/` via `StorageProvider`.
- API surface: `POST /v1/videos/scan`, `GET /v1/videos`, `GET /v1/videos/{id}`,
  `GET /v1/hls/{video_id}/{filename}` — see PMA §3.2.

## Constraints honored

- Handlers depend only on `StorageProvider` / repositories; never on paths or FFmpeg (ADR-001).
- All providers/repos obtained via `get_*()` factories; tests mock factories (AP-02).
- Enqueue transactional with registration; claim via `FOR UPDATE SKIP LOCKED` (ADR-003).
- FFmpeg invoked with relative segment filenames so playlists work behind any base URL (ADR-006).

## Definition of Done

- [x] PMA updated (ADRs 001–010, contracts §3)
- [x] Gherkin scenarios covered by deterministic tests
- [x] Unit tests cover provider + service + route contracts
- [x] `make test` 100% deterministic tier
- [x] Worker path exercised by tests through the real `process_one` entry point (AP-11)
