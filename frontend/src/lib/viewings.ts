/** Wall-clock time in a given zone, as the parts a calendar shows. */
function parts(ms: number, tz: string): { y: number; m: number; d: number; h: number; min: number; s: number } {
  const out: Record<string, number> = {};
  for (const p of new Intl.DateTimeFormat("en-US", {
    timeZone: tz, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit",
  }).formatToParts(new Date(ms))) {
    if (p.type !== "literal") out[p.type] = Number(p.value);
  }
  return { y: out.year!, m: out.month!, d: out.day!, h: out.hour!, min: out.minute!, s: out.second! };
}

/** How far ahead of UTC the zone is at that instant, in milliseconds. */
function offset(ms: number, tz: string): number {
  const p = parts(ms, tz);
  return Date.UTC(p.y, p.m - 1, p.d, p.h, p.min, p.s) - Math.floor(ms / 1000) * 1000;
}

/**
 * "2026-12-18T10:30" read as a clock time in `tz` (the property's zone, not the browser's), as an ISO instant.
 * Returns null for a malformed value. A time that does not exist (the hour skipped when clocks go forward) moves
 * forward by the gap, as calendars do.
 */
export function zonedToUtc(local: string, tz: string): string | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(local);
  if (!m) return null;
  const guess = Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]), Number(m[4]), Number(m[5]));
  if (Number.isNaN(guess)) return null;
  // The zone's offset a day either side of the time; around a clock change they differ.
  const before = guess - offset(guess - 86_400_000, tz);
  const after = guess - offset(guess + 86_400_000, tz);
  const fits = [before, after].filter((ms) => utcToZonedInput(new Date(ms).toISOString(), tz) === local);
  // Twice on the clock (clocks went back): the first. Never on the clock (clocks went forward): after the gap.
  return new Date(fits.length ? Math.min(...fits) : before).toISOString();
}

/** An instant as the value of a datetime-local input, on the clock of `tz`. */
export function utcToZonedInput(iso: string, tz: string): string {
  const p = parts(new Date(iso).getTime(), tz);
  const two = (n: number) => String(n).padStart(2, "0");
  return `${p.y}-${two(p.m)}-${two(p.d)}T${two(p.h)}:${two(p.min)}`;
}
