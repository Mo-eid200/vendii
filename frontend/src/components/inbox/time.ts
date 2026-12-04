import { intlLocale } from "@/lib/format";

const DAY = 86_400_000;
const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();

/** 0 = today, 1 = yesterday, … (calendar days in the viewer's timezone). */
export function daysAgo(iso: string, now = new Date()): number {
  return Math.round((startOfDay(now) - startOfDay(new Date(iso))) / DAY);
}

export function clock(iso: string, locale: string): string {
  return new Intl.DateTimeFormat(intlLocale(locale), { hour: "2-digit", minute: "2-digit" }).format(new Date(iso));
}

/** Conversation list: "14:02", "Yesterday", "Mon", "3 Dec", "3 Dec 2025". */
export function listTime(iso: string, locale: string, yesterday: string): string {
  const d = daysAgo(iso);
  const loc = intlLocale(locale);
  if (d <= 0) return clock(iso, locale);
  if (d === 1) return yesterday;
  if (d < 7) return new Intl.DateTimeFormat(loc, { weekday: "short" }).format(new Date(iso));
  const sameYear = new Date(iso).getFullYear() === new Date().getFullYear();
  return new Intl.DateTimeFormat(loc, sameYear ? { day: "numeric", month: "short" } : { dateStyle: "medium" }).format(new Date(iso));
}

/** Day divider in a thread: "Today", "Yesterday", "Monday, 2 December", "2 December 2025". */
export function dayLabel(iso: string, locale: string, today: string, yesterday: string): string {
  const d = daysAgo(iso);
  if (d <= 0) return today;
  if (d === 1) return yesterday;
  const sameYear = new Date(iso).getFullYear() === new Date().getFullYear();
  return new Intl.DateTimeFormat(intlLocale(locale), sameYear ? { weekday: "long", day: "numeric", month: "long" }
    : { day: "numeric", month: "long", year: "numeric" }).format(new Date(iso));
}

/** Full timestamp for a tooltip: "Wednesday, 4 December 2026 at 14:02:31". */
export function fullStamp(iso: string, locale: string): string {
  return new Intl.DateTimeFormat(intlLocale(locale), { dateStyle: "full", timeStyle: "medium" }).format(new Date(iso));
}
