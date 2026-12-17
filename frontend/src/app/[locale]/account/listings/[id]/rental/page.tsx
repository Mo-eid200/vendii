"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CalendarOff, Check, Copy, KeyRound, Link2, Loader2, RefreshCw, Trash2 } from "lucide-react";
import { useParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { useState, type FormEvent, type ReactNode } from "react";
import { fmtDay } from "@/components/listing/RentalPanel";
import { Link } from "@/i18n/routing";
import { api, ApiError, DIRECT_API_URL } from "@/lib/api";
import { fromMinor, toMinor } from "@/lib/format";
import type { Listing, RentalDocKind, RentalMode, RentalTerms } from "@/lib/types";

const DOCS: RentalDocKind[] = ["id", "income", "employment", "references", "guarantor"];

/**
 * How a home is let, for its owner or the broker managing it: by the night, the month or the year, the shortest and
 * longest stay, how many guests, check-in times, fees, house rules; for a yearly lease whether a viewing comes first
 * and which documents to ask for. Below: days the home is not available, and a private calendar feed to keep other
 * booking sites in step.
 */
export default function RentalSettings() {
  const { id } = useParams<{ id: string }>();
  const t = useTranslations("rentals");
  const q = useQuery({ queryKey: ["rental-terms", id], queryFn: () => api<RentalTerms>(`/v1/listings/${id}/rental-terms`), retry: false });
  const title = useQuery({ queryKey: ["listing-edit", id], queryFn: () => api<Listing>(`/v1/listings/${id}`) });

  return (
    <div className="space-y-6">
      <Link href="/account/listings" className="inline-flex items-center gap-1.5 text-sm text-ink-soft hover:text-ink">
        <ArrowLeft size={15} className="rtl:rotate-180" /> {t("settings.back")}
      </Link>
      <div className="flex items-start gap-3">
        <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-cobalt text-on-cobalt"><KeyRound size={22} /></span>
        <div className="min-w-0">
          <h1 className="text-[28px] font-bold leading-tight">{t("settings.title")}</h1>
          {title.data && <p className="truncate text-ink-soft" dir="auto">{title.data.title}</p>}
        </div>
      </div>
      {q.isLoading && <div className="skeleton h-64" />}
      {q.error && <p className="panel p-6 text-ink-soft">{t("settings.notFor")}</p>}
      {q.data && (
        <>
          <TermsForm listingId={id} initial={q.data} />
          {q.data.mode !== "yearly" && <Blocked listingId={id} terms={q.data} />}
          {q.data.mode !== "yearly" && <Feed listingId={id} terms={q.data} />}
          <Link href="/account/rentals?role=host" className="inline-block font-semibold text-cobalt hover:underline">{t("settings.requests")}</Link>
        </>
      )}
    </div>
  );
}

function Num({ label, value, onChange, min, max, hint }: {
  label: string; value: string; onChange: (v: string) => void; min: number; max: number; hint?: string;
}) {
  return (
    <label className="block">
      <span className="label">{label}</span>
      <input type="number" className="field tabular" min={min} max={max} value={value} onChange={(e) => onChange(e.target.value)} />
      {hint && <span className="mt-1 block text-xs text-ink-soft">{hint}</span>}
    </label>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="panel space-y-4 p-5">
      <h2 className="text-lg font-semibold">{title}</h2>
      {children}
    </section>
  );
}

function TermsForm({ listingId, initial }: { listingId: string; initial: RentalTerms }) {
  const t = useTranslations("rentals");
  const qc = useQueryClient();
  const currency = initial.price.currency ?? "EUR";
  const money = (v: number | null) => (v == null ? "" : fromMinor(v, currency));
  const [mode, setMode] = useState<RentalMode>(initial.mode);
  const [enabled, setEnabled] = useState(initial.enabled);
  const [minStay, setMinStay] = useState(String(initial.min_stay));
  const [maxStay, setMaxStay] = useState(initial.max_stay ? String(initial.max_stay) : "");
  const [maxGuests, setMaxGuests] = useState(initial.max_guests ? String(initial.max_guests) : "");
  const [checkIn, setCheckIn] = useState(initial.check_in_from ?? "");
  const [checkOut, setCheckOut] = useState(initial.check_out_until ?? "");
  const [cleaning, setCleaning] = useState(money(initial.cleaning_fee));
  const [deposit, setDeposit] = useState(money(initial.deposit_amount));
  const [notice, setNotice] = useState(String(initial.notice_days));
  const [horizon, setHorizon] = useState(String(initial.horizon_days));
  const [rules, setRules] = useState(initial.house_rules ?? "");
  const [viewing, setViewing] = useState(initial.require_viewing);
  const [docs, setDocs] = useState<RentalDocKind[]>(initial.documents);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const daily = mode === "daily";
  const yearly = mode === "yearly";

  async function save(e: FormEvent) {
    e.preventDefault();
    const fee = daily && cleaning.trim() ? toMinor(cleaning, currency) : null;
    const dep = deposit.trim() ? toMinor(deposit, currency) : null;
    if ((daily && cleaning.trim() && fee === null) || (deposit.trim() && dep === null)) return setError(t("settings.badAmount"));
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      const out = await api<RentalTerms>(`/v1/listings/${listingId}/rental-terms`, {
        method: "PUT",
        body: {
          mode, enabled, min_stay: yearly ? 1 : Math.max(1, Number(minStay) || 1),
          max_stay: yearly || !maxStay.trim() ? null : Number(maxStay), max_guests: yearly || !maxGuests.trim() ? null : Number(maxGuests),
          check_in_from: daily && checkIn ? checkIn : null, check_out_until: daily && checkOut ? checkOut : null,
          cleaning_fee: fee, deposit_amount: dep, notice_days: Number(notice) || 0, horizon_days: Number(horizon) || 365,
          house_rules: rules.trim() || null, require_viewing: viewing, documents: yearly ? docs : [],
        },
      });
      qc.setQueryData(["rental-terms", listingId], out);
      await qc.invalidateQueries({ queryKey: ["rental", listingId] });
      setSaved(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.title : t("errors.failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={save}>
      <Section title={t("settings.how")}>
        <div role="radiogroup" aria-label={t("settings.how")} className="flex flex-wrap gap-2">
          {initial.modes.map((m) => (
            <button key={m} type="button" role="radio" aria-checked={mode === m} onClick={() => setMode(m)} className={`chip ${mode === m ? "chip-on" : ""}`}>
              {t(`mode.${m}`)}
            </button>
          ))}
        </div>
        <p className="text-sm text-ink-soft">{t(`settings.modeHint.${mode}`)}</p>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
          {t(yearly ? "settings.enabledYearly" : "settings.enabled")}
        </label>

        {!yearly && (
          <div className="grid gap-3 sm:grid-cols-3">
            <Num label={t(daily ? "settings.minNights" : "settings.minMonths")} value={minStay} onChange={setMinStay} min={1} max={daily ? 365 : 60} />
            <Num label={t(daily ? "settings.maxNights" : "settings.maxMonths")} value={maxStay} onChange={setMaxStay} min={1} max={daily ? 365 : 60} hint={t("settings.noLimit")} />
            <Num label={t("settings.maxGuests")} value={maxGuests} onChange={setMaxGuests} min={1} max={50} hint={t("settings.noLimit")} />
          </div>
        )}
        {daily && (
          <div className="grid gap-3 sm:grid-cols-3">
            <label className="block"><span className="label">{t("settings.checkIn")}</span>
              <input type="time" className="field" value={checkIn} onChange={(e) => setCheckIn(e.target.value)} /></label>
            <label className="block"><span className="label">{t("settings.checkOut")}</span>
              <input type="time" className="field" value={checkOut} onChange={(e) => setCheckOut(e.target.value)} /></label>
            <label className="block"><span className="label">{t("settings.cleaning", { currency })}</span>
              <input className="field tabular" inputMode="decimal" value={cleaning} onChange={(e) => setCleaning(e.target.value)} /></label>
          </div>
        )}
        <div className="grid gap-3 sm:grid-cols-3">
          <label className="block"><span className="label">{t("settings.deposit", { currency })}</span>
            <input className="field tabular" inputMode="decimal" value={deposit} onChange={(e) => setDeposit(e.target.value)} /></label>
          {!yearly && <Num label={t("settings.notice")} value={notice} onChange={setNotice} min={0} max={90} hint={t("settings.noticeHint")} />}
          {!yearly && <Num label={t("settings.horizon")} value={horizon} onChange={setHorizon} min={30} max={730} />}
        </div>
        {yearly && (
          <>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={viewing} onChange={(e) => setViewing(e.target.checked)} /> {t("settings.requireViewing")}
            </label>
            <fieldset>
              <legend className="label">{t("settings.documents")}</legend>
              <div className="flex flex-wrap gap-2">
                {DOCS.map((d) => {
                  const on = docs.includes(d);
                  return (
                    <button key={d} type="button" aria-pressed={on} className={`chip ${on ? "chip-on" : ""}`}
                            onClick={() => setDocs((cur) => on ? cur.filter((x) => x !== d) : [...cur, d])}>
                      {on && <Check size={14} />} {t(`docs.${d}`)}
                    </button>
                  );
                })}
              </div>
              <p className="mt-1 text-xs text-ink-soft">{t("settings.documentsHint")}</p>
            </fieldset>
          </>
        )}
        <label className="block">
          <span className="label">{t("terms.houseRules")}</span>
          <textarea className="field" rows={4} maxLength={2000} value={rules} placeholder={t("settings.rulesPlaceholder")}
                    onChange={(e) => setRules(e.target.value)} dir="auto" />
        </label>
        {error && <p className="text-sm text-danger" role="alert">{error}</p>}
        <div className="flex items-center gap-3">
          <button className="btn-primary" disabled={busy}>{busy && <Loader2 size={16} className="animate-spin" />} {t("settings.save")}</button>
          {saved && <span className="inline-flex items-center gap-1 text-sm text-trust"><Check size={15} /> {t("settings.saved")}</span>}
        </div>
      </Section>
    </form>
  );
}

function Blocked({ listingId, terms }: { listingId: string; terms: RentalTerms }) {
  const t = useTranslations("rentals");
  const locale = useLocale();
  const qc = useQueryClient();
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function call(key: string, path: string, method: string, body?: unknown) {
    setBusy(key);
    setError(null);
    try {
      const out = await api<RentalTerms>(path, { method, body });
      qc.setQueryData(["rental-terms", listingId], out);
      await qc.invalidateQueries({ queryKey: ["rental", listingId] });
      return true;
    } catch (err) {
      const c = err instanceof ApiError ? err.problem.code : undefined;
      setError(c === "dates_booked" || c === "dates_blocked" || c === "dates_passed" ? t(`errors.${c}`)
        : err instanceof ApiError ? err.problem.title : t("errors.failed"));
      return false;
    } finally {
      setBusy(null);
    }
  }

  async function add(e: FormEvent) {
    e.preventDefault();
    if (!start || !end || end <= start) return setError(t("settings.blockDates"));
    if (await call("add", `/v1/listings/${listingId}/blocked-dates`, "POST", { start, end, note: note.trim() || null })) {
      setStart("");
      setEnd("");
      setNote("");
    }
  }

  return (
    <Section title={t("settings.blockedTitle")}>
      <p className="text-sm text-ink-soft">{t("settings.blockedHint")}</p>
      <form onSubmit={add} className="grid gap-3 sm:grid-cols-[1fr_1fr_2fr_auto] sm:items-end">
        <label className="block"><span className="label">{t("settings.from")}</span>
          <input type="date" className="field" value={start} onChange={(e) => setStart(e.target.value)} /></label>
        <label className="block"><span className="label">{t("settings.until")}</span>
          <input type="date" className="field" min={start || undefined} value={end} onChange={(e) => setEnd(e.target.value)} /></label>
        <label className="block"><span className="label">{t("settings.note")}</span>
          <input className="field" maxLength={200} value={note} onChange={(e) => setNote(e.target.value)} dir="auto" /></label>
        <button className="btn border border-line-strong" disabled={busy === "add"}>
          {busy === "add" ? <Loader2 size={16} className="animate-spin" /> : <CalendarOff size={16} />} {t("settings.block")}
        </button>
      </form>
      {error && <p className="text-sm text-danger" role="alert">{error}</p>}
      {terms.blocked.length > 0 && (
        <ul className="divide-y divide-line">
          {terms.blocked.map((b) => (
            <li key={b.id} className="flex items-center gap-3 py-2 text-sm">
              <span className="tabular">{fmtDay(b.start, locale)} → {fmtDay(b.end, locale)}</span>
              {b.note && <span className="min-w-0 flex-1 truncate text-ink-soft" dir="auto">{b.note}</span>}
              <button className="ms-auto text-ink-faint hover:text-danger" disabled={busy === b.id} aria-label={t("settings.unblock")}
                      onClick={() => void call(b.id, `/v1/listings/${listingId}/blocked-dates/${b.id}`, "DELETE")}>
                {busy === b.id ? <Loader2 size={15} className="animate-spin" /> : <Trash2 size={15} />}
              </button>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}

function Feed({ listingId, terms }: { listingId: string; terms: RentalTerms }) {
  const t = useTranslations("rentals");
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const base = DIRECT_API_URL || (typeof window === "undefined" ? "" : window.location.origin);
  const url = terms.ical_token ? `${base}/v1/rentals/calendar/${terms.ical_token}.ics` : null;

  async function rotate(off: boolean) {
    setBusy(true);
    try {
      const out = await api<RentalTerms>(`/v1/listings/${listingId}/rental-calendar`, { method: "POST", query: { off } });
      qc.setQueryData(["rental-terms", listingId], out);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Section title={t("settings.feedTitle")}>
      <p className="text-sm text-ink-soft">{t("settings.feedHint")}</p>
      {url ? (
        <>
          <div className="flex gap-2">
            <input className="field font-mono text-xs" readOnly value={url} onFocus={(e) => e.target.select()} aria-label={t("settings.feedTitle")} />
            <button type="button" className="btn border border-line-strong"
                    onClick={() => void navigator.clipboard.writeText(url).then(() => { setCopied(true); setTimeout(() => setCopied(false), 2000); })}>
              {copied ? <Check size={16} /> : <Copy size={16} />} {t(copied ? "settings.copied" : "settings.copy")}
            </button>
          </div>
          <div className="flex flex-wrap gap-2">
            <button className="chip" disabled={busy} onClick={() => void rotate(false)}><RefreshCw size={14} /> {t("settings.newLink")}</button>
            <button className="chip text-danger" disabled={busy} onClick={() => void rotate(true)}>{t("settings.stopFeed")}</button>
          </div>
          <p className="text-xs text-ink-soft">{t("settings.feedPrivate")}</p>
        </>
      ) : (
        <button className="btn border border-line-strong" disabled={busy} onClick={() => void rotate(false)}>
          {busy ? <Loader2 size={16} className="animate-spin" /> : <Link2 size={16} />} {t("settings.makeFeed")}
        </button>
      )}
    </Section>
  );
}
