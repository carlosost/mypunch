/**
 * Pure voice-command layer (ADR-009, AP-11: this IS the production path —
 * the hook and player call these exact functions; jest tests them directly).
 *
 * === Why this file exists separately (for newcomers) ===
 * "Pure" means: same inputs → same outputs, no side effects, no React, no
 * native modules. That makes every function here trivially unit-testable —
 * see __tests__/commands.test.ts. The hard-to-test parts (microphone, video
 * player) stay thin and delegate all decisions to this file.
 */

export type Command =
  | "play" | "pause" | "rewind" | "forward" | "faster" | "slower"
  | "normal" // reset playback speed to 1.0×
  | "exit";  // leave the player, back to the video library

/** A recognized command plus its optional spoken amount ("rewind 10" → 10).
 * `seconds` is only ever set for rewind/forward. */
export interface ParsedCommand {
  command: Command;
  seconds?: number;
}

export const SEEK_STEP_SECONDS = 5;   // default when no amount is spoken
export const MAX_SEEK_SECONDS = 120;  // "rewind 900" is a misrecognition, clamp it
export const RATE_STEP = 0.25;
export const MIN_RATE = 0.5;
export const MAX_RATE = 2.0;
/** One utterance often arrives twice (interim + final). Suppress repeats inside this window. */
export const DEDUPE_WINDOW_MS = 900;

// The recognizer usually transcribes spoken numbers as digits ("10"), but
// short ones sometimes come through as words — cover the common cases.
const NUMBER_WORDS: Record<string, number> = {
  one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8,
  nine: 9, ten: 10, fifteen: 15, twenty: 20, thirty: 30, sixty: 60,
};

const NUMBER_PATTERN = `\\d{1,3}|${Object.keys(NUMBER_WORDS).join("|")}`;

/**
 * Keyword → command mapping. Each entry is a regular expression plus the
 * command it triggers. `\b` means "word boundary", so "back" matches in
 * "go back" but NOT inside "backfist". The `i` flag = case-insensitive.
 * Seek commands have an OPTIONAL second capture group for the amount:
 * "rewind", "rewind 10", "go back by ten" all parse.
 */
const GRAMMAR: Array<[RegExp, Command]> = [
  [/\b(pause|stop|hold)\b/i, "pause"],
  [/\b(play|go|resume|start)\b/i, "play"],
  [new RegExp(`\\b(rewind|back|again)(?:\\s+(?:by\\s+)?(${NUMBER_PATTERN}))?\\b`, "i"), "rewind"],
  [new RegExp(`\\b(forward|skip|ahead|next)(?:\\s+(?:by\\s+)?(${NUMBER_PATTERN}))?\\b`, "i"), "forward"],
  [/\b(faster|speed up)\b/i, "faster"],
  [/\b(slower|slow down)\b/i, "slower"],
  // "normal speed" / "regular speed" also match via their first word.
  [/\b(normal|regular|reset)\b/i, "normal"],
  // "back" is NOT an exit synonym — it already means rewind. Exit words are
  // chosen to not collide with any playback vocabulary.
  [/\b(exit|quit|menu|library)\b/i, "exit"],
];

/** Every word the grammar knows — fed to the recognizer as contextualStrings
 * so it biases toward our vocabulary over free-form speech (ADR-009). */
export const COMMAND_VOCABULARY = [
  "play", "pause", "stop", "rewind", "forward", "skip",
  "rewind 10", "forward 10", "back 10",
  "faster", "slower", "speed up", "slow down",
  "normal", "normal speed", "regular speed", "reset",
  "exit", "quit", "menu", "library",
];

function parseSeconds(raw: string | undefined): number | undefined {
  if (!raw) return undefined;
  const n = /^\d+$/.test(raw) ? parseInt(raw, 10) : NUMBER_WORDS[raw.toLowerCase()];
  if (!n || n <= 0) return undefined;
  return Math.min(n, MAX_SEEK_SECONDS);
}

/** Parse the LAST matching command in a transcript segment ("no no, forward" → forward). */
export function parseCommand(transcript: string): ParsedCommand | null {
  let best: { index: number; parsed: ParsedCommand } | null = null;
  for (const [re, cmd] of GRAMMAR) {
    // matchAll needs the `g` (global) flag, so rebuild the regex with it.
    const matches = [...transcript.matchAll(new RegExp(re.source, "gi"))];
    const last = matches[matches.length - 1];
    if (last?.index !== undefined && (best === null || last.index > best.index)) {
      const seconds = cmd === "rewind" || cmd === "forward"
        ? parseSeconds(last[2])
        : undefined;
      best = { index: last.index, parsed: { command: cmd, seconds } };
    }
  }
  return best?.parsed ?? null;
}

/**
 * Where should playback jump to for rewind/forward?
 * Clamped so you can't seek before 0 or past the end of the video.
 * `seconds` defaults to the 5s step when no amount was spoken.
 */
export function applySeek(
  positionSeconds: number,
  durationSeconds: number,
  cmd: "rewind" | "forward",
  seconds: number = SEEK_STEP_SECONDS,
): number {
  const delta = cmd === "rewind" ? -seconds : seconds;
  return Math.min(Math.max(positionSeconds + delta, 0), durationSeconds);
}

/** New playback speed for faster/slower, clamped to the 0.5×–2.0× range. */
export function applyRate(rate: number, cmd: "faster" | "slower"): number {
  const next = cmd === "faster" ? rate + RATE_STEP : rate - RATE_STEP;
  return Math.min(Math.max(next, MIN_RATE), MAX_RATE);
}

/**
 * Stateful dedupe gate. Returns true if the event should fire.
 * Keys are strings like "rewind:10" — same key within the window is blocked,
 * a DIFFERENT key always fires. That last property is what lets the final
 * transcript "rewind 10" through after its own interim "rewind" already
 * fired (the player then treats it as an amendment, not a second seek).
 *
 * This is a CLOSURE: makeDedupeGate returns a function that keeps private
 * access to `lastKey`/`lastAt` — like a tiny object with hidden fields.
 */
export function makeDedupeGate(windowMs: number = DEDUPE_WINDOW_MS) {
  let lastKey: string | null = null;
  let lastAt = 0;
  return (key: string, nowMs: number): boolean => {
    if (key === lastKey && nowMs - lastAt < windowMs) return false;
    lastKey = key;
    lastAt = nowMs;
    return true;
  };
}

/** Stable dedupe key for a parsed command ("rewind:10", "pause:"). */
export function commandKey(parsed: ParsedCommand): string {
  return `${parsed.command}:${parsed.seconds ?? ""}`;
}
