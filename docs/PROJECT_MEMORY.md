# PROJECT MEMORY — mypunch

> **This file is the Project Memory Asset (PMA) — the authoritative source of truth.**
> Every AI-assisted session begins by reading this file in full. Every structural
> change (ADR, contract, feature status) is written here in the same response as the
> code change. ADRs are append-only: superseded, never deleted.

---

## ▶ Current status / next step (update at the end of every session)

**2026-12-11 — Project resumed after a pause; plan approved, no code changed yet.**
- Approved plan: `docs/RESUME_PLAN.md` (phases, findings, all owner decisions in §4).
- Voice-control evaluation + decisions: `docs/VOICE_EVALUATION.md` (§6).
- Verified today: backend 35/35 tests (Docker), mobile 51/51, stack + HLS streaming work; iOS build last failed on signing (2026-09-07).
- **Next step:** Phase 0 — owner selects the personal signing team in Xcode
  (`mobile/ios/mypunch.xcworkspace`), then build on SDK 53 and apply voice fixes S1 + prefix "punch".
- Decisions in the plan are not yet reflected in the ADRs/feature log below — that is Phase 1.

---

## 1. Project Charter

**Problem:** Boxing training videos (drills, footwork, punch mechanics) must be
controllable hands-free — the user is wearing gloves. Tapping a screen mid-round is
not an option.

**Solution:** A local-network training app. A backend transcodes `.mp4` files into
HLS and streams them to a React Native (Expo) app on tablets/phones. Continuous
on-device voice recognition drives playback: play, pause, rewind, forward, faster,
slower. The screen never sleeps during a session.

**Users:** Single user (Carlos) for the MVP. Schema is future-proofed for
multi-user JWT auth, watch history, and AI audio-lesson comparison.

**Non-goals (MVP):** Google Drive integration (see ADR-002), authentication
enforcement, cloud deployment, upload UI.

---

## 2. Architecture Decision Records

### ADR-001: Cloud-Ready Provider Interfaces for Storage and Transcoding

**Date:** 2026-07-29
**Status:** Accepted

**Context:** MVP runs entirely local (Docker volumes + FFmpeg), but must migrate to
AWS S3 + MediaConvert with zero controller changes.

**Decision:** Two abstract base classes are the only surfaces route handlers and
services may touch:

- `StorageProvider` (`backend/src/providers/storage/base.py`) — put/open/exists/
  delete objects by **key** (POSIX-style relative path, e.g. `hls/{video_id}/index.m3u8`),
  plus `public_url(key) -> str | None`. Local impl returns `None` (API streams the
  bytes itself); a future `S3StorageProvider` returns a presigned URL and the route
  issues a 307 redirect. The route code handles both branches **today**, so the swap
  is factory-only.
- `TranscoderProvider` (`backend/src/providers/transcoder/base.py`) —
  `transcode_to_hls(source_path, output_prefix) -> TranscodeOutput`. Local impl
  shells out to FFmpeg via subprocess; a future `MediaConvertProvider` submits a job
  and polls. Both are invoked by the **worker**, never by API handlers.

Construction happens exclusively in factory functions `get_storage_provider()` and
`get_transcoder_provider()` (§3.1 of the playbook). No module instantiates a
provider class directly. Tests mock the factories, never the classes (AP-02).

**Consequences:** Route handlers know nothing about disks or FFmpeg. Adding S3
means: implement `S3StorageProvider`, extend the factory switch on
`STORAGE_BACKEND`. Zero call-site changes. The `public_url` branch must never be
removed from routes.

**Alternatives considered:** Direct `boto3`/`ffmpeg` calls in handlers guarded by
`if` — rejected: untestable, migration touches every route.

---

### ADR-002: No Google Drive Integration — Videos Arrive Pre-Placed in an Inbox Folder

**Date:** 2026-07-29
**Status:** Accepted

**Context:** Original brief included Drive download. Owner decision (2026-07-29):
videos are already pulled from Google Drive to the destination folder by an external
process; the app must not handle this.

**Decision:** The API container mounts a host folder (`INBOX_DIR`, compose volume
`./media/inbox`) read-only. `POST /v1/videos/scan` scans it for `.mp4` files not yet
registered, creates `videos` rows (`status=pending`) and `transcode_jobs` rows in
one transaction. No Drive SDK, no Drive gateway, no Google credentials.

**Consequences:** Ingest is idempotent on filename (unique `source_filename`).
Re-scanning never duplicates. If Drive sync is ever brought in-app, it becomes a new
`IngestSource` gateway feeding the same scan/registration path — a new ADR required.

**Amended 2026-07-31:** accepted extensions widened from `.mp4` only to
`.mp4`/`.mov`/`.m4v` (case-insensitive) — real training clips arrived as
iPhone/QuickTime `.MOV`. Safe because the transcoder normalizes every input to
HLS; the extension filter only guards against non-video junk in the inbox.
Constant: `ACCEPTED_EXTENSIONS` in `src/services/ingest.py`.

**Alternatives considered:** Service-account Drive gateway — rejected by owner:
external tooling already solves sync; in-app duplication adds credentials and
failure modes for zero MVP value.

---

### ADR-003: Postgres-Backed Transcode Job Queue (`FOR UPDATE SKIP LOCKED`)

**Date:** 2026-07-29
**Status:** Accepted

**Context:** API must hand transcode work to the FFmpeg worker asynchronously
(playbook §3.3: never couple request latency to a slow side effect).

**Decision:** Jobs live in the `transcode_jobs` table. Enqueue is transactional with
video registration. The worker claims with
`SELECT ... WHERE status='queued' ORDER BY id FOR UPDATE SKIP LOCKED LIMIT 1`,
marks `running`, executes, marks `done`/`failed` with `error_message`. Poll interval
`WORKER_POLL_SECONDS` (default 2, provisional per §4.5).

**Consequences:** No Redis/SQS container in the MVP. Multiple workers are safe by
construction (SKIP LOCKED). Swapping to SQS later = new `JobQueue` implementation
behind `JobRepository`; enqueue/claim call sites unchanged.

**Alternatives considered:** Redis queue — rejected: fourth container and second
stateful service for a handful of jobs. In-process `BackgroundTasks` — rejected:
transcode outlives request lifecycle, blocks API CPU, lost on restart.

---

### ADR-004: Worker Shares the Backend Image; Separate Container

**Date:** 2026-07-29
**Status:** Accepted

**Context:** FFmpeg transcoding is CPU-bound and must not run inside the API
process; brief requires a containerized FFmpeg worker.

**Decision:** One `backend/Dockerfile` (python:3.12-slim + ffmpeg) builds a single
image. Compose runs it twice: service `api` (`uvicorn src.main:app`) and service
`worker` (`python -m src.worker.main`). Both mount the shared `hls_data` volume;
only the worker actually invokes FFmpeg.

**Consequences:** One image to build and version; models/providers/config are shared
by construction, never copy-pasted. FFmpeg ships in the API image unused — accepted
cost (~80 MB) for build simplicity.

**Alternatives considered:** Separate worker Dockerfile — rejected: duplicated
dependency management, drift risk between images.

---

### ADR-005: Sync SQLAlchemy 2.0 + Sync (`def`) Route Handlers

**Date:** 2026-07-29
**Status:** Accepted

**Context:** Playbook §3.3 forbids blocking the event loop with sync I/O.

**Decision:** SQLAlchemy 2.0 with the sync `psycopg` driver. All DB-touching FastAPI
handlers are declared `def` (not `async def`) — FastAPI runs them in its threadpool,
which satisfies the non-blocking rule without async-driver complexity. The one
`async def` handler (HLS byte streaming) does no DB work in the hot loop.

**Consequences:** No asyncpg, no async session juggling in the worker. If profiling
ever shows threadpool saturation, migration to async SQLAlchemy is an ADR amendment,
localized to `db.py` + repositories.

**Alternatives considered:** Async SQLAlchemy + asyncpg — rejected for MVP: doubles
session-management complexity for a single-user local app with no concurrency need.

---

### ADR-006: HLS Playback URL Resolution Through the Storage Interface

**Date:** 2026-07-29
**Status:** Accepted

**Context:** The RN player needs a URL for `index.m3u8` and its `.ts` segments; the
controller must not know whether files are local or in S3 (ADR-001).

**Decision:** `GET /v1/videos/{id}` returns `playback_url`. The route asks
`storage.public_url(playlist_key)`: if a URL comes back (future S3 presigned), it is
returned directly; if `None` (local), the API returns its own
`/v1/hls/{video_id}/{filename}` route, which streams bytes via `storage.open(key)`.
Segment references inside the `.m3u8` are relative filenames, so the same route
serves them with no rewriting.

**Consequences:** `react-native-video` consumes one URL in both worlds. FFmpeg must
be invoked with relative segment filenames (enforced in `FfmpegTranscoderProvider`).

**Alternatives considered:** `StaticFiles` mount of the HLS volume — rejected:
binds the route layer to a local disk path, violating ADR-001.

---

### ADR-007: Typed Error Envelope on All Non-2xx Responses

**Date:** 2026-07-29
**Status:** Accepted

**Context:** Playbook §1.4 — clients must distinguish failure classes.

**Decision:** Every error response body is
`{"code": "<MACHINE_CODE>", "message": "<human text>", "field": "<optional>"}`.
Codes in use: `VALIDATION_ERROR` (422), `NOT_FOUND` (404), `NOT_READY` (409, video
not yet transcoded), `INTERNAL_ERROR` (500). Registered via FastAPI exception
handlers in `src/main.py`.

**Consequences:** New error classes add a code; existing codes are never renamed
(additive-only contract).

---

### ADR-008: Auth-Ready Schema Now, Auth Enforcement Deferred

**Date:** 2026-07-29
**Status:** Accepted

**Context:** Brief requires future JWT login, watch history, and AI media
association without a disruptive migration later.

**Decision:** `users`, `watch_history`, and `media_assets` tables ship in migration
0001. All FK columns to `users.id` are **nullable** in the MVP so unauthenticated
usage writes rows with `user_id = NULL`. Password storage is `password_hash`
(argon2/bcrypt, never plaintext). No auth middleware is mounted in the MVP.

**Consequences:** Enabling auth later = add JWT middleware + backfill/require
`user_id` (three-phase per playbook §3.4 if made NOT NULL). No table rewrites.

---

### ADR-009: Continuous On-Device Voice Recognition via `expo-speech-recognition`

**Date:** 2026-07-29
**Status:** Accepted

**Context:** Hands-free control, gloves on, no tap-to-talk. Must work on Expo with
the RN New Architecture.

**Decision:** `expo-speech-recognition` in continuous mode with interim results;
recognition auto-restarts on `end`/`error` (mobile OSes kill long sessions).
Command grammar is last-match keyword parsing over the newest transcript segment:
`play`, `pause`/`stop`, `rewind`/`back` (−5 s), `forward`/`skip` (+5 s), `faster`
(+0.25×, max 2.0), `slower` (−0.25×, min 0.5). A 900 ms dedupe window prevents one
utterance firing twice across interim/final results. Requires an Expo **dev build**
(`npx expo run:ios|android`) — speech recognition is not available in Expo Go.

**Consequences:** Recognition is on-device/OS-provided: zero backend involvement,
works offline. Command words are English keywords; localization would be a grammar
map extension, not a redesign.

**Alternatives considered:** `@react-native-voice/voice` — rejected: config-plugin
friction on Expo and stale New-Architecture support. Cloud STT — rejected: latency
and network dependency in a gym.

**Amended 2026-07-31 (rate reset):** new command `normal`
(`normal`/`regular`/`reset`, also matching "normal speed"/"regular speed")
resets the playback rate to 1.0× from any value.

**Amended 2026-07-31 (spoken seek amounts):** `rewind`/`forward` accept an
optional amount — "rewind 10", "go back by twenty", "skip 30" (digits or
number words, clamped to 120 s; default remains 5 s). Parser returns
`ParsedCommand {command, seconds?}`. Interim/final handling: the recognizer
fires "rewind" before "rewind 10" for one utterance, so the dedupe key
includes the amount and the player treats an explicit amount arriving within
2.5 s of a bare seek of the same kind as an AMENDMENT — re-planning from the
pre-seek position so the net jump is exactly the spoken amount.

**Amended 2026-07-31 (gym testing findings):**
- New command `exit` (`exit`/`quit`/`menu`/`library`) returns to the video list,
  recording the watch position first. `back` remains rewind — never an exit word.
- `contextualStrings` biases the recognizer toward the command vocabulary
  (fix for commands losing to the coach's voice).
- `iosVoiceProcessingEnabled` — tried `true` (echo cancellation), **reverted to
  `false` after gym testing**: it switches the session to voiceChat mode and
  ducks the speaker every time the user speaks, so video audio dropped out
  mid-drill. Replaced by a constant reduced playback level
  (`VIDEO_VOLUME = 0.85` in `VoicePlayer.tsx`, provisional per §4.5) — a
  predictable level beats OS-driven dynamic ducking for this use case.
  Do not re-enable without re-testing playback audio.
- iOS audio session pinned to `playAndRecord` + `defaultToSpeaker` +
  `mixWithOthers`, mode `measurement` (library default — overriding mode to
  "default" caused the native crash above). `allowBluetooth` excluded:
  Bluetooth input routes are a known trigger for the same crash.

---

### ADR-010: Alembic Migrations, Reversible, Schema-Only

**Date:** 2026-07-29
**Status:** Accepted

**Context:** Playbook §3.4.

**Decision:** Alembic owns the schema. Every migration implements both `upgrade()`
and `downgrade()`. Schema and data migrations never share a file. The API container
runs `alembic upgrade head` on startup (compose `command`), acceptable for
single-node local; production would move this to a deploy step.

**Consequences:** `Base.metadata.create_all` is never used outside tests.

---

### ADR-011: Migrate to AWS, Serverless-First

**Date:** 2026-09-08
**Status:** Accepted (plan: `docs/AWS_MIGRATION_PLAN.md`)

**Context:** The LAN-only deployment requires the Mac powered on and both devices on the
same Wi-Fi — unusable at an actual gym. Owner chose to move to AWS with an explicit
"minimize idle cost" posture for a single-user, few-sessions-a-week app.

**Decision:** S3 (source + HLS) · CloudFront (delivery) · MediaConvert (transcode) ·
Lambda + API Gateway HTTP API (FastAPI via Mangum) · Aurora Serverless v2 at min 0 ACU ·
Cognito (auth) · Terraform (IaC). No always-on compute anywhere.

**Consequences:** Cold starts (~1 s Lambda, up to ~15 s on a paused cluster) are accepted
as the cost of ~$2–5/month. The local Docker stack remains the dev loop via
`STORAGE_BACKEND=local`; cloud is a factory switch, never a fork of the codebase.

**Alternatives considered:** Fargate/App Runner + RDS ($45–70/mo) — rejected on the cost
decision. Staying on LAN — rejected: does not solve the problem.

---

### ADR-012: Lambdas Stay Outside the VPC; Aurora Reached via the RDS Data API

**Date:** 2026-09-08
**Status:** Accepted

**Context:** Lambda-in-VPC + Aurora over psycopg is the conventional design, but VPC
Lambdas that also call S3/MediaConvert/Secrets Manager need a **NAT Gateway (~$32/mo)** —
more than the entire rest of this architecture, and fatal to ADR-011's premise.

**Decision:** All Lambdas run outside the VPC and reach Aurora Serverless v2 through the
RDS Data API (an HTTPS endpoint). No NAT Gateway, no interface endpoints, no VPC cold
start penalty.

**Consequences:** SQLAlchemy requires a Data API dialect and Alembic over it is
less-trodden ground — validated by spike #2 before Phase 1. If the spike fails, the
fallback is DynamoDB, contained to `src/repositories/` by the Repository pattern.
**No component may be moved into the VPC without re-costing the NAT implication.**

---

### ADR-013: Private S3 + CloudFront; HLS Signing Method Pending Spike

**Date:** 2026-09-08
**Status:** Accepted (signing mechanism: Open Question A1)

**Context:** Buckets cannot be public once on the internet. HLS playlists reference
segments by *relative* filename (ADR-006), so a presigned playlist URL authorizes nothing
for the segments that follow.

**Decision:** S3 stays private behind CloudFront with Origin Access Control. Access is
authorized either by CloudFront **signed cookies** (AWS's recommended path for HLS) or by
**manifest rewriting** with per-segment signatures — decided by spike #1, which runs
before any Terraform is written because it is the only unknown that could invalidate the
architecture.

**Consequences:** `S3StorageProvider.public_url()` returns the CloudFront URL, and the
route's existing `public_url() is not None` branch (ADR-006) carries the change with zero
handler edits. The relative-segment-filename rule in the transcoder becomes load-bearing
for both options — do not "fix" it to absolute URLs.

---

### ADR-014: Cognito Authentication — Supersedes the Deferral in ADR-008

**Date:** 2026-09-08
**Status:** Accepted (supersedes ADR-008's deferral, not its schema)

**Context:** ADR-008 deferred auth enforcement because the API was LAN-only. A public API
URL voids that justification entirely.

**Decision:** Amazon Cognito user pool with an API Gateway JWT authorizer. Chosen over a
hand-rolled JWT even for a single user: API Gateway validates tokens natively (zero auth
code in the API), password/reset/MFA handling is outsourced, and the eventual
single→multi-user step becomes "add a user" rather than "replace the auth system".
`users.id` holds the Cognito `sub`; `users.password_hash` becomes vestigial.

**Consequences:** No endpoint may be exposed before Phase 4 completes. The mobile client
attaches tokens in `client.ts` only (Gateway pattern). The `user_id` NOT NULL migration
follows the three-phase rule (§3.4) *after* backfill — never in the same deploy.

---

### ADR-015: Event-Driven Ingest — Supersedes Inbox Polling from ADR-002/ADR-003

**Date:** 2026-09-08
**Status:** Accepted (supersedes ADR-002 and the queue role of ADR-003 in cloud mode)

**Context:** Owner will upload originals directly to S3. Inbox scanning and a polling
worker are local-only concepts with no cloud equivalent worth preserving.

**Decision:** `s3://mypunch-source/` ObjectCreated → ingest Lambda (register video +
submit MediaConvert job). MediaConvert COMPLETE/ERROR on EventBridge → transcode-done
Lambda (mark ready/failed). `POST /v1/videos/scan` and the polling worker exist only in
local mode. Extension filtering moves to S3 event suffix rules.

**Consequences:** `transcode_jobs` is retained as job history/audit rather than as a
queue (Open Question A4). The local Docker path keeps its worker so the dev loop is
unchanged — two ingest mechanisms exist by design, one per environment, both feeding the
same registration logic.

---

### ADR-016: Terraform as the Sole Infrastructure Definition

**Date:** 2026-09-08
**Status:** Accepted

**Context:** Owner chose Terraform explicitly, partly as a learning goal.

**Decision:** All AWS resources are defined in Terraform with remote state and locking.
Module per concern: `storage/`, `media/`, `data/`, `api/`, `auth/`, `observability/`.
Console changes are drift to be reconciled, never a deployment method.

**Consequences:** Every environment is reproducible and destroyable (§4.3). A **Budgets
alert at $15/month is created in Phase 1, before any billable resource** — the cost model
in the plan has traps (NAT, idle RDS, unbounded log retention) that are cheap to prevent
and expensive to discover on a statement.

---

## 3. Canonical Data Contracts

### 3.1 Database schema (migration 0001)

| Table | Columns (type, constraints) |
|---|---|
| `users` | `id` UUID PK · `email` text UNIQUE NOT NULL · `password_hash` text NOT NULL · `display_name` text · `is_active` bool NOT NULL default true · `created_at` timestamptz NOT NULL |
| `videos` | `id` UUID PK · `title` text NOT NULL · `source_filename` text UNIQUE NOT NULL · `status` text NOT NULL (`pending→transcoding→ready`/`failed`) · `duration_seconds` float NULL · `hls_playlist_key` text NULL · `created_at` / `updated_at` timestamptz NOT NULL |
| `transcode_jobs` | `id` BIGSERIAL PK · `video_id` UUID FK→videos NOT NULL · `status` text NOT NULL (`queued→running→done`/`failed`) · `attempts` int NOT NULL default 0 · `error_message` text NULL · `created_at` / `started_at` / `finished_at` timestamptz |
| `watch_history` | `id` BIGSERIAL PK · `user_id` UUID FK→users NULL (ADR-008) · `video_id` UUID FK→videos NOT NULL · `position_seconds` float NOT NULL · `watched_at` timestamptz NOT NULL |
| `media_assets` | `id` UUID PK · `user_id` UUID FK→users NULL · `kind` text NOT NULL (`audio_lesson` \| `user_recording` \| `ai_comparison`) · `storage_key` text NOT NULL · `related_video_id` UUID FK→videos NULL · `created_at` timestamptz NOT NULL |

### 3.2 API contract (v1) — contract-first, additive-only

| Method + path | Request | Success | Errors |
|---|---|---|---|
| `GET /v1/health` | — | 200 `{"status":"ok"}` | — |
| `POST /v1/videos/scan` | — | 202 `{"registered": [VideoOut], "skipped": int}` | — |
| `GET /v1/videos` | — | 200 `[VideoOut]` | — |
| `GET /v1/videos/{id}` | — | 200 `VideoOut` (with `playback_url` when `ready`) | 404 `NOT_FOUND` |
| `GET /v1/hls/{video_id}/{filename}` | — | 200 stream (`application/vnd.apple.mpegurl` \| `video/mp2t`) | 404, 409 `NOT_READY` |
| `POST /v1/videos/{id}/history` | `{"position_seconds": float}` | 201 | 404 |

`VideoOut = {id, title, status, duration_seconds, playback_url: str|null, created_at}`
Error envelope per ADR-007. All responses carry `X-Trace-Id` (§4.1).

### 3.3 Storage key convention

- Source copies: never stored — inbox is read directly (read-only mount).
- HLS output: `hls/{video_id}/index.m3u8` + `hls/{video_id}/seg_%04d.ts`.

---

## 4. Feature Log

| # | Feature | Spec file | Status |
|---|---|---|---|
| 01 | Inbox scan → HLS transcode pipeline | `memory/features/feature-01-ingest-hls.md` | Done |
| 02 | Voice-controlled HLS player (RN) | `memory/features/feature-02-voice-player.md` | Done |
| 03 | JWT authentication | — | Planned (schema shipped, ADR-008) |
| 04 | Watch-history UI + resume | — | Planned (endpoint + table shipped) |
| 05 | Audio lessons / AI comparison | — | Planned (media_assets stub shipped) |
| 06 | AWS migration | `docs/AWS_MIGRATION_PLAN.md` | Proposed — ADR-011…016; blocked on spikes #1/#2 |

---

## 5. Open Questions

| # | Question | Status | Resolution |
|---|---|---|---|
| Q1 | Who moves files from Google Drive into the inbox? | **Resolved** | External process, out of scope — ADR-002 |
| Q2 | Transcode with `-c copy` when source is already H.264? | Open | Currently always re-encodes (safe). Optimize when measured slow. §4.5 |
| Q3 | Wake-word gating ("punch, pause") to cut false positives from video audio? | Open | MVP uses raw keywords; revisit after gym testing |
| Q5 | Best balance between video loudness and recognition without ducking? | Open | `VIDEO_VOLUME` 0.85 provisional; tune on device (§4.5). Echo cancellation rejected — see ADR-009 amendment |
| Q6 | HLS signing: CloudFront signed cookies or manifest rewriting? | **Blocking** | Spike #1, before any Terraform (ADR-013) |
| Q7 | SQLAlchemy/Alembic over the RDS Data API, or DynamoDB fallback? | **Blocking** | Spike #2 (ADR-012) |
| Q8 | Aurora auto-pause window: 5 min (cheapest) or 24 h (never cold)? | Open | Measure real session patterns in Phase 3 |
| Q9 | Which AWS account will the stack actually run in? | **Blocking** | Account 118167167817 is inside Org `o-vf4k6i8kwy`; SCP `p-df5yhmjp` denies S3 create, RDS, Lambda, API Gateway, Cognito, MediaConvert, DynamoDB, EventBridge, ECR, SSM (service-scoped, all regions — verified 2026-09-08). Need a personal account or an SCP amendment. See `infra/terraform/README.md` |
| Q4 | HLS segment length (now 4 s) vs seek latency | Open | Provisional per §4.5; tune on device |

---

## 6. Retrospective

**2026-07-31 — Lazy-generator bug in `StorageProvider.open` (caught by the
API-contract tier).** `LocalDiskStorageProvider.open` was written as a generator
function, so its `StorageObjectNotFound` check ran on first iteration instead of
at call time — after `StreamingResponse` had already committed a 200. The unit
test masked it by calling `next()`. Fixes: eager existence check + inner
generator; ABC docstring now states raise-at-call-time as a binding contract;
unit test asserts the raise without iterating. Lesson (AP-01 family): when an
interface promises an exception, the *timing* of the raise is part of the
contract — and a unit test that massages the call pattern (`next(...)`) tests
the workaround, not the contract. The end-to-end contract test was the tier
that told the truth.
