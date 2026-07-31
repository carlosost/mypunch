# Feature 02 — Voice-Controlled HLS Player (React Native)

**Status:** Done
**ADRs:** ADR-006, ADR-009
**Gherkin:** `backend/features/voice_playback.feature`

## Contracts

- Consumes: `GET /v1/videos`, `GET /v1/videos/{id}` (`playback_url`), HLS stream.
- Command grammar (ADR-009): play · pause/stop · rewind/back (−5 s) ·
  forward/skip (+5 s) · faster (+0.25×, ≤2.0) · slower (−0.25×, ≥0.5).

## Implementation map

| Concern | File |
|---|---|
| Pure command parser + state transitions | `mobile/src/voice/commands.ts` |
| Pure mm:ss formatting for the counter | `mobile/src/format/time.ts` |
| Continuous recognition + auto-restart + dedupe | `mobile/src/hooks/useVoiceCommands.ts` |
| Player wiring (react-native-video, keep-awake) | `mobile/src/components/VoicePlayer.tsx` |
| API client | `mobile/src/api/client.ts` |

## UI

- Top-right HUD: play/pause state, current rate, last recognized command.
- Bottom-center counter: `mm:ss / mm:ss` (elapsed / total), added 2026-07-31 so
  seeks can be judged accurately by eye. Minutes are uncapped (no hours field).
- Render-cost note: playback position stays in a ref (updated 4×/s, no
  re-render); only the formatted whole-second string is state, and it is set
  only when it changes → at most 1 re-render/s.

## Constraints honored

- Parser and seek/rate math are pure functions (`commands.ts`) — unit-testable with
  no native modules (playbook AP-11: the component calls the same functions the
  tests exercise; no parallel implementation).
- Requires Expo dev build; documented in README (not available in Expo Go).

## Definition of Done

- [x] PMA updated (ADR-009)
- [x] Gherkin scenarios mapped to jest tests for the pure layer
- [x] Keep-awake held for the lifetime of the player screen
