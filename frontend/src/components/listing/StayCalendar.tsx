"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { addDays, monthGrid, nextTaken, nightTaken, type Range } from "@/lib/rentals";

/**
 * Pick a check-in and a check-out day on the home's own calendar. Taken nights are struck out; once a check-in is
 * picked, the check-out can go up to the next taken night (that day itself is free to leave on). Two months show
 * side by side on wide screens, one on phones.
 */
export function StayCalendar({ today, last, busy, start, end, minNights, maxNights, onChange }: {
  today: string;
  last: string;
  busy: Range[];
  start: string | null;
  end: string | null;
  minNights: number;
  maxNights: number | null;
  onChange: (start: string | null, end: string | null) => void;
}) {
  const t = useTranslations("rentals");
  const locale = useLocale();
  const first = useMemo(() => new Date(`${today}T00:00:00Z`), [today]);
  const [offset, setOffset] = useState(0);
  const limit = useMemo(() => {
    const l = new Date(`${last}T00:00:00Z`);
    return (l.getUTCFullYear() - first.getUTCFullYear()) * 12 + l.getUTCMonth() - first.getUTCMonth();
  }, [last, first]);

  const months = [offset, offset + 1].map((o) => {
    const y = first.getUTCFullYear() + Math.floor((first.getUTCMonth() + o) / 12);
    const m = (first.getUTCMonth() + o) % 12;
    return { y, m, label: new Intl.DateTimeFormat(locale, { month: "long", year: "numeric", timeZone: "UTC" }).format(new Date(Date.UTC(y, m, 1))) };
  });
  const weekdays = useMemo(() => [...Array(7).keys()].map((i) =>
    new Intl.DateTimeFormat(locale, { weekday: "narrow", timeZone: "UTC" }).format(new Date(Date.UTC(2027, 1, 1 + i)))), [locale]);

  // While choosing the check-out: the last day it may be (the next taken night, the longest stay, or the horizon).
  const choosingEnd = start !== null && end === null;
  const endCap = useMemo(() => {
    if (!choosingEnd || !start) return null;
    const caps = [nextTaken(start, busy), maxNights ? addDays(start, maxNights) : null, addDays(last, 1)].filter(Boolean) as string[];
    return caps.sort()[0]!;
  }, [choosingEnd, start, busy, maxNights, last]);

  function state(d: string): { disabled: boolean; selected: boolean; inside: boolean; taken: boolean } {
    const taken = nightTaken(d, busy);
    const selected = d === start || d === end;
    const inside = Boolean(start && end && d > start && d < end);
    if (d < today || d > addDays(last, 1)) return { disabled: true, selected, inside, taken };
    if (choosingEnd && start) {
      const ok = d > start && d >= addDays(start, minNights) && d <= endCap!;
      // A day before the check-in starts the choice over, if that night is free.
      return { disabled: !(ok || (d < start && !taken) || d === start), selected, inside, taken };
    }
    return { disabled: taken || d > last, selected, inside, taken };
  }

  function pick(d: string) {
    if (choosingEnd && start && d > start) return onChange(start, d);
    if (choosingEnd && d === start) return onChange(null, null);
    onChange(d, null);
  }

  return (
    <div>
      <div className="mb-2 flex items-center justify-between">
        <button type="button" className="btn-ghost h-8 w-8 p-0" disabled={offset === 0} aria-label={t("calendar.prev")}
                onClick={() => setOffset((o) => o - 1)}><ChevronLeft size={18} className="rtl:rotate-180" /></button>
        <p className="text-sm text-ink-soft">{choosingEnd ? t("calendar.pickEnd") : t("calendar.pickStart")}</p>
        <button type="button" className="btn-ghost h-8 w-8 p-0" disabled={offset >= limit} aria-label={t("calendar.next")}
                onClick={() => setOffset((o) => o + 1)}><ChevronRight size={18} className="rtl:rotate-180" /></button>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        {months.map(({ y, m, label }, i) => (
          <div key={`${y}-${m}`} className={i === 1 ? "hidden sm:block" : ""}>
            <p className="mb-1 text-center text-sm font-semibold">{label}</p>
            <div role="grid" aria-label={label} className="grid grid-cols-7 gap-0.5 text-center text-sm">
              {weekdays.map((w, k) => <span key={k} className="py-1 text-xs text-ink-faint" aria-hidden>{w}</span>)}
              {monthGrid(y, m).flat().map((d, k) => {
                if (!d) return <span key={k} />;
                const s = state(d);
                return (
                  <button key={d} type="button" role="gridcell" aria-selected={s.selected} disabled={s.disabled}
                          aria-label={new Intl.DateTimeFormat(locale, { dateStyle: "full", timeZone: "UTC" }).format(new Date(`${d}T00:00:00Z`))}
                          onClick={() => pick(d)}
                          className={`h-9 rounded-[var(--radius-control)] tabular transition ${
                            s.selected ? "bg-cobalt font-semibold text-on-cobalt"
                              : s.inside ? "bg-cobalt-tint text-cobalt-strong"
                                : s.taken ? "text-ink-faint line-through"
                                  : s.disabled ? "text-ink-faint" : "hover:bg-canvas"}`}>
                    {Number(d.slice(8))}
                  </button>
                );
              })}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
