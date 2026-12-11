# mypunch — Resume Plan

**Status:** Approved by owner 2026-12-11 · **Date:** 2026-12-11
**Scope:** Get the project back to a known-good state, fix what is broken, refresh what is
outdated, build the next features, then continue the AWS migration.

Every claim cites its evidence (file:line, command output, or a primary source checked on
2026-12-11). Items **not** verified are listed in §8. No code has been changed.

---

## 1. Where you stopped

| Date | Evidence | What happened |
|---|---|---|
| 2026-07-31 | commits `b0bbeb6`…`fc8faea` | MVP done: Feature 01 (inbox → HLS) and Feature 02 (voice player). Gym testing led to ADR-009 amendments. |
| 2026-09-07 | `mobile/.expo/xcodebuild.log:892` | **Last iOS build failed on signing**, not compilation: *"No profiles for 'com.carlosost.mypunch' were found"* (free Apple ID profile expired). |
| 2026-09-08 | `docs/AWS_MIGRATION_PLAN.md`, ADR-011…016 | AWS migration planned. Account found blocked by an Org SCP (PMA Q9). |
| 2026-11-06 | commit `7c2d126 "infra"` | Plan + Terraform Phase 1 committed. Playbook removed from repo (now at `~/Projects/GENERAL_ENGINEERING_PLAYBOOK.md`). |
| — | no `.terraform/`, no lock file, CLI not installed | **Terraform never ran.** Nothing exists in AWS. |

**In one sentence:** the local MVP is complete and works end-to-end today; the mobile app
has not been buildable since September (signing); the AWS migration never started.

---

## 2. Health check (verified 2026-12-11)

| Check | Result | How |
|---|---|---|
| Mobile unit tests | ✅ 51/51 | `npx jest` |
| Backend unit tests | ✅ 35/35, in a 3.12 venv **and** in Docker | `make test` (1 starlette/anyio deprecation warning) |
| Architectural lint | ✅ | `make lint` |
| Stack rebuild | ✅ `make up --build` healthy (api, worker, db) | `docker compose ps` |
| Data from July | ✅ volumes `mypunch_pg_data`/`mypunch_hls_data` intact; 2 videos `ready`; 2 jobs `done`; 35 `watch_history` rows | `GET /v1/videos`, `psql` |
| Scan idempotency | ✅ `{"registered": [], "skipped": 2}` | `make scan` |
| HLS streaming | ✅ playlist 200; segment 200 `video/mp2t` 2.3 MB; missing segment → 404 `NOT_FOUND` envelope | `curl` |
| FFmpeg in rebuilt image | ✅ ffmpeg 7.1.6 (Debian 13) transcodes a real `.MOV` clip | ran inside worker in a temp dir (DB untouched) |
| iOS build | ❌ last attempt failed (signing) | `.expo/xcodebuild.log` |
| Terraform | ⚠️ never initialized; CLI not installed | `command -v terraform` |
| CI | none | no `.github/` |

Stack was stopped again afterwards (`make down`, volumes kept).

---

## 3. Findings

### 3.1 Backend bugs and gaps

| # | Finding | Evidence | Impact |
|---|---|---|---|
| B1 | **Jobs can get stuck in `running` forever.** Claim commits `running` before transcoding; `claim_next` only selects `queued`; no code resets stale `running` jobs. | `backend/src/repositories/job_repository.py:48`; no reaper found by `grep RUNNING` | A worker crash mid-transcode leaves the video `transcoding` permanently. |
| B2 | **No way to retry a failed video.** Scan skips any known filename regardless of status; no retry endpoint. | `backend/src/services/ingest.py:51`; `grep -i retry\|requeue` → nothing | Failed video fixable only by renaming the file or editing the DB. |
| B3 | **Unhandled exceptions logged without stack trace.** | `backend/src/main.py:92` (no `exc_info`) | 500s undiagnosable. |
| B4 | `has_pending_for_video()` used only by a test. | only `tests/test_ingest_service.py:23` | Dead code, or the guard B2 needs. |
| B5 | (Low) Concurrent scans can race into the `UNIQUE(source_filename)` constraint → 500. | `ingest.py:51` + `alembic/versions/0001_initial_schema.py:34` | Single user; unlikely. |
| **B6** | **The 4 s HLS segment setting has never taken effect — real segments are 8.33 s.** FFmpeg can only cut at keyframes; libx264's default keyframe interval (250 frames) at the source's 30 fps = 8.33 s. | Live playlist: `#EXT-X-TARGETDURATION:8`, `#EXTINF:8.333333`; `ffprobe` source: `hevc, 30/1`; command in `backend/src/providers/transcoder/local.py` has no `-g`/`-force_key_frames` | PMA Q4 ("4 s segments vs seek latency") was being tuned on a value that wasn't applied. Fix needs re-transcoding existing videos (depends on B2). |

Also: sources are **HEVC** (iPhone). PMA Q2 ("use `-c copy` when source is already H.264")
therefore doesn't apply to your actual footage — re-encoding stays necessary.

### 3.2 Mobile gaps

| # | Finding | Evidence |
|---|---|---|
| M1 | Library list loads once; a video finishing transcoding stays greyed out until app restart. | `mobile/App.tsx:35` |
| M2 | Watch history written (35 rows exist) but never read — Feature 04. | PMA §4; only `recordHistory` in `client.ts` |
| M3 | `API_BASE_URL` hard-coded to a LAN IP. | `mobile/src/api/client.ts:11` |
| M4 | `SafeAreaView` from `react-native` is deprecated since SDK 54 (still present in RN 0.88.2). | `mobile/App.tsx` import; Expo SDK 54 changelog |

### 3.3 Documentation drift

| # | Finding | Evidence |
|---|---|---|
| D1 | Playbook cited 12× in 10 files, no longer in repo. The shared copy is a newer superset (1709 vs 1468 lines, adds AP-19/20); all 14 cited sections still exist in it. | `git show --stat HEAD`; diff of both copies |
| D2 | "ADR-011 … ADR-017" — only ADR-016 exists. | `docs/AWS_MIGRATION_PLAN.md:4` |
| D3 | Feature 01 spec says "`.mp4` only" (ADR-002 amended to `.mp4/.mov/.m4v`). | `memory/features/feature-01-ingest-hls.md:9` |
| D4 | README tree has no `infra/`. | `grep infra README.md` → nothing |
| D5 | Untracked `me.json` in repo root. | `git status` |
| D6 | Podfile comment says remove the fmt workaround at "SDK ≥ 56 / RN ≥ 0.83" — inconsistent: RN 0.83 is **SDK 55**, which already ships fmt 12.1.0. | `mobile/ios/Podfile:53`; `react-native@0.83.10` fmt.podspec = 12.1.0 (0.81.5 = 11.0.2) |
| D7 | PMA Q4 describes segments as 4 s; they are 8.33 s (B6). | PMA §5 |

### 3.4 Outdated tools and dependencies

| Area | In repo | Latest (2026-12-11) | Assessment |
|---|---|---|---|
| Expo SDK / RN | 53 / 0.79.6 | **58.1.2 (npm `latest`)** / 0.88.2 · 59.0.0 is tagged `next` (pre-release) | 5 majors behind → Phase 3. |
| `expo-speech-recognition` | ^2.1.1 | 58.2.0 (same repo jamsch, re-versioned to SDK majors) | All options you use still exist in 58.2.0 types. |
| `react-native-video` | ^6.16.1 | 6.20.0 | **≥ 6.19.1 mandatory before SDK 56** (bridgeless crash fix, PR #4855). |
| jest / jest-expo | 29 / 53 | jest-expo 58 → Jest 30 | Bump at SDK 58. |
| TypeScript | ~5.8 | `expo install --fix` bumps to 6.0.3 at SDK 56 | Accept or exclude. |
| FastAPI / uvicorn | 0.116.1 / 0.35.0 | 0.167.0 / 0.56.0 | Pre-1.0 — read changelogs. |
| SQLAlchemy / psycopg / alembic / pydantic | 2.0.41 / 3.2.9 / 1.16.4 / 2.11.7 | 2.1.10 / 3.3.10 / 1.20.1 / 2.14.4 | Minor bumps. |
| pytest | 8.4.1 | 9.2.0 | Major (dev only). |
| Python / Postgres | 3.12 / 16 | supported until 2028-10 / 2028-11 | **No urgency.** Don't use the Mac's system Python 3.15: pinned `pydantic-core` has no 3.15 wheel. |
| Terraform AWS provider | `~> 5.60` | 6.75.0 | Major behind; nothing applied → bump before first `init`. |
| Terraform CLI | `>= 1.10` | 1.17.3 | Fine; not installed. |
| Mangum | planned | 0.22.0 (2026-08-22) | Alive. |
| `sqlalchemy-aurora-data-api` | planned (ADR-012) | 0.5.0, **last release 2023-12-30**; open issues on SQLAlchemy 2.0 (#43) and Alembic (#41) | **Effectively unmaintained → replace (§3.5).** |

### 3.5 Architecture: still sound, with one change for the cloud phase

- **Local architecture:** provider/factory seams are real (lint passes; routes touch only interfaces). Keep.
- **Voice/audio session (ADR-009):** most fragile area; the upgrade touches it (speech-recognition 3.1+ emits new `interrupted`/`audio-capture` errors; react-native-video 6.20 makes `disableAudioSessionManagement` per-view). Re-test on device at every SDK step.
- **AWS database (ADR-012) — the Data API + dialect path should be replaced.** New options exist since the plan was written:

| Option | Idle cost | Cold start | Code impact | Key risk |
|---|---|---|---|---|
| **Aurora DSQL** + `aurora-dsql-sqlalchemy` 1.3.0 (awslabs, 2026-09-24) | ~$0 (free tier: 100k DPU, 1 GB) | none (no pause) | Medium: engine swap; migrations one DDL per transaction; likely a thin custom Alembic impl; drop `SKIP LOCKED` (fine — queue becomes audit history in cloud) | Alembic integration unproven; PG subset (FKs only since 2026-08, no enums/triggers) |
| **Aurora PostgreSQL "express configuration"** (2026-03; IAM-only internet gateway, no VPC) + Serverless v2 min 0 ACU | storage + ~cents per wake | ~15–30 s resume | **None:** stock psycopg/SQLAlchemy/Alembic, IAM token as password | Unverified: min 0 ACU on express, gateway pricing, resume time vs API Gateway 30 s timeout |
| **Neon** free (aws-us-east-1) | $0 | a few hundred ms | None (connection string) | Third-party data; free quota exhaustion suspends compute |
| Aurora + Data API + old dialect (current plan) | ~cents | ~15 s | High | **Unmaintained dialect** — drop |
| Classic public Aurora + IAM | ~$3.65 public IPv4 | ~15–30 s | None | Port 5432 open to the internet; IPv4 cost eats the budget — drop |
| DynamoDB | ~$0 | none | Full repository rewrite, lose Alembic/FKs | Last resort |

Sources: AWS Aurora DSQL user guide (compatibility, quotas, release notes, pricing), Aurora express-configuration guide (doc page confirmed live), `aurora-dsql-sqlalchemy` on PyPI (confirmed), Neon pricing/docs, Data API limitations page. Prices are from the research pass and must be rechecked at spike time.

### 3.6 Local environment

| Issue | Evidence | Fix (you run it) |
|---|---|---|
| npm cache has root-owned files | `npm view` → `EPERM` | `sudo chown -R 501:20 ~/.npm` |
| Terraform not installed | `command -v terraform` | `brew install terraform` |
| AWS CLI is v1 (1.45.42) | `aws --version` | Consider v2 (v1 support status not verified) |
| Xcode 26.6, Node 22.22 | `xcodebuild -version`, `node --version` | ✅ Meet every SDK up to 58 (max min: Xcode 26.4, Node ^22.13) |
| Docker | ✅ working now | — |

---

## 4. Decisions (owner, 2026-12-11)

| Topic | Decision |
|---|---|
| Playbook | **Symlink** `GENERAL_ENGINEERING_PLAYBOOK.md → ../GENERAL_ENGINEERING_PLAYBOOK.md` in the repo root. |
| `me.json` | **Add to `.gitignore`.** |
| Cloud | Continue AWS on a **personal account**. |
| Cloud DB | Evaluate alternatives to the Data API dialect (→ §3.5, Phase 6). |
| iOS signing | **Free Apple ID** (accept 7-day re-install). |
| Expo | **Step SDK by SDK, up to the latest stable = 58.1.2** (59 is still `next`). |
| Priority | **Features before AWS.** |
| Order | **Expo upgrade (P4) before features (P5)** (Q-F). |
| B6 re-transcode | **Approved** to re-encode the 2 existing videos (Q-I). |
| Feature 04 | Offer **"continue / from start"**; restart word **"again"**; library **shows progress**; keep **only the latest** position per video; **no** save on app background (Q-G). |
| Feature 05 | **Retired** (Q-H); **drop `media_assets`** via reversible migration and delete the model (Q-K). |
| Voice engine | Keep SFSpeechRecognizer; fix V1–V3 + prefix **"punch"** on SDK 53 before upgrading; min iOS **17**; echo-cancellation test after upgrade; no Bluetooth remote. Details: `docs/VOICE_EVALUATION.md` §6. |
| Voice grammar | **"again" becomes restart** (no longer rewind; "rewind"/"back" stay). Continue prompt answers: **"continue" / "again"** — no parser precedence change needed (Q-J). |

---

## 5. Phase order

```
P0 Environment ─▶ P1 Docs ─▶ P2 Backend fixes+deps ─▶ P3 CI ─▶ P4 Expo 53→58 ─▶ P5 Features 04, 05 ─▶ P6 AWS
```

Rationale for P4 before P5 (see Q-F): building features on SDK 53 and then upgrading five
majors means re-testing those features at every step and possibly rewriting UI that uses
deprecated APIs (M4). Upgrading first means features are built once, on the final stack.

---

## 6. The plan

### Phase 0 — Environment (½ day)

1. `sudo chown -R 501:20 ~/.npm`; `brew install terraform`.
2. ~~Backend in Docker~~ — **done today** (§2).
3. iOS baseline on the current SDK 53, before any upgrade:
   - Xcode → `mobile/ios/mypunch.xcworkspace` → target *mypunch* → Signing & Capabilities → your personal team (pbxproj has `DEVELOPMENT_TEAM = Q8LVF45XNQ`).
   - `make up`, `make lan-ip` (update `client.ts` if the IP changed), `make mobile-ios`.
   - **Voice smoke test** (reused at every later step): list loads · video plays with audio · play · pause · rewind · rewind 10 · forward 20 · faster ×2 · slower · normal · exit · no audio ducking while speaking · no crash.
   - If SDK 53 fails to build on Xcode 26.6 for a non-signing reason, record it and go to Phase 4.
4. **Voice fixes S1 + S2** (see `docs/VOICE_EVALUATION.md`; decided V-A, V-B) — tests first, on SDK 53:
   - **V1** `maxAlternatives: 1` and read `results[0]` (`useVoiceCommands.ts:87`).
   - **V2** parse only transcript text not yet consumed (reset on shrink / leading space / `isFinal` / restart); jest tests for re-fire.
   - **V3** check `supportsOnDeviceRecognition()` on the phone, then `requiresOnDeviceRecognition: true`; fix ADR-009's "on-device" statement to match.
   - **Prefix "punch"**: command must immediately follow it; `VOICE_PREFIX` constant; update `contextualStrings`, Gherkin (`voice_playback.feature`) and jest; ADR-009 amendment.
   - Gym tally before/after (commands said / executed / false triggers per 10 min, same drill video). Note which words caused false triggers — then decide whether to drop the risky synonyms `go`/`hold`/`next`/`ahead`/`reset`/`start` (kept for now, decision V-E).
- **DoD:** app plays a video with voice control on the phone; voice baseline measured with S1+S2.

### Phase 1 — Repo and docs hygiene (1–2 h)

1. `me.json` → `.gitignore`.
2. Symlink the playbook; add a README note: *"§/AP-xx references point to the shared playbook (symlink). On a fresh clone the link dangles until `~/Projects/GENERAL_ENGINEERING_PLAYBOOK.md` exists."* CI must not depend on it.
3. Fix D2, D3, D4, D6 (comment → "remove at SDK ≥ 55"), D7 (Q4 note: actual 8.33 s, see B6).
4. PMA: add a **"Current status / next step"** block at the top, updated at the end of every session; record §2 results and §4 decisions; close Q9 (personal account); update Q2 (sources are HEVC).
- **DoD:** no dangling references; PMA reflects reality.

### Phase 2 — Backend fixes, then dependency refresh (1–2 days)

Gherkin scenario first, then test, then code (your process):

1. **B3** — `exc_info` on the catch-all log.
2. **B1** — requeue `running` jobs whose `started_at` is older than the transcode timeout (1800 s exists in `local.py`); cap `attempts` so a poison file can't loop.
3. **B2** (+ B4) — retry path for `failed` videos: `POST /v1/videos/{id}/retry` (additive v1 contract; update PMA §3.2), guarded by `has_pending_for_video`.
4. **B6** — force keyframes at the segment interval (e.g. `-force_key_frames "expr:gte(t,n_forced*{segment_seconds})"`); add a test asserting the flag is in the command; re-transcode the 2 existing videos via the new retry/requeue path and confirm `#EXT-X-TARGETDURATION:4`. Then do the Q4 on-device tuning with the real value.
5. **B5** — only if trivial (`IntegrityError` → skipped).
5b. **Retire Feature 05** — migration `0002` drops `media_assets` (reversible); delete the model + export; `make test`; `alembic downgrade -1 && alembic upgrade head` on the local DB to prove reversibility.
6. Dependency bumps, **one group per commit**, `make test` after each: SQLAlchemy+psycopg+alembic → pydantic(+settings) → FastAPI+uvicorn+httpx (check deprecation warning gone) → pytest 9. Python 3.12 and Postgres 16 stay.
- **DoD:** `make test`, `make lint` green; scan → ready → play end-to-end; segments 4 s.

### Phase 3 — Minimal CI (½ day)

GitHub Actions on push/PR: backend `pytest` on Python 3.12, `make lint`, mobile `jest` on Node 22. No deploy, no playbook dependency. Placed here so every upgrade step in Phase 4 is checked automatically.

### Phase 4 — Expo SDK 53 → 58, one step at a time (3–5 days)

Each step: branch `upgrade/sdk-N` → read the linked changelog → `npx expo install expo@^N.0.0 --fix` → merge native template changes from the Expo upgrade helper (you commit `ios/`; **never run bare `expo prebuild`** — from SDK 57 it cleans native folders by default) → `npx pod-install` → `npx expo-doctor` → `make mobile-test` → `make mobile-ios` → **voice smoke test** → merge.

| Step | RN | Must-do items for this app | Source |
|---|---|---|---|
| **0 (on 53)** | 0.79 | Bump `react-native-video` to ^6.20.0 first and smoke-test (6.20 changes `disableAudioSessionManagement` to per-view — re-check mic + video audio mixing). Isolates that risk from the SDK steps. | rnv releases |
| **54** | 0.81.5 | Merge template Podfile lines enabling prebuilt RN core (`RCT_USE_RN_DEP`, `RCT_USE_PREBUILT_RNCORE`); keep the fmt workaround (RN 0.81.5 still ships fmt 11.0.2). `expo-speech-recognition` → 3.x (removed helper exports — none used). `SafeAreaView` warning → migrate to `react-native-safe-area-context` (M4). | expo.dev/changelog/sdk-54 |
| **55** | 0.83.10 | **Remove the fmt workaround** (fmt 12.1.0). Remove `newArchEnabled` from `app.json` and `Podfile.properties.json` (Legacy Arch dropped). Handle new speech errors `interrupted` / `audio-capture` in the `error` handler (restart path already via `end`). | expo.dev/changelog/sdk-55; expo/expo#44229 |
| **56** | 0.85.3 | **iOS deployment target 15.1 → 17.0** (decision V-C; 16.4 is Expo's minimum, 17 is needed for voice step S3) (Podfile hard-codes 15.1; speech-recognition 56 podspec requires 16.4). Requires rnv ≥ 6.19.1 (done in step 0). `expo-speech-recognition` ^56. TypeScript → 6.0.3 via `--fix`. jest-expo needs `@react-native/jest-preset` peer. `fetch` is now `expo/fetch` — re-test `client.ts`. | expo.dev/changelog/sdk-56 |
| **57** | 0.86.3 | Use latest 57.0.x (fixes Hermes v1 regressions). Low-risk step. | expo.dev/changelog/sdk-57 |
| **58** | 0.88.2 | iOS **scene-based lifecycle** (`SceneDelegate.swift`, `UIApplicationSceneManifest`) — port from upgrade helper; strict RN TypeScript API default; **jest 29 → 30**; speech-recognition 58.0.2: `requiresOnDeviceRecognition: true` now errors on unsupported locales (you use `false` — no impact, but note it). | expo.dev/changelog/sdk-58; expo.fyi/ios-scene-lifecycle |

After SDK 58:
- **Voice S3** (`docs/VOICE_EVALUATION.md`): patch `expo-speech-recognition` 58.x to enable voice processing with `voiceProcessingOtherAudioDuckingConfiguration = (enableAdvancedDucking: false, duckingLevel: .min)`; gym tally vs the Phase 0 baseline; keep only if recognition improves **and** the video stays audibly loud. Patch delivered via config plugin or patch-package, documented in ADR-009. If S1–S3 are still not good enough → S4 Vosk prototype.
- Move remaining `ios/` customizations (signing team, any Podfile tweaks) into an Expo **config plugin**, so native folders can be regenerated safely.
- **M1** pull-to-refresh on the library; **M3** move `API_BASE_URL` to `app.json` `extra`/env (it changes again in Phase 6).
- Update ADR-009 with any audio-session changes found during smoke tests.
- **DoD:** SDK 58 app builds with free signing, passes the smoke test; jest + CI green.

### Phase 5 — Features (before AWS)

#### Feature 04 — "Watch-history UI + resume" (PMA §4: *Planned, endpoint + table shipped*)

What is documented / built:
- Table `watch_history(id, user_id NULL, video_id, position_seconds, watched_at)` — PMA §3.1, `backend/src/models/watch_history.py`.
- Write-only endpoint `POST /v1/videos/{id}/history` → 201 — PMA §3.2, `videos.py:142` ("used later for resume").
- Repository has only `record()`; **no read endpoint** exists.
- The app saves position on **pause**, **exit**, and **end of video** (`VoicePlayer.tsx:95,130,184`) — *not* when the app is backgrounded or killed, so the last saved position can be stale.
- 35 rows recorded so far (§2).
- Conflict to note: the spoken word **"resume" already means `play`** (`mobile/src/voice/commands.ts:50`).
- No spec file, no Gherkin, no UI design.

**Decided behaviour (Q-G):**
1. Opening a video that has a saved position (and isn't finished) offers **"continue / from start"** before playback.
2. Voice word **"again"** = restart from 0:00.
3. Library list shows progress per video (e.g. `12:30 / 35:00` or a bar).
4. Only the **latest** position per video is kept.
5. Position is saved on pause / exit / end only (unchanged; no background save).

**Voice grammar changes (decided, Q-J)** — `mobile/src/voice/commands.ts:50-51`:
- Remove `again` from the rewind pattern `(rewind|back|again)`; add a new command **`again` → restart at 0:00**.
- Add a new command **`continue`** (not currently used by any pattern) → seek to saved position. Spoken prompt answers: **"punch continue" / "punch again"** (prefix rule from Phase 0). The prompt is spoken-answerable; on-screen buttons remain as touch fallback.
- "start" keeps meaning *play* — no conflict, since "from start" is not used.
- Watch for recognizer confusion: "continue" vs existing words, and "again" said while a "rewind 10" amendment window is open (`SEEK_AMEND_WINDOW_MS`, `VoicePlayer.tsx`). Cover in jest, then on device.
- ADR-009 amendment; tests first. Note: no existing jest test or Gherkin scenario covers "again" (`grep` of `commands.test.ts` and `voice_playback.feature`) — the current rewind behaviour was untested, so add a test pinning "again" → restart and one asserting "again" no longer rewinds.

**"Only the latest" implications** (evidence: 35 rows today, covering 2 videos; `users` has 0 rows):
- Schema migration: unique on `(video_id, user_id)` so each video has one row; repository `record()` becomes an upsert.
- `user_id` is always NULL today, and Postgres treats NULLs as distinct in UNIQUE constraints → needs `UNIQUE NULLS NOT DISTINCT` (Postgres ≥ 15; you run 16). **Check this clause in the Phase 6 DB spike** (Aurora DSQL support not verified). The deterministic test tier uses SQLite, which doesn't support this clause → the upsert needs a Postgres-backed test or a dialect-aware implementation (playbook AP-13 territory: test/prod parity).
- Per ADR-010, the data clean-up (keep the newest row per video) and the schema change go in **separate, reversible migrations**: `0003` data dedupe → `0004` unique constraint. Note the dedupe's downgrade cannot restore deleted rows — state that explicitly in the migration (or back up the table first).

**API (additive to v1):** add `last_position_seconds: float | null` to `VideoOut` — one field gives both the library progress and the continue prompt, no extra request. (Alternative: a `GET /v1/videos/{id}/history` endpoint; not needed for the decided behaviour.)

**Work order:** `memory/features/feature-04-resume.md` + Gherkin → grammar change + jest → migrations 0002/0003 → repository upsert/read → `VideoOut` field → mobile: continue/from-start prompt (voice), "again" command, progress in list → device smoke test → PMA §3.1/§3.2/§4, ADR-009 amendment.

#### Feature 05 — "Audio lessons / AI comparison" → **Retired** (Q-H)

What existed: charter line (PMA:22), ADR-008 mention ("AI media association"), `media_assets` table + `MediaAsset`/`MediaAssetKind` model (`backend/src/models/media_asset.py`, exported in `models/__init__.py`). No endpoint, repository, spec or test uses it. **Table has 0 rows** (verified).

Retirement work (Phase 1 docs + Phase 2 code):
- PMA §4: Feature 05 → *Retired (2026-12-11, owner decision)*; amend charter and ADR-008 (append-only: mark as amended, don't delete).
- **Decided (Q-K):** reversible migration **drop `media_assets`** (downgrade recreates it exactly as in 0001) + delete `backend/src/models/media_asset.py` and its export in `models/__init__.py`; update README tree and PMA §3.1. Do it in **Phase 2** (before Feature 04's migrations), so numbering becomes: `0002` drop `media_assets` → `0003` history dedupe (data) → `0004` history unique constraint (schema).

### Phase 6 — AWS migration (personal account)

Pre-flight (new):
1. Personal account; `aws sts get-caller-identity`.
2. Update `infra/terraform/backend.tf` bucket (hard-coded `…-118167167817`) and README blocker section.
3. AWS provider `~> 5.60` → `~> 6.x` before the first `init`; commit `.terraform.lock.hcl`.
4. **ADR-012 amendment**: replace the Data API dialect path. New **spike #2**, in order, each time-boxed:
   1. **Aurora DSQL** — run Alembic history 0001 (custom impl for `auroradsql`, non-transactional DDL), UUID/timestamptz/FK/UNIQUE round-trips, connect from a non-VPC Lambda. *Kill criterion:* Alembic needs more than a thin shim.
   2. **Aurora PostgreSQL express configuration** — verify min 0 ACU works on it, any gateway/IPv4 bill line after a few days, resume latency vs API Gateway's 30 s limit.
   3. **Neon free** — 30-minute connection-string check as off-AWS fallback.
5. Re-verify prices in plan §4 against current AWS pricing.

Then the existing `AWS_MIGRATION_PLAN.md`: spike #1 (CloudFront signed cookies vs manifest rewrite) → Phase 1 (budget alarm **first**, confirm email) → Phases 2–6. Note: the free-Apple-ID 7-day expiry remains the main friction once the app no longer needs the Mac (plan risk register) — revisit then.

---

## 7. Open questions

| # | Question | Why it matters |
|---|---|---|
| ~~Q-F~~ | Resolved: Expo upgrade before features. | — |
| ~~Q-G~~ | Resolved (§4). | — |
| ~~Q-H~~ | Resolved: Feature 05 retired. | — |
| ~~Q-J~~ | Resolved: "again" = restart; prompt answers "continue" / "again". | — |
| ~~Q-K~~ | Resolved: drop `media_assets`. | — |
| ~~Q-I~~ | Resolved: re-transcode approved. | — |
| — | Still open from PMA: Q3 (wake word), Q4 (segment length — now with real 4 s), Q5 (`VIDEO_VOLUME`). | Tuned during smoke tests. |

---

## 8. Not verified (so not claimed)

- That SDK 53 still builds on Xcode 26.6 (Phase 0 step 3).
- Whether the SDK 58 scene lifecycle is strictly required when building with Xcode 26.6 (vs 27).
- That react-native-video v6 builds against RN 0.87/0.88 prebuilt core.
- That `expo-file-system/legacy` was removed in SDK 55 (irrelevant: not imported).
- Alembic on Aurora DSQL; min 0 ACU and pricing for Aurora express configuration; current AWS prices.
- AWS CLI v1 support status.
