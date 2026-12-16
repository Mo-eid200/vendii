"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CalendarClock, CalendarPlus, Check, Loader2, MapPin, Video, X } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { Suspense, useEffect, useRef, useState } from "react";
import { useViewingTime } from "@/components/listing/ViewingRequest";
import { Link, useRouter } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { mediaUrl } from "@/lib/media";
import type { Viewing, ViewingSlots } from "@/lib/types";
import { utcToZonedInput, zonedToUtc } from "@/lib/viewings";

type Role = "guest" | "host";
type Scope = "upcoming" | "past";

const TONE: Record<string, string> = {
  proposed: "bg-signal-tint text-ink", rescheduled: "bg-signal-tint text-ink", confirmed: "bg-trust-tint text-trust",
  cancelled: "bg-canvas text-ink-faint", completed: "bg-cobalt-tint text-cobalt", no_show: "bg-danger-tint text-danger",
};

const ERRORS = new Set([
  "slot_taken", "slot_not_offered", "same_time", "viewing_closed", "not_your_turn", "time_passed", "bad_time",
]);

export default function ViewingsPage() {
  return <Suspense fallback={<div className="skeleton h-40" />}><Viewings /></Suspense>;
}

/**
 * Viewings in one place. "My visits" are the ones I asked for; "On my listings" are requests from buyers and
 * tenants. Each card says whose answer it waits on and offers only what that side can do now.
 */
function Viewings() {
  const t = useTranslations("viewings");
  const params = useSearchParams();
  const router = useRouter();
  const focus = params.get("id");
  const [role, setRole] = useState<Role>(params.get("role") === "host" ? "host" : "guest");
  const [scope, setScope] = useState<Scope>("upcoming");

  // A link from a notification names one viewing: open the tab it belongs to.
  const focused = useQuery({
    queryKey: ["viewing", focus],
    queryFn: () => api<Viewing>(`/v1/viewings/${focus}`),
    enabled: Boolean(focus),
    retry: false,
  });
  useEffect(() => {
    const v = focused.data;
    if (!v) return;
    setRole(v.side);
    setScope(["cancelled", "completed", "no_show"].includes(v.status) || new Date(v.ends_at) < new Date() ? "past" : "upcoming");
  }, [focused.data]);

  const q = useQuery({
    queryKey: ["viewings", role, scope],
    queryFn: () => api<{ items: Viewing[] }>("/v1/me/viewings", { query: { role, scope } }).then((r) => r.items),
  });

  function pick(next: Role) {
    setRole(next);
    if (focus) router.replace("/account/viewings");
  }

  return (
    <div className="space-y-5">
      <div className="flex items-start gap-3">
        <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-cobalt text-on-cobalt"><CalendarClock size={22} /></span>
        <div className="min-w-0">
          <h1 className="text-[28px] font-bold leading-tight">{t("title")}</h1>
          <p className="text-ink-soft">{t("subtitle")}</p>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <div className="scroller" role="tablist" aria-label={t("title")}>
          {(["guest", "host"] as const).map((r) => (
            <button key={r} role="tab" aria-selected={role === r} onClick={() => pick(r)} className={`chip shrink-0 ${role === r ? "chip-on" : ""}`}>
              {t(`role.${r}`)}
            </button>
          ))}
        </div>
        <div className="ms-auto flex gap-1.5">
          {(["upcoming", "past"] as const).map((s) => (
            <button key={s} aria-pressed={scope === s} onClick={() => setScope(s)} className={`chip ${scope === s ? "chip-on" : ""}`}>{t(`scope.${s}`)}</button>
          ))}
        </div>
      </div>

      {q.isLoading && <div className="space-y-3"><div className="skeleton h-28" /><div className="skeleton h-28" /></div>}
      {q.data && q.data.length === 0 && (
        <div className="panel p-10 text-center text-ink-soft">{t(role === "guest" ? "noneGuest" : "noneHost")}</div>
      )}
      <ul className="space-y-3">
        {q.data?.map((v) => <li key={v.id}><ViewingCard v={v} highlight={v.id === focus} /></li>)}
      </ul>
    </div>
  );
}

function ViewingCard({ v, highlight }: { v: Viewing; highlight: boolean }) {
  const t = useTranslations("viewings");
  const locale = useLocale();
  const fmt = useViewingTime(locale);
  const qc = useQueryClient();
  const ref = useRef<HTMLDivElement>(null);
  const [mode, setMode] = useState<"propose" | "cancel" | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [when, setWhen] = useState("");

  useEffect(() => {
    if (highlight) ref.current?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [highlight]);

  const declining = v.side === "host" && v.status === "proposed";
  const cover = mediaUrl(v.listing.cover_key);

  async function act(path: string, body: unknown) {
    setBusy(true);
    setError(null);
    try {
      await api(`/v1/viewings/${v.id}/${path}`, { method: "POST", body });
      setMode(null);
      setReason("");
      setWhen("");
      await Promise.all([
        qc.invalidateQueries({ queryKey: ["viewings"] }),
        qc.invalidateQueries({ queryKey: ["viewing", v.id] }),
        qc.invalidateQueries({ queryKey: ["viewing-slots", v.listing.id] }),
      ]);
    } catch (err) {
      const c = err instanceof ApiError ? err.problem.code : undefined;
      setError(c && ERRORS.has(c) ? t(`errors.${c}`) : err instanceof ApiError ? err.problem.title : t("errors.failed"));
    } finally {
      setBusy(false);
    }
  }

  async function calendar() {
    try {
      const text = await api<string>(`/v1/viewings/${v.id}/calendar.ics`, { raw: true });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([text], { type: "text/calendar;charset=utf-8" }));
      a.download = `vendii-viewing-${v.listing.code}.ics`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    } catch {
      setError(t("errors.failed"));
    }
  }

  function propose() {
    const start = v.side === "host" ? zonedToUtc(when, v.timezone) : when;
    if (!start) return setError(t("pickTime"));
    void act("propose", { start });
  }

  const waiting = v.awaiting === "you" ? t("yourTurn") : v.awaiting === "them" ? t(v.side === "host" ? "theirTurnGuest" : "theirTurnHost") : null;

  return (
    <div ref={ref} className={`panel p-4 sm:p-5 ${highlight ? "ring-2 ring-cobalt" : ""}`}>
      <div className="flex gap-4">
        <Link href={`/l/${v.listing.code}`} className="block h-20 w-24 shrink-0 overflow-hidden rounded-[var(--radius-control)] bg-canvas">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          {cover && <img src={cover} alt="" className="h-full w-full object-cover" loading="lazy" />}
        </Link>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${TONE[v.status] ?? "bg-canvas"}`}>{t(`status.${v.status}`)}</span>
            <span className="inline-flex items-center gap-1 text-xs text-ink-soft">
              {v.kind === "virtual_viewing" ? <Video size={13} /> : <MapPin size={13} />} {t(`kind.${v.kind}`)}
            </span>
            {waiting && <span className="text-xs font-semibold text-cobalt">{waiting}</span>}
          </div>
          <Link href={`/l/${v.listing.code}`} className="mt-1 block truncate font-semibold hover:text-cobalt" dir="auto">{v.listing.title}</Link>
          <p className="text-sm tabular">{fmt.full(v.starts_at, v.timezone)}</p>
          <p className="text-sm text-ink-soft">
            {v.listing.area && <span dir="auto">{v.listing.area} · </span>}
            {v.other && (v.other.handle
              ? <Link href={`/u/${v.other.handle}`} className="hover:text-ink">{v.other.name}</Link>
              : <span>{v.other.name}</span>)}
          </p>
        </div>
      </div>

      {v.address && <p className="mt-3 inline-flex items-center gap-1.5 text-sm font-medium" dir="auto"><MapPin size={14} className="text-cobalt" /> {v.address}</p>}
      {v.note && <p className="mt-3 rounded-[var(--radius-control)] bg-canvas px-3 py-2 text-sm" dir="auto">{v.note}</p>}
      {v.status === "cancelled" && (
        <p className="mt-3 text-sm text-ink-soft" dir="auto">
          {v.cancel_reason === "expired" ? t("expired") : v.cancelled_by_me ? t("cancelledByYou") : t("cancelledByThem")}
          {v.cancel_reason && v.cancel_reason !== "expired" && <>: {v.cancel_reason}</>}
        </p>
      )}
      {v.clash && (
        <p className="mt-3 inline-flex items-center gap-1.5 text-sm text-danger"><AlertTriangle size={15} /> {t("clash")}</p>
      )}

      {mode === "propose" && (
        <div className="mt-4 space-y-2 rounded-[var(--radius-card)] border border-line p-3">
          {v.side === "host" ? (
            <label className="block">
              <span className="label">{t("newTime")}</span>
              <input type="datetime-local" className="field" step={300} value={when}
                     min={utcToZonedInput(new Date(Date.now() + 3_600_000).toISOString(), v.timezone)}
                     onChange={(e) => setWhen(e.target.value)} />
              <span className="mt-1 block text-xs text-ink-soft">{t("timesIn", { tz: v.timezone })}</span>
            </label>
          ) : (
            <SlotSelect listingId={v.listing.id} current={v.starts_at} value={when} onChange={setWhen} />
          )}
          <div className="flex gap-2">
            <button className="btn-primary" disabled={busy || !when} onClick={propose}>
              {busy && <Loader2 size={16} className="animate-spin" />} {t("sendTime")}
            </button>
            <button className="btn-ghost" onClick={() => setMode(null)}>{t("back")}</button>
          </div>
        </div>
      )}
      {mode === "cancel" && (
        <div className="mt-4 space-y-2 rounded-[var(--radius-card)] border border-line p-3">
          <label className="block">
            <span className="label">{t("reason")}</span>
            <textarea className="field" rows={2} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} dir="auto" />
          </label>
          <div className="flex gap-2">
            <button className="btn-danger" disabled={busy} onClick={() => void act("cancel", { reason: reason.trim() || null })}>
              {busy && <Loader2 size={16} className="animate-spin" />} {t(declining ? "confirmDecline" : "confirmCancel")}
            </button>
            <button className="btn-ghost" onClick={() => setMode(null)}>{t("back")}</button>
          </div>
        </div>
      )}

      {error && <p className="mt-3 text-sm text-danger" role="alert">{error}</p>}

      {mode === null && (
        <div className="mt-4 flex flex-wrap gap-2">
          {v.can_confirm && (
            <button className="chip border-transparent bg-trust text-white hover:opacity-90" disabled={busy} onClick={() => void act("confirm", {})}>
              <Check size={15} /> {t("confirm")}
            </button>
          )}
          {v.can_propose && <button className="chip" onClick={() => { setError(null); setMode("propose"); }}><CalendarClock size={15} /> {t("propose")}</button>}
          {v.status === "confirmed" && v.can_cancel && (
            <button className="chip" onClick={() => void calendar()}><CalendarPlus size={15} /> {t("addToCalendar")}</button>
          )}
          {v.can_record && (
            <>
              <button className="chip" disabled={busy} onClick={() => void act("outcome", { attended: true })}><Check size={15} /> {t("came")}</button>
              <button className="chip" disabled={busy} onClick={() => void act("outcome", { attended: false })}><X size={15} /> {t("noShow")}</button>
            </>
          )}
          {v.can_cancel && (
            <button className="chip text-danger" onClick={() => { setError(null); setMode("cancel"); }}>
              <X size={15} /> {t(declining ? "decline" : "cancel")}
            </button>
          )}
        </div>
      )}
    </div>
  );
}

/** The guest suggests another time from the listing's open slots, as when they first asked. */
function SlotSelect({ listingId, current, value, onChange }: {
  listingId: string; current: string; value: string; onChange(v: string): void;
}) {
  const t = useTranslations("viewings");
  const locale = useLocale();
  const fmt = useViewingTime(locale);
  const q = useQuery({
    queryKey: ["viewing-slots", listingId, true],
    queryFn: () => api<ViewingSlots>(`/v1/listings/${listingId}/viewings/slots`),
  });
  if (q.isLoading) return <div className="skeleton h-12" />;
  const days = (q.data?.days ?? [])
    .map((d) => ({ ...d, slots: d.slots.filter((s) => s.free && s.start !== current) }))
    .filter((d) => d.slots.length);
  if (!q.data || days.length === 0) return <p className="text-sm text-ink-soft">{t("noSlots")}</p>;
  const tz = q.data.timezone;
  const dayName = (iso: string) => new Intl.DateTimeFormat(locale, { weekday: "long", day: "numeric", month: "long", timeZone: tz }).format(new Date(iso));
  return (
    <label className="block">
      <span className="label">{t("newTime")}</span>
      <select className="field" value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{t("pickTime")}</option>
        {days.map((d) => (
          <optgroup key={d.date} label={dayName(d.slots[0]!.start)}>
            {d.slots.map((s) => <option key={s.start} value={s.start}>{fmt.time(s.start, tz)}</option>)}
          </optgroup>
        ))}
      </select>
      <span className="mt-1 block text-xs text-ink-soft">{t("timesIn", { tz })}</span>
    </label>
  );
}
