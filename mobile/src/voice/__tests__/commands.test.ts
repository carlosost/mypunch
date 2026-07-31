/**
 * Jest tests for the pure voice layer — mirrors backend/features/voice_playback.feature.
 * No native modules involved (deterministic tier).
 */
import {
  applyRate, applySeek, commandKey, makeDedupeGate, parseCommand,
} from "../commands";

describe("parseCommand (grammar, ADR-009)", () => {
  test.each([
    ["pause", "pause"],
    ["please stop", "pause"],
    ["play", "play"],
    ["rewind", "rewind"],
    ["go back", "rewind"],
    ["forward", "forward"],
    ["skip ahead", "forward"],
    ["faster", "faster"],
    ["speed up", "faster"],
    ["slower", "slower"],
    ["slow down", "slower"],
    ["normal", "normal"],
    ["normal speed", "normal"],
    ["regular speed", "normal"],
    ["reset", "normal"],
    ["exit", "exit"],
    ["quit", "exit"],
    ["menu", "exit"],
    ["library", "exit"],
  ] as const)("'%s' → %s", (transcript, expected) => {
    expect(parseCommand(transcript)?.command).toBe(expected);
  });

  test("'back' still means rewind, never exit (ADR-009 amendment)", () => {
    expect(parseCommand("go back")?.command).toBe("rewind");
  });

  test("last spoken command wins", () => {
    expect(parseCommand("no no, not pause, forward")?.command).toBe("forward");
  });

  test("unrelated speech is ignored", () => {
    expect(parseCommand("keep your guard up")).toBeNull();
  });
});

describe("spoken seek amounts (ADR-009 amendment: 'rewind 10')", () => {
  test.each([
    ["rewind 10", "rewind", 10],
    ["rewind ten", "rewind", 10],
    ["go back by 20", "rewind", 20],
    ["forward 15", "forward", 15],
    ["skip 30", "forward", 30],
  ] as const)("'%s' → %s %d", (transcript, cmd, seconds) => {
    expect(parseCommand(transcript)).toEqual({ command: cmd, seconds });
  });

  test("no amount spoken → seconds undefined (player uses the 5s default)", () => {
    expect(parseCommand("rewind")).toEqual({ command: "rewind", seconds: undefined });
  });

  test("absurd amounts are clamped to 120 (misrecognition guard)", () => {
    expect(parseCommand("rewind 900")?.seconds).toBe(120);
  });

  test("amounts never attach to non-seek commands", () => {
    expect(parseCommand("pause 10")?.seconds).toBeUndefined();
  });
});

describe("applySeek (default ±5s, spoken amount, clamped)", () => {
  test("rewind default jumps back five seconds", () => {
    expect(applySeek(42, 300, "rewind")).toBe(37);
  });
  test("rewind with spoken amount", () => {
    expect(applySeek(42, 300, "rewind", 10)).toBe(32);
  });
  test("rewind clamps at start", () => {
    expect(applySeek(2, 300, "rewind", 10)).toBe(0);
  });
  test("forward default jumps ahead five seconds", () => {
    expect(applySeek(42, 300, "forward")).toBe(47);
  });
  test("forward clamps at duration", () => {
    expect(applySeek(298, 300, "forward", 30)).toBe(300);
  });
});

describe("applyRate (0.25 steps, 0.5–2.0)", () => {
  test("faster caps at 2.0", () => {
    expect(applyRate(1.75, "faster")).toBe(2.0);
    expect(applyRate(2.0, "faster")).toBe(2.0);
  });
  test("slower floors at 0.5", () => {
    expect(applyRate(0.75, "slower")).toBe(0.5);
    expect(applyRate(0.5, "slower")).toBe(0.5);
  });
});

describe("dedupe gate (keyed on command + amount)", () => {
  test("interim + final of the same bare command fires once", () => {
    const gate = makeDedupeGate(900);
    expect(gate(commandKey({ command: "rewind" }), 1000)).toBe(true);
    expect(gate(commandKey({ command: "rewind" }), 1400)).toBe(false);
    expect(gate(commandKey({ command: "rewind" }), 2000)).toBe(true); // window elapsed
  });

  test("explicit amount after bare command passes (amendment path)", () => {
    // interim "rewind" fires, final "rewind 10" must ALSO fire so the player
    // can re-plan the seek from the original position.
    const gate = makeDedupeGate(900);
    expect(gate(commandKey({ command: "rewind" }), 1000)).toBe(true);
    expect(gate(commandKey({ command: "rewind", seconds: 10 }), 1300)).toBe(true);
    // ...but the duplicated final itself is still deduped:
    expect(gate(commandKey({ command: "rewind", seconds: 10 }), 1500)).toBe(false);
  });

  test("different command fires immediately", () => {
    const gate = makeDedupeGate(900);
    expect(gate(commandKey({ command: "rewind" }), 1000)).toBe(true);
    expect(gate(commandKey({ command: "pause" }), 1100)).toBe(true);
  });
});
