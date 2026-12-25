"use client";

import { ArrowRight, CalendarClock, MapPin, Search, UserRound } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useState, type FormEvent } from "react";
import { useRouter } from "@/i18n/routing";
import { fromZoneInput, toZoneInput } from "@/lib/carRental";
import { omit } from "@/lib/rentQuery";

export type City = { path: string; name: string };

/**
 * Where and when: the pick-up place, pick-up and return times, and whether the renter wants a driver.
 * Times are read on the clock of the place where the car is picked up (the country's time zone), the same clock
 * the results show, and travel in the address as exact instants.
 */
export function RentSearchBar({ query, cities, timeZone }: { query: Record<string, string>; cities: City[]; timeZone: string }) {
  const t = useTranslations("carRental");
  const router = useRouter();
  const [place, setPlace] = useState(query.location ?? "");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [driver, setDriver] = useState(query.driver === "true");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (query.start) setStart(toZoneInput(new Date(query.start), timeZone));
    if (query.end) setEnd(toZoneInput(new Date(query.end), timeZone));
  }, [query.start, query.end, timeZone]);

  function submit(e: FormEvent) {
    e.preventDefault();
    const s = fromZoneInput(start, timeZone), en = fromZoneInput(end, timeZone);
    if (Number.isNaN(s.getTime()) || Number.isNaN(en.getTime()) || en <= s) { setError(t("errors.bad_period")); return; }
    if (s.getTime() < Date.now()) { setError(t("errors.time_passed")); return; }
    setError(null);
    const keep = omit(query, "page", "bbox", "location", "driver");
    const next: Record<string, string> = { ...keep, start: s.toISOString(), end: en.toISOString() };
    if (place) next.location = place;
    if (driver) next.driver = "true";
    router.push({ pathname: "/rent", query: next });
  }

  const box = "flex min-w-0 flex-col gap-1 rounded-2xl px-4 py-2.5 transition hover:bg-canvas focus-within:bg-canvas";
  return (
    <form onSubmit={submit} className="mt-8 rounded-[28px] bg-surface p-2 shadow-xl ring-1 ring-line">
      <div className="grid gap-1 md:grid-cols-[1.3fr_1fr_1fr_auto_auto] md:items-center">
        <label className={box}>
          <span className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-ink-soft"><MapPin size={14} aria-hidden /> {t("section.where")}</span>
          <select className="w-full bg-transparent text-[15px] font-semibold outline-none" value={place} onChange={(e) => setPlace(e.target.value)}>
            <option value="">{t("section.anywhere")}</option>
            {cities.map((c) => <option key={c.path} value={c.path}>{c.name}</option>)}
          </select>
        </label>
        <label className={box}>
          <span className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-ink-soft"><CalendarClock size={14} aria-hidden /> {t("pickupTime")}</span>
          <input type="datetime-local" step={1800} required value={start} onChange={(e) => setStart(e.target.value)}
                 className="w-full bg-transparent text-[15px] font-semibold tabular outline-none" />
        </label>
        <label className={box}>
          <span className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-ink-soft"><ArrowRight size={14} aria-hidden className="rtl:rotate-180" /> {t("returnTime")}</span>
          <input type="datetime-local" step={1800} required min={start || undefined} value={end} onChange={(e) => setEnd(e.target.value)}
                 className="w-full bg-transparent text-[15px] font-semibold tabular outline-none" />
        </label>
        <label className={`${box} cursor-pointer md:items-center`}>
          <span className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-ink-soft"><UserRound size={14} aria-hidden /> {t("section.driver")}</span>
          <span className="flex items-center gap-2 text-[15px] font-semibold">
            <input type="checkbox" className="size-4 accent-book" checked={driver} onChange={(e) => setDriver(e.target.checked)} />
            {t("withDriver")}
          </span>
        </label>
        <button type="submit" className="btn-book h-14 rounded-2xl px-7 text-base"><Search size={20} aria-hidden /> {t("section.search")}</button>
      </div>
      {error && <p role="alert" className="px-4 pb-2 pt-1 text-sm text-danger">{error}</p>}
    </form>
  );
}
