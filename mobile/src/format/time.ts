/**
 * Pure time formatting (AP-11: the component calls this exact function; the
 * tests exercise the same one — no parallel implementation).
 */

/**
 * Seconds → "mm:ss", zero-padded.
 *
 * Minutes are NOT capped at 59: a 75-minute video reads "75:00" rather than
 * rolling into an hours field. Training clips are short, and a two-part
 * counter stays readable at a glance from across a gym.
 *
 * Defensive: the player reports NaN before metadata loads and can report
 * fractionally negative values mid-seek — both render as "00:00" instead of
 * "NaN:NaN" flashing on screen.
 */
export function formatTime(totalSeconds: number): string {
  if (!Number.isFinite(totalSeconds) || totalSeconds < 0) return "00:00";
  const whole = Math.floor(totalSeconds);
  const minutes = Math.floor(whole / 60);
  const seconds = whole % 60;
  return `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
}
