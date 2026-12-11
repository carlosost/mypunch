# mypunch — Voice Control Evaluation

**Status:** Approved by owner 2026-12-11 · **Date:** 2026-12-11
**Question:** Is the current way of listening for voice commands robust? Are there better
options — including Siri or a free AI library?

Evidence rules as in `RESUME_PLAN.md`: every claim cites code, a primary source, or is
marked UNVERIFIED. No code was changed.

---

## 1. Short answer

1. **The approach is reasonable, but the implementation has two real bugs and one wrong
   setting that likely explain a good part of the problems seen in the gym.** Fixing them is
   cheap and should come before any engine change.
2. **No engine — Apple, Siri, or open-source AI — can tell your "stop" from the coach's
   "stop" on its own.** The core problem is that the mic hears the speaker. That needs a
   *gate*: echo cancellation, a prefix word the coach never says, your-voice-only
   verification, or a physical button.
3. **Siri is not a good fit** (needs "Hey Siri" before every command; likely blocked while
   the app uses the mic; the Siri capability is not available to free accounts).
4. **Best free AI option:** **Vosk** (closed-vocabulary, on-device, Apache-2.0) via
   `react-native-vosk`, with **sherpa-onnx** as the higher-ceiling alternative.
   Picovoice — technically the best fit — is **no longer free** for personal use.

---

## 2. How it works today

`expo-speech-recognition` (v2.1.5 installed) wraps Apple's `SFSpeechRecognizer` — a general
dictation engine. The app listens continuously, takes the transcript, and finds the last
command word with regexes (`mobile/src/voice/commands.ts`), with a 900 ms de-duplication
window and auto-restart when iOS ends the session (`mobile/src/hooks/useVoiceCommands.ts`).

Problems already recorded (ADR-009 amendments, PMA Q3/Q5): commands lost to the coach's
voice; echo cancellation ducked the video; native crash when changing the audio mode or
using Bluetooth input.

---

## 3. Findings in the current implementation

| # | Finding | Evidence | Effect |
|---|---|---|---|
| V1 | **The app parses the *least* likely guess.** `event.results` is a list of up to 5 *alternative* transcriptions of the same speech, not time segments. The app reads the **last** one. | `useVoiceCommands.ts:87` (`results[results.length - 1]`); library: `results` = `result.transcriptions.prefix(maxAlternatives)`, `maxAlternatives` default **5** (`node_modules/expo-speech-recognition/ios/ExpoSpeechRecognitionModule.swift`, `SpeechRecognitionOptions.swift:15`); Apple: transcriptions are *"sorted in descending order of confidence"* (developer.apple.com/documentation/speech/sfspeechrecognitionresult/transcriptions) | Whenever iOS offers several guesses, the worst one is used → missed or wrong commands. **Fix: `maxAlternatives: 1` + `results[0]`.** How often iOS returns >1 for partial results: UNVERIFIED. |
| V2 | **Old commands can fire again.** The transcript is cumulative (`formattedString` = *"the entire transcription"*); every new partial result (e.g. the coach talking) re-sends the whole text, and the parser picks the last command word in it again. The dedupe only blocks repeats within 900 ms. | `commands.ts:127` (dedupe), `parseCommand`; Apple `SFTranscription.formattedString` doc; reset behaviour varies by iOS version (Apple forum thread 762952; iOS 26 behaviour UNVERIFIED) | A "rewind" can repeat until a newer command, a pause or a restart clears it. **Fix: remember how much of the transcript was already consumed; parse only new text.** |
| V3 | **Recognition runs on Apple's servers, not on-device — contradicting ADR-009.** | `useVoiceCommands.ts:46` `requiresOnDeviceRecognition: false`; PMA:239 says *"on-device… works offline"*; Apple: server tasks are stopped after **one minute**, and devices *"may be limited in the number of recognitions… per day"*; on-device *"these limits do not apply"* (SFSpeechRecognizer doc; WWDC19 session 256) | Needs gym Wi-Fi/data; ~30–60 forced restarts per hour (commands spoken during each ~300 ms+ restart gap are lost); possible daily throttling. **Fix: `requiresOnDeviceRecognition: true`** after checking `supportsOnDeviceRecognition()` on your phone. Accuracy may differ (Apple: "may be better on server") — test. |
| V4 | **Command words collide with coaching speech.** `go`, `start`, `stop`, `hold`, `back`, `next`, `ahead`, `reset` are all commands. | `commands.ts` `GRAMMAR` | Coach saying "stop… back to guard" → pause + rewind. This is PMA Q3, still open. |
| V5 | Mic hears the speaker; echo cancellation was turned off because it ducked the video. | `useVoiceCommands.ts` comments; ADR-009 amendment | The root cause behind V4 and "commands lost to the coach". |

V1–V3 are small code changes. V4–V5 are the real design problem.

---

## 4. Options for the real problem (speaker audio reaching the mic)

### 4.1 Gates that work with any engine

| Gate | How | Evidence / status |
|---|---|---|
| **Echo cancellation without ducking** | Turn voice processing back on but set `voiceProcessingOtherAudioDuckingConfiguration = (enableAdvancedDucking: false, duckingLevel: .min)` (iOS **17+**). Apple WWDC23 10235: audio not rendered through voice processing (your video) counts as "other audio"; `.min` keeps it "as loud as possible". | API confirmed (developer.apple.com, iOS 17.0). `expo-speech-recognition` does **not** expose it → small native patch. Whether it cancels the video's audio well: **UNVERIFIED — device test.** Requires raising min iOS 16.4 → 17. |
| `prefersEchoCancelledInput` (iOS 18.2+) | Session option designed for "echoes from the audio playing out of the built-in speaker". | Only "certain 2024 or later iPhone models"; requires `.default` mode — which crashed in this app before. Test only if your phone supports it. |
| **Prefix word** | e.g. "**punch** pause". Commands only count after the prefix. | No research needed; cheapest and fully deterministic. Costs one extra word per command. |
| **Your-voice-only** | Speaker verification (sherpa-onnx has a speaker-embedding API). | Accuracy on 1-word commands UNVERIFIED. Higher effort. |
| **Physical button** | A cheap Bluetooth media remote / ring / foot pedal → `MPRemoteCommandCenter` (play/pause, skip ±N). | Apple API; zero false triggers; works with gloves. Not voice — a complement for the most common commands. |
| **Lower `VIDEO_VOLUME` / headset mic** | Already a knob (0.85, PMA Q5); a close mic improves your voice vs speaker. | General practice. |

### 4.2 Engines

| Option | Free? | On-device | Built for a closed command list? | vs coach's voice | Effort on SDK 58 | Verdict |
|---|---|---|---|---|---|---|
| **Current (SFSpeechRecognizer) + fixes V1–V3** | Yes | Yes, with V3 fix | No (dictation + regex); `contextualStrings` biases only | Same as now | Very low | **Do first** |
| **Apple SpeechAnalyzer** (iOS 26; `DictationTranscriber`/`SpeechTranscriber`) | Yes | Yes; long-form, no 1-min limit | No keyword mode; contextual strings with DictationTranscriber | No built-in echo cancel | Medium: not in `expo-speech-recognition` 58.2.0; `react-native-nitro-speech` 0.4.10 uses it but hard-codes `.duckOthers` (would duck the video) → patch/fork; needs fallback for iOS < 26 | Medium-term option |
| **Vosk** via `react-native-vosk` 2.2.0 (2026-11-09) | Yes (Apache-2.0 / MIT) | Yes, ~40 MB model | **Yes:** `grammar: [...words, '[unk]']` restricts output to your vocabulary | Coach's command words still match → needs a gate | Low: requires RN ≥ 0.80 (SDK 54+), ships an Expo config plugin, `manageAudioSession: false` keeps your audio session (README l.203, 273–287) | **AI option #1 to prototype** |
| **sherpa-onnx** (k2-fsa, very active) | Yes (Apache-2.0) | Yes, keyword spotter ~5 MB | **Yes:** keyword spotting with per-word thresholds; plus speaker verification | Can add your-voice gate | Medium: community wrappers only — `@siteed/sherpa-onnx.rn` 2.0.2 (README says "In Development"), `react-native-sherpa-onnx` 0.4.4 (no keyword spotting) | AI option #2 |
| Whisper (`whisper.rn`, WhisperKit) | Yes (MIT) | Yes | No (transcribes 30 s windows) | Can hallucinate on noise/music | Medium | Not for always-on commands |
| Moonshine (`@siteed/moonshine.rn`) | Yes (MIT) | Yes | "Intent recognizer" (UNVERIFIED) | UNVERIFIED | Early wrapper | Watch only |
| Picovoice Rhino/Porcupine | **No** — Picovoice FAQ: *"no dedicated free or paid plans for personal or non-commercial use"*; AccessKey validated at start | Yes | Yes (best fit: "rewind $seconds" intents) | Good (vendor benchmarks) | Low | Excluded on cost |

### 4.3 Siri and system features

| Option | Continuous hands-free? | Problems | Verdict |
|---|---|---|---|
| **Siri + App Intents** ("Hey Siri, pause in mypunch") | No — "Hey Siri" + app name every command | Reports that an app holding the mic blocks "Hey Siri" (UNVERIFIED on iOS 26); Siri capability is **not available to free accounts** (Apple "supported capabilities" page); whether App Shortcut phrases work on a free Personal Team build: UNVERIFIED; latency and whether Siri interrupts the video: UNVERIFIED | **Not a primary path** |
| **Vocal Shortcuts** (iOS 18+; custom phrase, no "Hey Siri", on-device) | Yes (system listens) | Needs App Intents/Shortcuts per command; forum reports of mic conflicts and the feature switching off; robustness to the coach UNVERIFIED | Experimental |
| **Voice Control** (accessibility; custom commands, no code) | Yes | Your app's recognizer would have to be off; also hears the coach (UNVERIFIED) | Fallback only |

Siri-family options use the same kind of general recognizer, so they don't solve the coach
problem either — and they add friction.

---

## 5. Recommendation

Staged, each stage measured in the gym before moving on (use the same drill video and a
simple tally: commands said / executed / false triggers per 10 minutes):

| Stage | What | Effort | Why |
|---|---|---|---|
| **S1** | Fix V1 (`maxAlternatives: 1`, `results[0]`), V2 (parse only new text), V3 (on-device, after checking support). Add jest tests for V2. Correct ADR-009's "on-device" claim. | Hours | Removes self-inflicted errors; establishes a fair baseline. |
| **S2** | Add a **prefix word** (configurable on/off) and drop the riskiest synonyms (`go`, `hold`, `next`, `ahead`, `reset`, `start`) — subject to your choice of words. | Hours | Directly targets false triggers (Q3) with no new tech. |
| **S3** | Device test of **echo cancellation with ducking `.min`** (native patch; iOS 17+). | 1–2 days | Could fix "commands lost to the coach" at the source. |
| **S4** | Only if S1–S3 are not good enough: prototype **Vosk** grammar mode (then sherpa-onnx). | 2–4 days | Closed vocabulary removes dictation errors; on-device and free. |
| Later | SpeechAnalyzer (iOS 26) when a library supports it without ducking. | — | Longer-term Apple path. |

Fit with `RESUME_PLAN.md`: S1 is independent of the SDK and could be done on SDK 53 during
Phase 0's baseline (it also makes the baseline meaningful), or as the first step after the
Expo upgrade. S2–S4 would join Feature 04's grammar changes ("continue"/"again"). Vosk needs
SDK 54+.

---

## 6. Decisions (owner, 2026-12-11)

| # | Decision | Consequence |
|---|---|---|
| V-A | **S1 before the Expo upgrade** (on SDK 53). | S1 + S2 move into `RESUME_PLAN.md` Phase 0, so the baseline gym test measures the fixed recognizer. |
| V-B | **Prefix word "punch".** | Grammar: a command counts only when it **immediately follows** "punch" in *new* text (e.g. "punch pause", "punch rewind 10"). Feature 04 prompt answers become "punch continue" / "punch again". `contextualStrings` updated to the prefixed phrases. Prefix kept in one constant (`VOICE_PREFIX`) — **risk:** "punch" is common boxing vocabulary; adjacency to a command word keeps collisions rare, but measure false triggers in the gym and change the word if needed. |
| V-C | **Minimum iOS raised to 17.** | Enables S3 (ducking `.min`). Applied in the Expo upgrade (instead of 16.4 at SDK 56); S3 runs after the upgrade so the native patch targets the final `expo-speech-recognition` 58.x, not 2.1.5. |
| V-D | **No Bluetooth remote.** | Dropped. |

| V-E | **Keep the risky synonyms** (`go`, `hold`, `next`, `ahead`, `reset`, `start`) for now. | Revisit after the Phase 0 gym tally: drop any synonym that shows up in false triggers. |

---

## 7. Not verified

- How often iOS returns more than one alternative on partial results (impact size of V1).
- iOS 26 reset behaviour of the cumulative transcript (impact size of V2).
- `supportsOnDeviceRecognition` for en-US on your phone, and on-device accuracy vs server.
- Whether voice processing cancels the video's audio, and how loud the video stays at `.min`.
- Whether Siri App Shortcuts work on a free Personal Team build; Siri/Vocal Shortcuts behaviour while the app uses the mic.
- Real-world robustness of Vosk / sherpa-onnx against a talking coach; their latency on iPhone.
- New-Architecture behaviour of `@siteed/sherpa-onnx.rn` on SDK 58.
