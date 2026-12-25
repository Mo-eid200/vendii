"use client";

import { CalendarDays, ChevronDown, MapPin, Minus, Plus, Search, Users } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { useRouter } from "@/i18n/routing";
import { addDays, MAX_NIGHTS, nightsBetween, type StayAsk, stayParams } from "@/lib/stays";

export type City = { path: string; name: string };

/**
 * Where, when and who: a city, the check-in and check-out days and the guests and rooms, in one bar. Days are the
 * property's own calendar days, so they travel as plain dates; a search keeps the filters and drops the page.
 */
export function StaySearchBar({ query, stay, cities, today, pathname = "/stays", compact = false }: {
  query: Record<string, string>; stay: StayAsk; cities: City[]; today: string; pathname?: "/stays"; compact?: boolean;
}) {
  const t = useTranslations("stays");
  const router = useRouter();
  const [place, setPlace] = useState(query.location ?? "");
  const [checkIn, setCheckIn] = useState(stay.check_in);
  const [checkOut, setCheckOut] = useState(stay.check_out);
  const [adults, setAdults] = useState(stay.adults);
  const [children, setChildren] = useState(stay.children);
  const [rooms, setRooms] = useState(stay.rooms);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { setCheckIn(stay.check_in); setCheckOut(stay.check_out); }, [stay.check_in, stay.check_out]);

  function onCheckIn(v: string) {
    setCheckIn(v);
    // Moving check-in past check-out keeps the same number of nights.
    if (v && (!checkOut || checkOut <= v)) setCheckOut(addDays(v, Math.max(1, nightsBetween(checkIn, checkOut) || 1)));
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!checkIn || !checkOut || checkOut <= checkIn) { setError(t("errors.bad_dates")); return; }
    if (checkIn < today) { setError(t("errors.too_soon")); return; }
    if (nightsBetween(checkIn, checkOut) > MAX_NIGHTS) { setError(t("errors.too_long", { n: MAX_NIGHTS })); return; }
    setError(null);
    const keep = Object.fromEntries(Object.entries(query).filter(([k]) => !["page", "bbox", "location", "check_in", "check_out", "adults", "children", "rooms"].includes(k)));
    const next: Record<string, string> = { ...keep, ...stayParams({ check_in: checkIn, check_out: checkOut, adults, children, rooms }) };
    if (place) next.location = place;
    router.push({ pathname, query: next });
  }

  const nights = checkIn && checkOut && checkOut > checkIn ? nightsBetween(checkIn, checkOut) : 0;
  const box = "flex min-w-0 flex-col gap-1 rounded-2xl px-4 py-2.5 transition hover:bg-canvas focus-within:bg-canvas";
  const cap = "flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-ink-soft";
  return (
    <form onSubmit={submit} className={`${compact ? "" : "mt-8"} rounded-[28px] bg-surface p-2 shadow-xl ring-1 ring-line`}>
      <div className="grid gap-1 md:grid-cols-2 lg:grid-cols-[1.25fr_1fr_1fr_1.1fr_auto] lg:items-center">
        <label className={`${box} md:col-span-2 lg:col-span-1`}>
          <span className={cap}><MapPin size={14} aria-hidden /> {t("search.where")}</span>
          <select className="w-full truncate bg-transparent text-[15px] font-semibold outline-none" value={place} onChange={(e) => setPlace(e.target.value)}>
            <option value="">{t("search.anywhere")}</option>
            {cities.map((c) => <option key={c.path} value={c.path}>{c.name}</option>)}
          </select>
        </label>
        <label className={box}>
          <span className={cap}><CalendarDays size={14} aria-hidden /> {t("search.checkIn")}</span>
          <input type="date" required min={today} value={checkIn} onChange={(e) => onCheckIn(e.target.value)}
                 className="w-full bg-transparent text-[15px] font-semibold tabular outline-none" />
        </label>
        <label className={box}>
          <span className={cap}><CalendarDays size={14} aria-hidden /> {t("search.checkOut")}
            {nights > 0 && <span className="ms-auto rounded-full bg-book-tint px-2 py-0.5 text-[11px] normal-case tracking-normal text-book">{t("nights", { n: nights })}</span>}
          </span>
          <input type="date" required min={checkIn ? addDays(checkIn, 1) : today} value={checkOut} onChange={(e) => setCheckOut(e.target.value)}
                 className="w-full bg-transparent text-[15px] font-semibold tabular outline-none" />
        </label>
        <Guests adults={adults} kids={children} rooms={rooms} setAdults={setAdults} setKids={setChildren} setRooms={setRooms} />
        <button type="submit" className="btn-book h-14 rounded-2xl px-7 text-base md:col-span-2 lg:col-span-1">
          <Search size={20} aria-hidden /> {t("search.go")}
        </button>
      </div>
      {error && <p role="alert" className="px-4 pb-2 pt-1 text-sm text-danger">{error}</p>}
    </form>
  );
}

/** Adults, children and rooms in a small panel under one button, like the booking sites people know. */
export function Guests({ adults, kids, rooms, setAdults, setKids, setRooms, inline = false }: {
  adults: number; kids: number; rooms: number; inline?: boolean;
  setAdults: (n: number) => void; setKids: (n: number) => void; setRooms: (n: number) => void;
}) {
  const t = useTranslations("stays");
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const id = useId();
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !ref.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", close); };
  }, [open]);

  const row = (label: string, hint: string | null, value: number, set: (n: number) => void, lo: number, hi: number) => (
    <div className="flex items-center gap-3 py-2.5">
      <div className="me-auto"><p className="font-semibold">{label}</p>{hint && <p className="text-xs text-ink-soft">{hint}</p>}</div>
      <button type="button" className="btn-icon h-9 w-9 ring-1 ring-line disabled:opacity-40" disabled={value <= lo}
              onClick={() => set(value - 1)} aria-label={t("search.less", { what: label })}><Minus size={16} /></button>
      <span className="w-6 text-center font-bold tabular" aria-live="polite">{value}</span>
      <button type="button" className="btn-icon h-9 w-9 ring-1 ring-line disabled:opacity-40" disabled={value >= hi}
              onClick={() => set(value + 1)} aria-label={t("search.more", { what: label })}><Plus size={16} /></button>
    </div>
  );
  const summary = [t("adults", { n: adults }), kids ? t("children", { n: kids }) : null, t("roomsN", { n: rooms })].filter(Boolean).join(" · ");
  return (
    <div ref={ref} className="relative">
      <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen((o) => !o)}
              className={inline ? "field flex h-11 items-center justify-between gap-2 text-start" : "flex w-full min-w-0 flex-col gap-1 rounded-2xl px-4 py-2.5 text-start transition hover:bg-canvas"}>
        {!inline && <span className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-ink-soft"><Users size={14} aria-hidden /> {t("search.who")}</span>}
        <span className="flex w-full min-w-0 items-center gap-2 text-[15px] font-semibold">
          {inline && <Users size={16} aria-hidden className="shrink-0 text-ink-soft" />}
          <span className="min-w-0 truncate">{summary}</span>
          <ChevronDown size={16} aria-hidden className={`ms-auto shrink-0 text-ink-soft transition ${open ? "rotate-180" : ""}`} />
        </span>
      </button>
      {open && (
        <div id={id} className="absolute end-0 top-full z-30 mt-2 w-[min(20rem,calc(100vw-2rem))] rounded-2xl bg-raised p-4 shadow-[var(--shadow-float)] ring-1 ring-line">
          <div className="divide-y divide-line">
            {row(t("search.adults"), t("search.adultsHint"), adults, (n) => { setAdults(n); if (rooms > n) setRooms(n); }, 1, 30)}
            {row(t("search.children"), t("search.childrenHint"), kids, setKids, 0, 10)}
            {row(t("search.rooms"), null, rooms, (n) => { setRooms(n); if (adults < n) setAdults(n); }, 1, 10)}
          </div>
          <button type="button" className="btn-book mt-3 h-10 w-full" onClick={() => setOpen(false)}>{t("search.done")}</button>
        </div>
      )}
    </div>
  );
}
