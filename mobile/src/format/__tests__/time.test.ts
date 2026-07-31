import { formatTime } from "../time";

describe("formatTime (mm:ss counter)", () => {
  test.each([
    [0, "00:00"],
    [7, "00:07"],
    [59, "00:59"],
    [60, "01:00"],
    [61, "01:01"],
    [420, "07:00"],
    [599, "09:59"],
    [600, "10:00"],
  ])("%d s → %s", (input, expected) => {
    expect(formatTime(input)).toBe(expected);
  });

  test("truncates fractional seconds (never rounds up early)", () => {
    expect(formatTime(9.99)).toBe("00:09");
  });

  test("minutes are not capped at 59 — no hidden hours field", () => {
    expect(formatTime(3600)).toBe("60:00");
    expect(formatTime(4530)).toBe("75:30");
  });

  test("guards against the player's pre-metadata / mid-seek values", () => {
    // react-native-video reports NaN before onLoad and can briefly report
    // negatives during a seek — neither should reach the screen.
    expect(formatTime(NaN)).toBe("00:00");
    expect(formatTime(-3)).toBe("00:00");
    expect(formatTime(Infinity)).toBe("00:00");
  });
});
