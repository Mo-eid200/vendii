"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarCheck2, CalendarClock, Clock, Loader2, MapPin, Video } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useMemo, useState, type FormEvent } from "react";
import { Link, useRouter } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { ViewingKind, ViewingSlots } from "@/lib/types";

const ERRORS = new Set([
  "slot_taken", "slot_not_offered", "viewing_exists", "too_many_requests", "own_listing", "virtual_off",
  "viewings_unavailable", "viewings_paused", "note_too_long",
]);

/** "Tue 18 Dec" for a local date string (YYYY-MM-DD), whatever the visitor's own zone. */
function dayLabel(date: string, locale: string): { week: string; day: string } {
  const d = new Date(`${date}T12:00:00Z`);
  return {
    week: new Intl.DateTimeFormat(locale, { weekday: "short", timeZone: "UTC" }).format(d),
    day: new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", timeZone: "UTC" }).format(d),
  };
}

export function useViewingTime(locale: string) {
  return useMemo(() => ({
    time: (iso: string, tz: string) => new Intl.DateTimeFormat(locale, { hour: "2-digit", minute: "2-digit", timeZone: tz }).format(new Date(iso)),
    full: (iso: string, tz: string) => new Intl.DateTimeFormat(locale, {
      weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit", timeZone: tz,
    }).format(new Date(iso)),
  }), [locale]);
}

/** A vehicle's viewing is an inspection or a test drive: the same booking, its own words for these keys. */
const CAR_KEYS = new Set(["book", "how", "kind.viewing", "noSlots", "notePlaceholder", "how2", "manage"]);

/**
 * Booking a viewing from the listing page: pick in person or by video, a day, a free time (in the property's own
 * time zone), add a note, send. The seller confirms or proposes another time; until then the slot stays open.
 * A visitor who already asked sees where their request stands instead.
 */
export function ViewingRequest({ listingId, code, vehicle = false }: { listingId: string; code: string; vehicle?: boolean }) {
  const tv = useTranslations("viewings");
  const t = (key: string, values?: Record<string, string>) => tv(vehicle && CAR_KEYS.has(key) ? `car.${key}` : key, values);
  const locale = useLocale();
  const router = useRouter();
  const qc = useQueryClient();
  const { session, ready } = useAuth();
  const fmt = useViewingTime(locale);
  const [open, setOpen] = useState(false);
  const [kind, setKind] = useState<ViewingKind>("viewing");
  const [day, setDay] = useState<string | null>(null);
  const [start, setStart] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const q = useQuery({
    queryKey: ["viewing-slots", listingId, Boolean(session)],
    queryFn: () => api<ViewingSlots>(`/v1/listings/${listingId}/viewings/slots`),
    enabled: ready,
    staleTime: 30_000,
  });
  const data = q.data;
  if (!data) return null;

  if (data.is_host) {
    return (
      <Link href="/account/viewings?role=host" className="btn w-full border border-line-strong">
        <CalendarClock size={18} /> {t("manage")}
      </Link>
    );
  }

  const tz = data.timezone;
  const mine = data.mine;
  if (mine) {
    const state = mine.status === "confirmed" ? "confirmed" : mine.awaiting === "you" ? "newTime" : "waiting";
    return (
      <div className="rounded-[var(--radius-card)] border border-line p-4 text-sm">
        <p className="inline-flex items-center gap-2 font-semibold">
          <CalendarCheck2 size={18} className={state === "confirmed" ? "text-trust" : "text-cobalt"} /> {t(`state.${state}`)}
        </p>
        <p className="mt-1 text-ink-soft">{fmt.full(mine.starts_at, mine.timezone)}</p>
        {mine.address && <p className="mt-1 inline-flex items-center gap-1.5" dir="auto"><MapPin size={14} /> {mine.address}</p>}
        <Link href={`/account/viewings?id=${mine.id}`} className="mt-3 inline-block font-semibold text-cobalt hover:underline">{t("open")}</Link>
      </div>
    );
  }

  if (!data.available) return null;
  const days = data.days.filter((d) => d.slots.some((s) => s.free));
  if (days.length === 0) return <p className="text-sm text-ink-soft">{t("noSlots")}</p>;
  const chosen = days.find((d) => d.date === day) ?? days[0]!;
  const localTz = Intl.DateTimeFormat().resolvedOptions().timeZone;

  function toggle() {
    if (!session) return router.push({ pathname: "/login", query: { next: `/l/${code}` } });
    setOpen((v) => !v);
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!start) return setError(t("pickTime"));
    setBusy(true);
    setError(null);
    try {
      await api(`/v1/listings/${listingId}/viewings`, { method: "POST", body: { start, kind, note: note.trim() || null } });
      setOpen(false);
      setStart(null);
      setNote("");
      await qc.invalidateQueries({ queryKey: ["viewing-slots", listingId] });
    } catch (err) {
      const c = err instanceof ApiError ? err.problem.code : undefined;
      setError(c && ERRORS.has(c) ? t(`errors.${c}`) : err instanceof ApiError ? err.problem.title : t("errors.failed"));
      if (c === "slot_taken" || c === "slot_not_offered") {
        setStart(null);
        await qc.invalidateQueries({ queryKey: ["viewing-slots", listingId] });
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-3">
      <button type="button" className="btn w-full border border-line-strong" aria-expanded={open} onClick={toggle}>
        <CalendarClock size={18} /> {t("book")}
      </button>
      {open && (
        <form onSubmit={submit} className="space-y-4 rounded-[var(--radius-card)] border border-line p-4">
          {data.kinds.length > 1 && (
            <div role="radiogroup" aria-label={t("how")} className="grid grid-cols-2 gap-2">
              {data.kinds.map((k) => (
                <button key={k} type="button" role="radio" aria-checked={kind === k} onClick={() => setKind(k)}
                        className={`chip justify-center ${kind === k ? "chip-on" : ""}`}>
                  {k === "viewing" ? <MapPin size={15} /> : <Video size={15} />} {t(`kind.${k}`)}
                </button>
              ))}
            </div>
          )}
          <div>
            <p className="label">{t("day")}</p>
            <div className="scroller -mx-1 px-1" role="radiogroup" aria-label={t("day")}>
              {days.map((d) => {
                const l = dayLabel(d.date, locale);
                const on = d.date === chosen.date;
                return (
                  <button key={d.date} type="button" role="radio" aria-checked={on}
                          onClick={() => { setDay(d.date); setStart(null); }}
                          className={`flex w-16 shrink-0 flex-col items-center rounded-[var(--radius-control)] border px-2 py-2 text-sm transition ${on ? "border-cobalt bg-cobalt-tint text-cobalt-strong" : "border-line-strong hover:border-ink-faint"}`}>
                    <span className="text-xs uppercase">{l.week}</span>
                    <span className="font-semibold">{l.day}</span>
                  </button>
                );
              })}
            </div>
          </div>
          <div>
            <p className="label inline-flex items-center gap-1.5"><Clock size={14} /> {t("time")}</p>
            <div className="grid grid-cols-3 gap-2" role="radiogroup" aria-label={t("time")}>
              {chosen.slots.map((s) => (
                <button key={s.start} type="button" role="radio" aria-checked={start === s.start} disabled={!s.free}
                        onClick={() => setStart(s.start)}
                        className={`chip justify-center tabular ${start === s.start ? "chip-on" : ""} ${s.free ? "" : "line-through opacity-40"}`}>
                  {fmt.time(s.start, tz)}
                </button>
              ))}
            </div>
            {localTz !== tz && <p className="mt-2 text-xs text-ink-soft">{t("timesIn", { tz })}</p>}
          </div>
          <label className="block">
            <span className="label">{t("note")}</span>
            <textarea className="field" rows={2} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)}
                      placeholder={t("notePlaceholder")} dir="auto" />
          </label>
          {error && <p className="text-sm text-danger" role="alert">{error}</p>}
          <button type="submit" className="btn-primary w-full" disabled={busy || !start}>
            {busy ? <Loader2 size={18} className="animate-spin" /> : <CalendarCheck2 size={18} />} {t("send")}
          </button>
          <p className="text-xs text-ink-soft">{t("how2")}</p>
        </form>
      )}
    </div>
  );
}
