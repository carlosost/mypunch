# mypunch

Hands-free boxing training app: HLS video streaming from a local Docker stack,
voice-controlled playback on tablets/phones (gloves on, no touching).

**Read `docs/PROJECT_MEMORY.md` first** — it is the authoritative source of truth
(charter, ADRs, data contracts). Every AI-assisted session starts there.

## Architecture & directory structure

```
mypunch/
├── docs/
│   └── PROJECT_MEMORY.md            # PMA: charter, ADR-001..010, contracts (read first)
├── memory/features/                 # per-feature spec files + Definition of Done
├── docker-compose.yml               # db + api + worker (shared hls_data volume)
├── .env.example                     # placeholders only; copy to .env
├── Makefile                         # up / down / test / lint / scan / logs / psql
├── media/inbox/                     # drop .mp4 files here (ADR-002, mounted read-only)
├── backend/
│   ├── Dockerfile                   # one image for api AND worker (ADR-004)
│   ├── alembic/versions/0001_...py  # reversible initial schema (ADR-010)
│   ├── features/                    # Gherkin specs (BDD, written before code)
│   ├── src/
│   │   ├── providers/               # ★ the cloud-ready seams (ADR-001)
│   │   │   ├── storage/
│   │   │   │   ├── base.py          #   StorageProvider ABC
│   │   │   │   ├── local.py         #   LocalDiskStorageProvider (Docker volume)
│   │   │   │   └── factory.py       #   get_storage_provider() — future: S3
│   │   │   └── transcoder/
│   │   │       ├── base.py          #   TranscoderProvider ABC
│   │   │       ├── local.py         #   FfmpegTranscoderProvider (subprocess)
│   │   │       └── factory.py       #   get_transcoder_provider() — future: MediaConvert
│   │   ├── repositories/            # Repository pattern; SQL + in-memory + factories
│   │   ├── models/                  # SQLAlchemy: users, videos, jobs, history, media_assets
│   │   ├── schemas/                 # Pydantic API contracts (additive-only)
│   │   ├── services/ingest.py       # inbox scan → register + enqueue (ADR-002/003)
│   │   ├── api/routes/              # handlers depend ONLY on interfaces (ADR-001)
│   │   ├── worker/main.py           # claim (SKIP LOCKED) → transcode → record
│   │   ├── db.py · config.py · observability.py · main.py
│   └── tests/                       # deterministic tier — factory-boundary mocks only
└── mobile/                          # Expo (RN New Architecture, dev build required)
    ├── App.tsx                      # library list → tap once → voice-only session
    └── src/
        ├── voice/commands.ts        # pure grammar + seek/rate math (jest-tested)
        ├── hooks/useVoiceCommands.ts# continuous recognition + auto-restart + dedupe
        ├── components/VoicePlayer.tsx # react-native-video + expo-keep-awake
        └── api/client.ts            # set API_BASE_URL to your machine's LAN IP
```

## Quickstart

Run `make` (or `make help`) to list every command.

**Backend:**

```bash
cp .env.example .env                 # then set POSTGRES_PASSWORD
make up                              # db + api + worker (migrations run on start)
cp ~/some-drill.mp4 media/inbox/     # videos arrive here (already pulled from Drive)
make scan                            # register + enqueue; worker transcodes to HLS
make test                            # deterministic tier — must be 100%
```

API docs: `http://localhost:8000/docs`.

**Mobile — first time:**

```bash
make lan-ip                          # then put this URL in mobile/src/api/client.ts
make mobile-install
make mobile-ios                      # or mobile-android; needs a connected device
```

Speech recognition needs a dev build — it does not work in Expo Go.

**Mobile — daily loop:**

```bash
make up                              # backend
make mobile                          # Metro dev server; leave it running
```

Then open the app on the phone. JS/TS edits hot-reload; you only need
`make mobile-ios` again after native changes (new native module, `app.json`
or `Info.plist` edits).

## Voice commands (ADR-009)

play · pause/stop · rewind/back (−5 s) · forward/skip (+5 s) ·
faster (+0.25×, max 2×) · slower (−0.25×, min 0.5×)

## Cloud migration path (ADR-001)

Implement `S3StorageProvider` and `MediaConvertProvider`, extend the two factory
switches, set `STORAGE_BACKEND=s3` / `TRANSCODER_BACKEND=mediaconvert`.
Route handlers and the worker require zero changes — enforced by `make lint`.

## License

MIT — see [LICENSE](LICENSE).
