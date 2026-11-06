# mypunch — AWS Migration Plan

**Status:** Proposed · **Date:** 2026-09-08
**Companion to:** `docs/PROJECT_MEMORY.md` (ADR-011 … ADR-017 record the binding decisions)

Decisions this plan is built on (owner, 2026-09-08):

| Decision | Choice | Consequence for this plan |
|---|---|---|
| Users | Single user now, multi-user later | Cognito from day one (migrating off custom JWT later is painful); schema stays multi-user-ready |
| Cost posture | Minimize idle cost | Serverless throughout; **no always-on compute, no NAT Gateway** |
| Ingest | Manual upload to S3, event-triggered transcode | No upload API, no Drive gateway, no inbox polling |
| IaC | Terraform (explicit learning goal) | Module-per-concern layout, remote state, phased apply |

---

## 1. Target architecture

```
        you (manual upload)
               │
               ▼
   ┌────────────────────┐   S3 event    ┌──────────────────┐
   │ S3: mypunch-source │──────────────▶│ λ ingest         │
   │ (originals)        │               │ register + submit│
   └────────────────────┘               └────────┬─────────┘
                                                 │ CreateJob
                                                 ▼
                                       ┌──────────────────┐
                                       │ AWS MediaConvert │
                                       └────────┬─────────┘
                                                │ HLS out
                                                ▼
   ┌──────────────┐  OAC   ┌────────────────────────────┐
   │  CloudFront  │◀───────│ S3: mypunch-media (HLS)    │
   └──────┬───────┘        └────────────────────────────┘
          │ signed cookies/URLs          ▲
          │                              │ EventBridge (job COMPLETE)
          ▼                              │
   ┌──────────────┐               ┌──────┴───────────┐
   │  iOS app     │               │ λ transcode-done │
   └──────┬───────┘               │ mark video ready │
          │ HTTPS + JWT           └──────┬───────────┘
          ▼                              │
   ┌────────────────────┐         ┌──────▼───────────────────┐
   │ API Gateway (HTTP) │────────▶│ λ api (FastAPI + Mangum) │
   │ Cognito authorizer │         └──────┬───────────────────┘
   └────────────────────┘                │ Data API (HTTPS)
                                         ▼
                              ┌──────────────────────────┐
                              │ Aurora Serverless v2     │
                              │ Postgres, min 0 ACU      │
                              └──────────────────────────┘
```

**What does not change:** `StorageProvider`, `TranscoderProvider`, the repositories, the
route handlers, the SQLAlchemy models, the Alembic migrations, and the entire mobile
playback/voice layer. That was the whole point of ADR-001 — this migration is the test
of whether that abstraction was real. If a route handler needs editing, the abstraction
leaked and the fix belongs in the provider, not the route.

**Dev loop is preserved:** `STORAGE_BACKEND=local` + `TRANSCODER_BACKEND=ffmpeg` keeps
the Docker stack working offline. Cloud is a factory switch, not a fork.

---

## 2. Component decisions and their trade-offs

### 2.1 Compute: Lambda + API Gateway HTTP API

FastAPI runs unmodified under [Mangum](https://github.com/Kludex/mangum), an ASGI→Lambda
adapter. HTTP API (not REST API) — cheaper, and it has a native Cognito JWT authorizer.

| | Chosen: Lambda | Rejected: Fargate/App Runner |
|---|---|---|
| Idle cost | $0 | $15–45/mo |
| Cold start | ~0.8–1.5 s | none |
| Code change | `handler = Mangum(app)` | none |

Cold start is the price of the cost posture. For a personal app opened a few times a
week, a one-second wait on the first request is acceptable; document it so it is never
mistaken for a bug.

### 2.2 Database: Aurora Serverless v2 (min 0 ACU) via the RDS Data API

This is the highest-risk choice and deserves the most scrutiny.

Aurora Serverless v2 [scales to zero](https://aws.amazon.com/about-aws/whats-new/2024/11/amazon-aurora-serverless-v2-scaling-zero-capacity)
when a minimum of 0 ACU is configured: it auto-pauses after a configurable idle period
(5 min – 24 h) and bills only storage while paused (~$0.10/GB-month). Resume takes up
to ~15 s.

**Why the Data API matters more than it looks.** The obvious design — Lambda inside the
VPC talking to Aurora over psycopg — drags in a **NAT Gateway (~$32/month)** the moment
those Lambdas also need to reach S3/MediaConvert/Secrets Manager. That single line item
would cost more than everything else in this architecture combined and silently destroy
the "minimize idle cost" decision. The RDS Data API is an HTTPS endpoint, so the
Lambdas stay **out of the VPC entirely**: no NAT, no interface endpoints, no VPC cold
start penalty.

Cost: SQLAlchemy speaks to the Data API through a third-party dialect, and Alembic over
that dialect is less-trodden ground. **This is spike #2 (§4).**

| Option | Idle cost | Code impact | Verdict |
|---|---|---|---|
| Aurora Serverless v2 + Data API | ~$0.10/mo storage | dialect swap only | **Chosen** |
| Aurora + Lambda in VPC | +$32/mo NAT | none | Rejected on cost |
| RDS t4g.micro | ~$12–15/mo | none | Rejected on cost |
| DynamoDB | ~$0 | rewrite every repository, lose Alembic | Fallback if spike #2 fails |

The Repository pattern means even the DynamoDB fallback is contained to
`src/repositories/` — business logic and routes are untouched either way.

### 2.3 Media delivery: CloudFront + private S3, and the HLS signing problem

Public buckets are not an option once this is on the internet. But **HLS is not one
file** — the player fetches `index.m3u8`, then every `seg_NNNN.ts` it references, using
*relative* URLs (a property this codebase deliberately enforces, ADR-006). A presigned
URL for the playlist therefore authorizes nothing for the segments, and playback dies
after the first request.

Two documented answers:

| Approach | How it works | Risk |
|---|---|---|
| **CloudFront signed cookies** (AWS's recommended path for HLS) | API sets `CloudFront-Policy/Signature/Key-Pair-Id` cookies covering a wildcard path; every subsequent segment request carries them automatically | AVPlayer's cookie handling in `react-native-video` is [known to be fiddly](https://github.com/TheWidlarzGroup/react-native-video/issues/1896) |
| **Manifest rewriting** ([AWS sample](https://github.com/aws-samples/amazon-cloudfront-protecting-hls-manifest-with-signed-url) using Lambda@Edge) | Each segment URL inside the `.m3u8` is rewritten with its own signature | Player-agnostic and robust; extra edge function + per-playback latency |

**This is spike #1 and it is the first technical task of the whole migration** — it is
the only item that could invalidate the design, so it gets de-risked before a line of
Terraform is written. Recommendation: attempt signed cookies; fall back to manifest
rewriting the moment it fights back.

### 2.4 Auth: Cognito now, not later

ADR-008 deferred auth because the app was LAN-only. **That justification dies the moment
the API has a public URL.** An unauthenticated endpoint serving your videos on the open
internet is not a soft risk.

Cognito over a hand-rolled JWT even for one user, because: API Gateway validates the
token natively (no auth code in the API at all), password handling/reset/MFA are someone
else's problem, and the single→multi-user step later is "add a user," not "replace the
auth system." The `users.password_hash` column becomes vestigial; `users.id` maps to the
Cognito `sub`.

### 2.5 Ingest: S3 event → Lambda → MediaConvert

You upload originals to `s3://mypunch-source/`. An S3 `ObjectCreated` event invokes the
ingest Lambda, which inserts the `videos` row and submits a MediaConvert job. A second
Lambda, triggered by the MediaConvert `COMPLETE`/`ERROR` event on EventBridge, flips
status to `ready`/`failed`.

Note what disappears: the polling worker, `transcode_jobs` as a queue, and
`POST /v1/videos/scan`. The `transcode_jobs` table stays as a **job history/audit
record** — same table, different role. `ACCEPTED_EXTENSIONS` moves to a bucket-level
filter (suffix rules on the event notification).

---

## 3. Phases

Each phase ends in a working system. Nothing is a big-bang cutover.

### Phase 0 — De-risk (spikes only, no infrastructure)
1. **Spike #1: HLS + CloudFront signing** — hand-build one CloudFront distribution over a
   private bucket with the existing HLS output; prove `react-native-video` plays it with
   signed cookies. Timebox: 1 day. Fallback: manifest rewriting.
2. **Spike #2: SQLAlchemy + Alembic over the Aurora Data API** — run migration 0001 and
   one repository query against a throwaway cluster. Timebox: half a day. Fallback: DynamoDB.
3. Record outcomes as ADR amendments. **Do not proceed until both are green.**

### Phase 1 — Terraform foundations
- Remote state (S3 bucket + state locking), `dev`/`prod` workspaces.
- Module layout: `network/` (minimal — no VPC needed for Lambda), `storage/`, `media/`,
  `data/`, `api/`, `auth/`, `observability/`.
- Cost guardrails **first**: AWS Budgets alert at $15/month, plus a billing alarm. This
  is cheap insurance against a misconfiguration quietly costing real money.
- DoD: `terraform apply` creates empty buckets and a paused Aurora cluster; `destroy`
  cleanly reverses it.

### Phase 2 — Media plane (backend still local)
- `S3StorageProvider` implementing the existing ABC (including the eager-raise contract
  from AP-12 — a lazy boto3 wrapper would reintroduce that exact bug).
- `MediaConvertProvider` implementing `TranscoderProvider`.
- Local API with `STORAGE_BACKEND=s3` proves the swap works **before** anything else moves.
- DoD: local `make up`, upload to S3, video transcodes via MediaConvert, plays in the app
  from CloudFront. Route handlers unchanged — verified by `git diff --stat src/api/`.

### Phase 3 — Control plane
- Lambda packaging (container image via ECR — matches the existing Dockerfile), Mangum handler.
- API Gateway + custom domain + ACM cert + Route 53.
- Aurora Serverless v2, Alembic run as a one-off task.
- Ingest and transcode-done Lambdas replace the polling worker.
- DoD: app works with the Mac powered off.

### Phase 4 — Auth
- Cognito user pool + app client; API Gateway JWT authorizer.
- Mobile: login screen, tokens in `expo-secure-store`, `Authorization` header in
  `client.ts` (one file — the Gateway pattern earns its keep here), 401 → refresh → retry.
- Backfill `user_id` on existing rows; **then** the three-phase NOT NULL migration (§3.4
  of the playbook) — not before.
- DoD: unauthenticated requests get 401; ATS cleartext exception removed from `app.json`.

### Phase 5 — Operations
- CloudWatch structured logs (the JSON logger already emits the right shape), metrics and
  alarms on the playbook's three signals: request rate, error rate, p99 latency.
- CI/CD: GitHub Actions → tests → build image → ECR → `terraform apply` on merge to main.
- Runbook: what to do when a transcode fails, how to replay a job, how to roll back.

### Phase 6 — Multi-user (deferred, when you actually invite someone)
Per-user S3 prefixes, video ownership and sharing rules, `user_id` NOT NULL, per-user
cost attribution. Explicitly **not** built now — the schema already accommodates it, and
speculative multi-tenancy is the classic way to slow a project down for no user.

---

## 4. Cost model

Assumes ~10 GB of video, a few sessions a week, one person.

| Service | Driver | Monthly |
|---|---|---|
| S3 (source + HLS) | ~10 GB standard | ~$0.25 |
| CloudFront | egress within perpetual free tier | ~$0 |
| Lambda + API Gateway | thousands of requests | ~$0 (free tier) |
| Aurora Serverless v2 | storage + ~10 ACU-hours active | ~$1.50 |
| Cognito | 1 user | $0 |
| Route 53 | hosted zone | $0.50 |
| **Recurring total** | | **≈ $2–5 / month** |
| MediaConvert | one-off, ~$0.01/min of video | ~$1–2 per batch |
| Domain | annual | ~$12/year |

**The traps that would break this model**, all avoided by design and worth re-checking at
every `terraform plan`: a NAT Gateway (~$32/mo), an idle RDS instance (~$15/mo), RDS Proxy
(~$15/mo), an always-on Fargate task (~$20/mo), and CloudWatch log retention left at
"never expire". Set retention to 14 days.

---

## 5. Risk register

| Risk | Impact | Mitigation |
|---|---|---|
| Signed-cookie playback fails on AVPlayer | Blocks the whole media plane | Spike #1 before any build; manifest-rewrite fallback documented |
| Alembic/SQLAlchemy over Data API is rough | Blocks the control plane | Spike #2; DynamoDB fallback contained to repositories |
| Aurora 15 s resume feels broken | Poor first impression each session | Splash/loading state in the app; consider a 24 h auto-pause window so daily use rarely hits a cold cluster |
| Cost surprise from a misconfiguration | Real money | Budget alarm in Phase 1, before any billable resource |
| Free Apple ID 7-day app expiry | App stops launching weekly | Unrelated to AWS but now the main friction — resolve with a paid developer account and TestFlight |
| `ios/` regeneration wipes the fmt patch + signing | Broken builds | Move both into an Expo config plugin during this work |

---

## 6. Open questions

| # | Question | Resolve by |
|---|---|---|
| A1 | Signed cookies vs manifest rewriting? | Spike #1 |
| A2 | Data API dialect vs DynamoDB? | Spike #2 |
| A3 | Auto-pause window — 5 min (cheapest) or 24 h (never cold)? | Measure real usage in Phase 3 |
| A4 | Keep `transcode_jobs` as audit history, or drop it? | Phase 3 design review |
| A5 | Domain name for the API? | Before Phase 3 |
