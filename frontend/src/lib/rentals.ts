/**
 * Calendar arithmetic for stays, on plain local dates ("YYYY-MM-DD") in the home's own calendar. Everything runs in
 * UTC so a visitor's own time zone never shifts a day.
 */

export type Range = { start: string; end: string };

function parse(d: string): Date {
  return new Date(`${d}T00:00:00Z`);
}

export function iso(d: Date): string {
  return d.toISOString().slice(0, 10);
}

export function addDays(d: string, n: number): string {
  const x = parse(d);
  x.setUTCDate(x.getUTCDate() + n);
  return iso(x);
}

export function diffDays(a: string, b: string): number {
  return Math.round((parse(b).getTime() - parse(a).getTime()) / 86_400_000);
}

/** Same day n months later, or the month's last day when it is shorter (31 Jan + 1 → 28 Feb). Matches the server. */
export function addMonths(d: string, n: number): string {
  const x = parse(d);
  const total = x.getUTCMonth() + n;
  const year = x.getUTCFullYear() + Math.floor(total / 12);
  const month = ((total % 12) + 12) % 12;
  const last = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
  return iso(new Date(Date.UTC(year, month, Math.min(x.getUTCDate(), last))));
}

/** A night is taken when it falls inside a busy range: [start, end) — the check-out day stays free. */
export function nightTaken(d: string, busy: Range[]): boolean {
  return busy.some((r) => d >= r.start && d < r.end);
}

/** True when any night of [start, end) is taken. */
export function overlaps(start: string, end: string, busy: Range[]): boolean {
  return busy.some((r) => start < r.end && r.start < end);
}

/** The first taken night on or after `from`, so a check-out can be at most that day. */
export function nextTaken(from: string, busy: Range[]): string | null {
  const after = busy.filter((r) => r.end > from).map((r) => (r.start > from ? r.start : from)).sort();
  return after[0] ?? null;
}

/** The weeks of a month, Monday first: each cell a date, or null for padding. */
export function monthGrid(year: number, month: number): (string | null)[][] {
  const first = new Date(Date.UTC(year, month, 1));
  const days = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
  const pad = (first.getUTCDay() + 6) % 7;
  const cells: (string | null)[] = [...Array<null>(pad).fill(null)];
  for (let d = 1; d <= days; d++) cells.push(iso(new Date(Date.UTC(year, month, d))));
  while (cells.length % 7) cells.push(null);
  const weeks: (string | null)[][] = [];
  for (let i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7));
  return weeks;
}

/** The price of one night or one month from the listing's own price, or null where it can't tell (as the server). */
export function unitPrice(mode: "daily" | "monthly", amount: number | null, period: string | null): number | null {
  if (amount == null) return null;
  if (mode === "daily") {
    if (period === "night" || period === "day") return amount;
    if (period === "week") return Math.round(amount / 7);
    return null;
  }
  if (period === "month") return amount;
  if (period === "year") return Math.round(amount / 12);
  if (period === "week") return Math.round((amount * 52) / 12);
  if (period === "night" || period === "day") return amount * 30;
  return null;
}
