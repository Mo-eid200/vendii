"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarRange, FileCheck2, FileUp, Info, KeyRound, Loader2, MapPin, Trash2 } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useRef, useState, type FormEvent } from "react";
import { StayCalendar } from "@/components/listing/StayCalendar";
import { Link, useRouter } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatMoney, toMinor } from "@/lib/format";
import { uploadMedia } from "@/lib/media";
import { addDays, addMonths, diffDays } from "@/lib/rentals";
import type { RentalApplication, RentalDocKind, RentalInfo, StayBooking } from "@/lib/types";

const ERRORS = new Set([
  "too_short", "too_long", "too_soon", "too_far", "bad_dates", "bad_months", "too_many_guests", "dates_taken",
  "booking_exists", "too_many_requests", "own_listing", "bookings_closed", "applications_closed", "viewing_first",
  "documents_missing", "bad_documents", "media_rejected", "application_exists", "too_many_applications", "bad_move_in",
  "not_for_rent", "apply_instead", "book_instead",
]);
const MAX_FILES = 8;
const ALL_DOCS: RentalDocKind[] = ["id", "income", "employment", "references", "guarantor"];

export function fmtDay(d: string, locale: string, opts: Intl.DateTimeFormatOptions = { day: "numeric", month: "short", year: "numeric" }): string {
  return new Intl.DateTimeFormat(locale, { ...opts, timeZone: "UTC" }).format(new Date(`${d}T00:00:00Z`));
}

/**
 * Renting from the listing page. A home let by the night: pick the nights on a calendar of free days. By the month:
 * a start date and how many months. By the year: an application (after a viewing, when the owner asks for one) with
 * a few documents only the owner can open. Nothing is paid here; the owner confirms every request.
 */
export function RentalPanel({ listingId, code }: { listingId: string; code: string }) {
  const t = useTranslations("rentals");
  const locale = useLocale();
  const router = useRouter();
  const { session, ready } = useAuth();
  const [open, setOpen] = useState(false);

  const q = useQuery({
    queryKey: ["rental", listingId, Boolean(session)],
    queryFn: () => api<RentalInfo>(`/v1/listings/${listingId}/rental`),
    enabled: ready,
    staleTime: 30_000,
  });
  const data = q.data;
  if (!data?.mode || !data.terms) return null;

  if (data.is_host) {
    return (
      <div className="grid gap-2">
        <Link href="/account/rentals?role=host" className="btn w-full border border-line-strong">
          <KeyRound size={18} /> {t(data.mode === "yearly" ? "host.applications" : "host.bookings")}
        </Link>
        <Link href={`/account/listings/${listingId}/rental`} className="text-center text-sm font-semibold text-cobalt hover:underline">
          {t("host.settings")}
        </Link>
      </div>
    );
  }

  if (data.mine) return <Mine item={data.mine} />;
  if (!data.available) return null;

  function toggle() {
    if (!session) return router.push({ pathname: "/login", query: { next: `/l/${code}` } });
    setOpen((v) => !v);
  }

  const yearly = data.mode === "yearly";
  if (yearly && !data.can_apply) {
    return (
      <p className="flex items-start gap-2 rounded-[var(--radius-card)] border border-line p-3 text-sm text-ink-soft">
        <Info size={16} className="mt-0.5 shrink-0 text-cobalt" /> {t("apply.viewFirst")}
      </p>
    );
  }

  return (
    <div className="space-y-3">
      <button type="button" className="btn-primary w-full" aria-expanded={open} onClick={toggle}>
        {yearly ? <FileCheck2 size={18} /> : <CalendarRange size={18} />} {t(yearly ? "apply.cta" : data.mode === "daily" ? "book.ctaDaily" : "book.ctaMonthly")}
      </button>
      {data.unit_price && !yearly && (
        <p className="text-center text-xs text-ink-soft">
          {t(data.mode === "daily" ? "book.perNight" : "book.perMonth", { price: formatMoney(data.unit_price, locale) ?? "" })}
        </p>
      )}
      {open && (yearly
        ? <ApplyForm listingId={listingId} info={data} onDone={() => setOpen(false)} />
        : <BookForm listingId={listingId} info={data} onDone={() => setOpen(false)} />)}
    </div>
  );
}

function Mine({ item }: { item: StayBooking | RentalApplication }) {
  const t = useTranslations("rentals");
  const locale = useLocale();
  const href = item.type === "booking" ? `/account/rentals?booking=${item.id}` : `/account/rentals?application=${item.id}`;
  const when = item.type === "booking"
    ? `${fmtDay(item.start, locale)} – ${fmtDay(item.end, locale)}`
    : t("apply.moveInOn", { date: fmtDay(item.move_in, locale) });
  return (
    <div className="rounded-[var(--radius-card)] border border-line p-4 text-sm">
      <p className="inline-flex items-center gap-2 font-semibold">
        <KeyRound size={18} className={["accepted", "agreed", "approved"].includes(item.status) ? "text-trust" : "text-cobalt"} />
        {t(`mine.${item.type}.${item.status}`)}
      </p>
      <p className="mt-1 text-ink-soft tabular">{when}</p>
      {item.address && <p className="mt-1 inline-flex items-center gap-1.5" dir="auto"><MapPin size={14} /> {item.address}</p>}
      <Link href={href} className="mt-3 inline-block font-semibold text-cobalt hover:underline">{t("mine.open")}</Link>
    </div>
  );
}

function useSubmit(listingId: string, mode: string | null, onDone: () => void) {
  const t = useTranslations("rentals");
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function send(path: string, body: unknown) {
    setBusy(true);
    setError(null);
    try {
      await api(`/v1/listings/${listingId}/${path}`, { method: "POST", body });
      onDone();
      await Promise.all([
        qc.invalidateQueries({ queryKey: ["rental", listingId] }),
        qc.invalidateQueries({ queryKey: ["rentals"] }),
      ]);
    } catch (err) {
      const c = err instanceof ApiError ? err.problem.code : undefined;
      const details = err instanceof ApiError ? err.problem.details : undefined;
      setError(c && ERRORS.has(c) ? t(`errors.${c}`, { min: Number(details?.min ?? 0), max: Number(details?.max ?? 0), mode: mode ?? "daily" })
        : err instanceof ApiError ? err.problem.title : t("errors.failed"));
      if (c === "dates_taken") await qc.invalidateQueries({ queryKey: ["rental", listingId] });
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, setError, send };
}

function BookForm({ listingId, info, onDone }: { listingId: string; info: RentalInfo; onDone: () => void }) {
  const t = useTranslations("rentals");
  const locale = useLocale();
  const terms = info.terms!;
  const daily = info.mode === "daily";
  const today = info.today!;
  const first = addDays(today, terms.notice_days);
  const last = addDays(today, terms.horizon_days);
  const [start, setStart] = useState<string | null>(null);
  const [end, setEnd] = useState<string | null>(null);
  const [months, setMonths] = useState(Math.max(1, terms.min_stay));
  const [guests, setGuests] = useState(1);
  const [message, setMessage] = useState("");
  const { busy, error, setError, send } = useSubmit(listingId, info.mode, onDone);

  const stayEnd = daily ? end : start ? addMonths(start, months) : null;
  const units = daily ? (start && end ? diffDays(start, end) : 0) : months;
  const unit = info.unit_price;
  const fee = daily ? terms.cleaning_fee ?? 0 : 0;
  const total = unit && units ? unit.amount * units + fee : null;
  const maxGuests = terms.max_guests ?? 10;
  const maxMonths = Math.min(terms.max_stay ?? 24, 60);

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!start || !stayEnd) return setError(t(daily ? "book.pickNights" : "book.pickStart"));
    void send("bookings", daily
      ? { start, end: stayEnd, guests, message: message.trim() || null }
      : { start, months, guests, message: message.trim() || null });
  }

  return (
    <form onSubmit={submit} className="space-y-4 rounded-[var(--radius-card)] border border-line p-4">
      {daily ? (
        <StayCalendar today={first} last={last} busy={info.busy ?? []} start={start} end={end}
                      minNights={terms.min_stay} maxNights={terms.max_stay}
                      onChange={(s, e) => { setStart(s); setEnd(e); setError(null); }} />
      ) : (
        <div className="grid grid-cols-2 gap-3">
          <label className="block">
            <span className="label">{t("book.start")}</span>
            <input type="date" className="field" required min={first} max={last} value={start ?? ""}
                   onChange={(e) => setStart(e.target.value || null)} />
          </label>
          <label className="block">
            <span className="label">{t("book.months")}</span>
            <select className="field" value={months} onChange={(e) => setMonths(Number(e.target.value))}>
              {Array.from({ length: maxMonths - terms.min_stay + 1 }, (_, i) => terms.min_stay + i).map((n) => (
                <option key={n} value={n}>{t("book.monthsN", { n })}</option>
              ))}
            </select>
          </label>
        </div>
      )}

      {start && stayEnd && (
        <p className="rounded-[var(--radius-control)] bg-canvas px-3 py-2 text-sm tabular">
          {fmtDay(start, locale)} → {fmtDay(stayEnd, locale)} · {t(daily ? "book.nights" : "book.monthsN", { n: units })}
        </p>
      )}

      <label className="block">
        <span className="label">{t("book.guests")}</span>
        <select className="field" value={guests} onChange={(e) => setGuests(Number(e.target.value))}>
          {Array.from({ length: maxGuests }, (_, i) => i + 1).map((n) => <option key={n} value={n}>{t("book.guestsN", { n })}</option>)}
        </select>
      </label>
      <label className="block">
        <span className="label">{t("book.message")}</span>
        <textarea className="field" rows={3} maxLength={1000} value={message} placeholder={t("book.messagePlaceholder")}
                  onChange={(e) => setMessage(e.target.value)} dir="auto" />
      </label>

      <Terms info={info} />
      {total !== null && unit && (
        <dl className="space-y-1 border-t border-line pt-3 text-sm tabular">
          <div className="flex justify-between"><dt className="text-ink-soft">
            {t(daily ? "book.lineNights" : "book.lineMonths", { n: units, price: formatMoney(unit, locale) ?? "" })}
          </dt><dd>{formatMoney({ amount: unit.amount * units, currency: unit.currency }, locale)}</dd></div>
          {fee > 0 && <div className="flex justify-between"><dt className="text-ink-soft">{t("book.cleaning")}</dt>
            <dd>{formatMoney({ amount: fee, currency: unit.currency }, locale)}</dd></div>}
          <div className="flex justify-between font-semibold"><dt>{t("book.estimate")}</dt>
            <dd>{formatMoney({ amount: total, currency: unit.currency }, locale)}</dd></div>
        </dl>
      )}
      <p className="text-xs text-ink-soft">{t("book.noPayment")}</p>
      {error && <p className="text-sm text-danger" role="alert">{error}</p>}
      <button className="btn-primary w-full" disabled={busy || !start || !stayEnd}>
        {busy && <Loader2 size={16} className="animate-spin" />} {t("book.send")}
      </button>
    </form>
  );
}

function Terms({ info }: { info: RentalInfo }) {
  const t = useTranslations("rentals");
  const locale = useLocale();
  const terms = info.terms!;
  const currency = info.unit_price?.currency ?? null;
  const rows: string[] = [];
  if (terms.check_in_from) rows.push(t("terms.checkIn", { time: terms.check_in_from }));
  if (terms.check_out_until) rows.push(t("terms.checkOut", { time: terms.check_out_until }));
  if (terms.deposit_amount && currency) rows.push(t("terms.deposit", { amount: formatMoney({ amount: terms.deposit_amount, currency }, locale) ?? "" }));
  if (terms.min_stay > 1) rows.push(t(info.mode === "daily" ? "terms.minNights" : "terms.minMonths", { n: terms.min_stay }));
  if (!rows.length && !terms.house_rules) return null;
  return (
    <div className="space-y-1 text-sm">
      {rows.map((r) => <p key={r} className="text-ink-soft">{r}</p>)}
      {terms.house_rules && (
        <details className="text-sm">
          <summary className="cursor-pointer font-semibold">{t("terms.houseRules")}</summary>
          <p className="mt-1 whitespace-pre-line text-ink-soft" dir="auto">{terms.house_rules}</p>
        </details>
      )}
    </div>
  );
}

type Doc = { asset_id: string; kind: RentalDocKind | "other"; name: string };

function ApplyForm({ listingId, info, onDone }: { listingId: string; info: RentalInfo; onDone: () => void }) {
  const t = useTranslations("rentals");
  const terms = info.terms!;
  const today = info.today!;
  const currency = info.unit_price?.currency ?? "EUR";
  const [moveIn, setMoveIn] = useState(addDays(today, 30));
  const [term, setTerm] = useState(12);
  const [occupants, setOccupants] = useState(1);
  const [pets, setPets] = useState(false);
  const [employment, setEmployment] = useState("");
  const [income, setIncome] = useState("");
  const [message, setMessage] = useState("");
  const [docs, setDocs] = useState<Doc[]>([]);
  const [uploading, setUploading] = useState<string | null>(null);
  const [kind, setKind] = useState<RentalDocKind | "other">(terms.documents[0] ?? "id");
  const file = useRef<HTMLInputElement>(null);
  const { busy, error, setError, send } = useSubmit(listingId, info.mode, onDone);
  const missing = terms.documents.filter((k) => !docs.some((d) => d.kind === k));

  async function add(f: File | undefined) {
    if (!f) return;
    if (docs.length >= MAX_FILES) return setError(t("apply.tooMany", { n: MAX_FILES }));
    const image = f.type.startsWith("image/");
    if (!image && f.type !== "application/pdf") return setError(t("apply.fileType"));
    setUploading(f.name);
    setError(null);
    try {
      const up = await uploadMedia(f, image ? "image" : "document", f.type, api, "deal_document");
      setDocs((cur) => [...cur, { asset_id: up.asset_id, kind, name: f.name }]);
      const next = terms.documents.find((k) => k !== kind && !docs.some((d) => d.kind === k));
      if (next) setKind(next);
    } catch {
      setError(t("apply.uploadFailed"));
    } finally {
      setUploading(null);
      if (file.current) file.current.value = "";
    }
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    if (missing.length) return setError(t("errors.documents_missing"));
    const amount = income.trim() ? toMinor(income, currency) : null;
    if (income.trim() && amount === null) return setError(t("apply.badIncome"));
    void send("applications", {
      move_in: moveIn, term_months: term, occupants, pets, employment: employment.trim() || null,
      monthly_income: amount, income_currency: amount === null ? null : currency, message: message.trim() || null,
      documents: docs.map((d) => ({ asset_id: d.asset_id, kind: d.kind })),
    });
  }

  return (
    <form onSubmit={submit} className="space-y-4 rounded-[var(--radius-card)] border border-line p-4">
      <div className="grid grid-cols-2 gap-3">
        <label className="block">
          <span className="label">{t("apply.moveIn")}</span>
          <input type="date" className="field" required min={today} max={addDays(today, 365)} value={moveIn}
                 onChange={(e) => setMoveIn(e.target.value)} />
        </label>
        <label className="block">
          <span className="label">{t("apply.term")}</span>
          <select className="field" value={term} onChange={(e) => setTerm(Number(e.target.value))}>
            {[6, 12, 18, 24, 36, 48, 60].map((n) => <option key={n} value={n}>{t("book.monthsN", { n })}</option>)}
          </select>
        </label>
        <label className="block">
          <span className="label">{t("apply.occupants")}</span>
          <input type="number" className="field" min={1} max={50} value={occupants} onChange={(e) => setOccupants(Math.max(1, Number(e.target.value) || 1))} />
        </label>
        <label className="flex items-end gap-2 pb-2.5 text-sm">
          <input type="checkbox" checked={pets} onChange={(e) => setPets(e.target.checked)} /> {t("apply.pets")}
        </label>
      </div>
      <label className="block">
        <span className="label">{t("apply.employment")}</span>
        <input className="field" maxLength={200} value={employment} placeholder={t("apply.employmentPlaceholder")}
               onChange={(e) => setEmployment(e.target.value)} dir="auto" />
      </label>
      <label className="block">
        <span className="label">{t("apply.income", { currency })}</span>
        <input className="field tabular" inputMode="decimal" value={income} onChange={(e) => setIncome(e.target.value)} />
        <span className="mt-1 block text-xs text-ink-soft">{t("apply.incomeHint")}</span>
      </label>
      <label className="block">
        <span className="label">{t("apply.message")}</span>
        <textarea className="field" rows={3} maxLength={2000} value={message} placeholder={t("apply.messagePlaceholder")}
                  onChange={(e) => setMessage(e.target.value)} dir="auto" />
      </label>

      <fieldset className="space-y-2">
        <legend className="label">{t("apply.documents")}</legend>
        {terms.documents.length > 0 && (
          <p className="text-xs text-ink-soft">{t("apply.required", { list: terms.documents.map((k) => t(`docs.${k}`)).join(", ") })}</p>
        )}
        <ul className="space-y-1.5">
          {docs.map((d) => (
            <li key={d.asset_id} className="flex items-center gap-2 rounded-[var(--radius-control)] bg-canvas px-3 py-1.5 text-sm">
              <FileCheck2 size={15} className="text-trust" />
              <span className="font-medium">{t(`docs.${d.kind}`)}</span>
              <span className="min-w-0 flex-1 truncate text-ink-soft" dir="auto">{d.name}</span>
              <button type="button" className="text-ink-faint hover:text-danger" aria-label={t("apply.remove")}
                      onClick={() => setDocs((cur) => cur.filter((x) => x.asset_id !== d.asset_id))}><Trash2 size={15} /></button>
            </li>
          ))}
        </ul>
        {docs.length < MAX_FILES && (
          <div className="flex gap-2">
            <select className="field w-auto" aria-label={t("apply.docKind")} value={kind} onChange={(e) => setKind(e.target.value as RentalDocKind | "other")}>
              {[...ALL_DOCS, "other" as const].map((k) => <option key={k} value={k}>{t(`docs.${k}`)}</option>)}
            </select>
            <button type="button" className="btn border border-line-strong" disabled={Boolean(uploading)} onClick={() => file.current?.click()}>
              {uploading ? <Loader2 size={16} className="animate-spin" /> : <FileUp size={16} />} {t("apply.upload")}
            </button>
            <input ref={file} type="file" accept="image/jpeg,image/png,image/webp,application/pdf" className="hidden"
                   onChange={(e) => void add(e.target.files?.[0])} />
          </div>
        )}
        <p className="text-xs text-ink-soft">{t("apply.privacy")}</p>
      </fieldset>

      <Terms info={info} />
      {error && <p className="text-sm text-danger" role="alert">{error}</p>}
      <button className="btn-primary w-full" disabled={busy || Boolean(uploading)}>
        {busy && <Loader2 size={16} className="animate-spin" />} {t("apply.send")}
      </button>
    </form>
  );
}
