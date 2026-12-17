"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, FileText, KeyRound, ListChecks, Loader2, MapPin, PawPrint, Undo2, UsersRound, X } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { Suspense, useEffect, useRef, useState, type ReactNode } from "react";
import { fmtDay } from "@/components/listing/RentalPanel";
import { Link, useRouter } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { formatMoney, fromMinor, toMinor } from "@/lib/format";
import { mediaUrl } from "@/lib/media";
import type { RentalApplication, StayBooking } from "@/lib/types";

type Role = "guest" | "host";
type Scope = "open" | "past";

const TONE: Record<string, string> = {
  requested: "bg-signal-tint text-ink", submitted: "bg-signal-tint text-ink", shortlisted: "bg-cobalt-tint text-cobalt",
  accepted: "bg-trust-tint text-trust", approved: "bg-trust-tint text-trust", agreed: "bg-trust-tint text-trust",
  completed: "bg-cobalt-tint text-cobalt", declined: "bg-danger-tint text-danger", cancelled: "bg-canvas text-ink-faint",
  expired: "bg-canvas text-ink-faint", withdrawn: "bg-canvas text-ink-faint",
};
const ERRORS = new Set(["not_open", "lapsed", "dates_taken", "stay_started", "reason_needed", "decline_instead", "bad_start"]);

export default function RentalsPage() {
  return <Suspense fallback={<div className="skeleton h-40" />}><Rentals /></Suspense>;
}

/**
 * Stays and leases in one place. "My stays" are the requests and applications I sent; "My homes" are the ones that
 * came in for homes I let. Each card offers only what that side can do now. Nothing here takes or sends money.
 */
function Rentals() {
  const t = useTranslations("rentals");
  const params = useSearchParams();
  const router = useRouter();
  const bookingId = params.get("booking");
  const applicationId = params.get("application");
  const [role, setRole] = useState<Role>(params.get("role") === "host" ? "host" : "guest");
  const [scope, setScope] = useState<Scope>("open");

  // A link from a notification names one request: open the tab it belongs to.
  const focused = useQuery<StayBooking | RentalApplication>({
    queryKey: ["rental-item", bookingId ?? applicationId],
    queryFn: () => bookingId
      ? api<StayBooking>(`/v1/bookings/${bookingId}`)
      : api<RentalApplication>(`/v1/rental-applications/${applicationId}`),
    enabled: Boolean(bookingId || applicationId),
    retry: false,
  });
  useEffect(() => {
    const x = focused.data;
    if (!x) return;
    setRole(x.side);
    const open = x.type === "booking"
      ? x.status === "requested" || (x.status === "accepted" && x.end > new Date().toISOString().slice(0, 10))
      : ["submitted", "shortlisted", "approved"].includes(x.status);
    setScope(open ? "open" : "past");
  }, [focused.data]);

  const q = useQuery({
    queryKey: ["rentals", role, scope],
    queryFn: () => api<{ bookings: StayBooking[]; applications: RentalApplication[] }>("/v1/me/rentals", { query: { role, scope } }),
  });
  const focus = bookingId ?? applicationId;

  function pick(next: Role) {
    setRole(next);
    if (focus) router.replace("/account/rentals");
  }

  const empty = q.data && q.data.bookings.length === 0 && q.data.applications.length === 0;
  return (
    <div className="space-y-5">
      <div className="flex items-start gap-3">
        <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-cobalt text-on-cobalt"><KeyRound size={22} /></span>
        <div className="min-w-0">
          <h1 className="text-[28px] font-bold leading-tight">{t("page.title")}</h1>
          <p className="text-ink-soft">{t("page.subtitle")}</p>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <div className="scroller" role="tablist" aria-label={t("page.title")}>
          {(["guest", "host"] as const).map((r) => (
            <button key={r} role="tab" aria-selected={role === r} onClick={() => pick(r)} className={`chip shrink-0 ${role === r ? "chip-on" : ""}`}>
              {t(`page.role.${r}`)}
            </button>
          ))}
        </div>
        <div className="ms-auto flex gap-1.5">
          {(["open", "past"] as const).map((s) => (
            <button key={s} aria-pressed={scope === s} onClick={() => setScope(s)} className={`chip ${scope === s ? "chip-on" : ""}`}>{t(`page.scope.${s}`)}</button>
          ))}
        </div>
      </div>

      {q.isLoading && <div className="space-y-3"><div className="skeleton h-28" /><div className="skeleton h-28" /></div>}
      {empty && <div className="panel p-10 text-center text-ink-soft">{t(role === "guest" ? "page.noneGuest" : "page.noneHost")}</div>}
      <ul className="space-y-3">
        {q.data?.applications.map((a) => <li key={a.id}><ApplicationCard a={a} highlight={a.id === focus} /></li>)}
        {q.data?.bookings.map((b) => <li key={b.id}><BookingCard b={b} highlight={b.id === focus} /></li>)}
      </ul>
      <p className="text-xs text-ink-soft">{t("page.noPayment")}</p>
    </div>
  );
}

function useAct(path: string, listingId: string) {
  const t = useTranslations("rentals");
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function act(action: string, body: unknown = {}): Promise<boolean> {
    setBusy(true);
    setError(null);
    try {
      await api(`${path}/${action}`, { method: "POST", body });
      await Promise.all([
        qc.invalidateQueries({ queryKey: ["rentals"] }),
        qc.invalidateQueries({ queryKey: ["rental-item"] }),
        qc.invalidateQueries({ queryKey: ["rental", listingId] }),
      ]);
      return true;
    } catch (err) {
      const c = err instanceof ApiError ? err.problem.code : undefined;
      setError(c && ERRORS.has(c) ? t(`errors.${c}`) : err instanceof ApiError ? err.problem.title : t("errors.failed"));
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, act };
}

function Shell({ highlight, listing, status, label, other, children, footer }: {
  highlight: boolean;
  footer: ReactNode;
  listing: StayBooking["listing"];
  status: string;
  label: string;
  other: StayBooking["other"];
  children: ReactNode;
}) {
  const t = useTranslations("rentals");
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (highlight) ref.current?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [highlight]);
  const cover = mediaUrl(listing.cover_key);
  return (
    <div ref={ref} className={`panel p-4 sm:p-5 ${highlight ? "ring-2 ring-cobalt" : ""}`}>
      <div className="flex gap-4">
        <Link href={`/l/${listing.code}`} className="block h-20 w-24 shrink-0 overflow-hidden rounded-[var(--radius-control)] bg-canvas">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          {cover && <img src={cover} alt="" className="h-full w-full object-cover" loading="lazy" />}
        </Link>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${TONE[status] ?? "bg-canvas"}`}>{t(`status.${status}`)}</span>
            <span className="text-xs text-ink-soft">{label}</span>
          </div>
          <Link href={`/l/${listing.code}`} className="mt-1 block truncate font-semibold hover:text-cobalt" dir="auto">{listing.title}</Link>
          {children}
          <p className="text-sm text-ink-soft">
            {listing.area && <span dir="auto">{listing.area} · </span>}
            {other && (other.handle
              ? <Link href={`/u/${other.handle}`} className="hover:text-ink">{other.name}</Link>
              : <span>{other.name}</span>)}
          </p>
        </div>
      </div>
      <div className="mt-3 space-y-3 empty:hidden">{footer}</div>
    </div>
  );
}

function BookingCard({ b, highlight }: { b: StayBooking; highlight: boolean }) {
  const t = useTranslations("rentals");
  const locale = useLocale();
  const { busy, error, act } = useAct(`/v1/bookings/${b.id}`, b.listing.id);
  const [mode, setMode] = useState<"decline" | "cancel" | null>(null);
  const [reason, setReason] = useState("");
  const money = (amount: number | null) => formatMoney({ amount, currency: b.price.currency }, locale);
  const needsReason = mode === "cancel" && b.side === "host";

  async function finish(action: "decline" | "cancel") {
    if (needsReason && !reason.trim()) return;
    if (await act(action, { reason: reason.trim() || null })) {
      setMode(null);
      setReason("");
    }
  }

  const footer = (
    <>
      {b.status === "requested" && b.side === "host" && (
        <p className="text-sm font-semibold text-cobalt">
          {t("card.answerBy", { date: new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" }).format(new Date(b.respond_by)) })}
        </p>
      )}
      {b.address && <p className="inline-flex items-center gap-1.5 text-sm font-medium" dir="auto"><MapPin size={14} className="text-cobalt" /> {b.address}</p>}
      {b.status === "accepted" && (b.check_in_from || b.check_out_until) && (
        <p className="text-sm text-ink-soft">
          {[b.check_in_from && t("terms.checkIn", { time: b.check_in_from }), b.check_out_until && t("terms.checkOut", { time: b.check_out_until })]
            .filter(Boolean).join(" · ")}
        </p>
      )}
      {b.status === "accepted" && b.deposit_amount ? <p className="text-sm text-ink-soft">{t("terms.deposit", { amount: money(b.deposit_amount) ?? "" })}</p> : null}
      {b.message && <p className="rounded-[var(--radius-control)] bg-canvas px-3 py-2 text-sm" dir="auto">{b.message}</p>}
      <Closed reason={b.closed_reason} decline={b.decline_reason} cancel={b.cancel_reason} byMe={b.cancelled_by_me} status={b.status} />

      {mode && (
        <div className="space-y-2 rounded-[var(--radius-card)] border border-line p-3">
          <label className="block">
            <span className="label">{t(needsReason ? "card.reasonRequired" : "card.reason")}</span>
            <textarea className="field" rows={2} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} dir="auto" />
          </label>
          <div className="flex gap-2">
            <button className="btn-danger" disabled={busy || (needsReason && !reason.trim())} onClick={() => void finish(mode)}>
              {busy && <Loader2 size={16} className="animate-spin" />} {t(mode === "decline" ? "card.confirmDecline" : "card.confirmCancel")}
            </button>
            <button className="btn-ghost" onClick={() => setMode(null)}>{t("card.back")}</button>
          </div>
        </div>
      )}
      {error && <p className="text-sm text-danger" role="alert">{error}</p>}
      {!mode && (b.can_accept || b.can_decline || b.can_cancel) && (
        <div className="flex flex-wrap gap-2">
          {b.can_accept && (
            <button className="chip border-transparent bg-trust text-white hover:opacity-90" disabled={busy} onClick={() => void act("accept")}>
              {busy ? <Loader2 size={15} className="animate-spin" /> : <Check size={15} />} {t("card.accept")}
            </button>
          )}
          {b.can_decline && <button className="chip text-danger" onClick={() => setMode("decline")}><X size={15} /> {t("card.decline")}</button>}
          {b.can_cancel && (
            <button className="chip text-danger" onClick={() => setMode("cancel")}>
              <X size={15} /> {t(b.status === "requested" ? "card.withdraw" : "card.cancel")}
            </button>
          )}
        </div>
      )}
    </>
  );

  return (
    <Shell highlight={highlight} listing={b.listing} status={b.status} other={b.other}
           label={`${t(`mode.${b.mode}`)} · ${b.code}`} footer={footer}>
      <p className="text-sm tabular">
        {fmtDay(b.start, locale)} → {fmtDay(b.end, locale)} · {t(b.mode === "daily" ? "book.nights" : "book.monthsN", { n: b.units })}
        {" · "}{t("book.guestsN", { n: b.guests })}
      </p>
      {b.estimate.amount !== null && <p className="text-sm font-semibold tabular">{t("card.estimate", { amount: money(b.estimate.amount) ?? "" })}</p>}
    </Shell>
  );
}

function Closed({ reason, decline, cancel, byMe, status }: {
  reason: string | null; decline: string | null; cancel: string | null; byMe: boolean; status: string;
}) {
  const t = useTranslations("rentals");
  let text: string | null = null;
  if (reason) text = t(`closed.${reason}`);
  else if (status === "declined") text = decline ? `${t("closed.declined")}: ${decline}` : t("closed.declined");
  else if (status === "cancelled") text = `${t(byMe ? "closed.cancelledByYou" : "closed.cancelledByThem")}${cancel ? `: ${cancel}` : ""}`;
  return text ? <p className="text-sm text-ink-soft" dir="auto">{text}</p> : null;
}

function ApplicationCard({ a, highlight }: { a: RentalApplication; highlight: boolean }) {
  const t = useTranslations("rentals");
  const locale = useLocale();
  const { busy, error, act } = useAct(`/v1/rental-applications/${a.id}`, a.listing.id);
  const [mode, setMode] = useState<"decline" | "approve" | null>(null);
  const [reason, setReason] = useState("");
  const [open, setOpen] = useState(highlight || a.side === "guest");
  const full = useQuery({
    queryKey: ["rental-item", a.id, "full"],
    queryFn: () => api<RentalApplication>(`/v1/rental-applications/${a.id}`),
    enabled: open && a.side === "host" && a.documents_count > 0 && !a.documents_purged,
    staleTime: 60_000, // the file links last 15 minutes
  });
  const docs = full.data?.documents ?? a.documents;
  const money = (amount: number, currency: string) => formatMoney({ amount, currency }, locale) ?? "";

  const footer = (
    <>
      {a.side === "host" && (
        <button className="text-sm font-semibold text-cobalt hover:underline" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          {t(open ? "card.hideDetails" : "card.showDetails")}
        </button>
      )}
      {open && (
        <dl className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-2">
          <Row icon={<UsersRound size={14} />} label={t("apply.occupants")} value={String(a.occupants)} />
          <Row icon={<PawPrint size={14} />} label={t("apply.pets")} value={t(a.pets ? "card.yes" : "card.no")} />
          {a.employment && <Row label={t("apply.employment")} value={a.employment} />}
          {a.income && <Row label={t("card.income")} value={money(a.income.amount, a.income.currency)} />}
          {a.viewing && (
            <Row label={t("card.viewing")}
                 value={`${new Intl.DateTimeFormat(locale, { dateStyle: "medium" }).format(new Date(a.viewing.at))} · ${t(a.viewing.status === "completed" ? "card.viewingDone" : "card.viewingHeld")}`} />
          )}
        </dl>
      )}
      {open && a.message && <p className="rounded-[var(--radius-control)] bg-canvas px-3 py-2 text-sm" dir="auto">{a.message}</p>}
      {open && a.side === "host" && a.documents_count > 0 && (
        a.documents_purged ? <p className="text-sm text-ink-soft">{t("card.docsPurged")}</p>
          : docs.length > 0 ? (
            <ul className="flex flex-wrap gap-2">
              {docs.map((d) => (
                <li key={d.asset_id}>
                  <a href={d.url} target="_blank" rel="noopener noreferrer" className="chip"><FileText size={14} /> {t(`docs.${d.doc_kind}`)}</a>
                </li>
              ))}
            </ul>
          ) : <div className="skeleton h-8 w-48" />
      )}
      {a.side === "guest" && a.documents_count > 0 && (
        <p className="text-xs text-ink-soft">{a.documents_purged ? t("card.docsPurged") : t("card.docsShared", { n: a.documents_count })}</p>
      )}

      {a.lease && <Lease a={a} />}
      {a.address && <p className="inline-flex items-center gap-1.5 text-sm font-medium" dir="auto"><MapPin size={14} className="text-cobalt" /> {a.address}</p>}
      {a.status === "agreed" && <p className="text-sm text-trust">{t(a.side === "host" ? "card.agreedHost" : "card.agreedGuest")}</p>}
      <Closed reason={a.closed_reason} decline={a.decline_reason} cancel={null} byMe={false} status={a.status} />

      {mode === "decline" && (
        <div className="space-y-2 rounded-[var(--radius-card)] border border-line p-3">
          <label className="block">
            <span className="label">{t("card.reason")}</span>
            <textarea className="field" rows={2} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} dir="auto" />
          </label>
          <div className="flex gap-2">
            <button className="btn-danger" disabled={busy}
                    onClick={() => void act("decline", { reason: reason.trim() || null }).then((ok) => { if (ok) setMode(null); })}>
              {busy && <Loader2 size={16} className="animate-spin" />} {t("card.confirmDecline")}
            </button>
            <button className="btn-ghost" onClick={() => setMode(null)}>{t("card.back")}</button>
          </div>
        </div>
      )}
      {mode === "approve" && (
        <LeaseForm a={a} busy={busy} onCancel={() => setMode(null)}
                   onSubmit={(body) => void act("approve", body).then((ok) => { if (ok) setMode(null); })} />
      )}
      {error && <p className="text-sm text-danger" role="alert">{error}</p>}
      {!mode && (a.can_shortlist || a.can_approve || a.can_decline || a.can_agree || a.can_withdraw) && (
        <div className="flex flex-wrap gap-2">
          {a.can_agree && (
            <button className="chip border-transparent bg-trust text-white hover:opacity-90" disabled={busy} onClick={() => void act("agree")}>
              {busy ? <Loader2 size={15} className="animate-spin" /> : <Check size={15} />} {t("card.agree")}
            </button>
          )}
          {a.can_approve && (
            <button className="chip border-transparent bg-trust text-white hover:opacity-90" onClick={() => setMode("approve")}>
              <Check size={15} /> {t(a.lease ? "card.changeLease" : "card.approve")}
            </button>
          )}
          {a.can_shortlist && <button className="chip" disabled={busy} onClick={() => void act("shortlist")}><ListChecks size={15} /> {t("card.shortlist")}</button>}
          {a.can_decline && <button className="chip text-danger" onClick={() => setMode("decline")}><X size={15} /> {t("card.decline")}</button>}
          {a.can_withdraw && <button className="chip text-danger" disabled={busy} onClick={() => void act("withdraw")}><Undo2 size={15} /> {t("card.withdrawApplication")}</button>}
        </div>
      )}
    </>
  );

  return (
    <Shell highlight={highlight} listing={a.listing} status={a.status} other={a.other}
           label={`${t("mode.yearly")} · ${a.code}`} footer={footer}>
      <p className="text-sm tabular">{t("apply.moveInOn", { date: fmtDay(a.move_in, locale) })} · {t("book.monthsN", { n: a.term_months })}</p>
    </Shell>
  );
}

function Row({ icon, label, value }: { icon?: ReactNode; label: string; value: string }) {
  return (
    <div className="flex items-center gap-1.5">
      {icon && <span className="text-ink-faint">{icon}</span>}
      <dt className="text-ink-soft">{label}:</dt>
      <dd className="font-medium" dir="auto">{value}</dd>
    </div>
  );
}

function Lease({ a }: { a: RentalApplication }) {
  const t = useTranslations("rentals");
  const locale = useLocale();
  const l = a.lease!;
  return (
    <div className="rounded-[var(--radius-card)] border border-trust/40 bg-trust-tint/40 p-3 text-sm">
      <p className="font-semibold">{t("lease.title")}</p>
      <dl className="mt-1 grid gap-x-4 gap-y-1 sm:grid-cols-2 tabular">
        <Row label={t("lease.rent")} value={formatMoney({ amount: l.rent_amount, currency: l.currency }, locale) ?? ""} />
        {l.deposit_amount != null && <Row label={t("lease.deposit")} value={formatMoney({ amount: l.deposit_amount, currency: l.currency }, locale) ?? ""} />}
        <Row label={t("lease.start")} value={fmtDay(l.start_on, locale)} />
        <Row label={t("lease.term")} value={t("book.monthsN", { n: l.term_months })} />
      </dl>
      {l.notes && <p className="mt-2 text-ink-soft" dir="auto">{l.notes}</p>}
      <p className="mt-2 text-xs text-ink-soft">{t("lease.signNote")}</p>
    </div>
  );
}

function LeaseForm({ a, busy, onSubmit, onCancel }: {
  a: RentalApplication; busy: boolean; onSubmit: (body: unknown) => void; onCancel: () => void;
}) {
  const t = useTranslations("rentals");
  const currency = a.lease?.currency ?? a.price.currency ?? "EUR";
  const monthly = a.price.period === "year" && a.price.amount ? Math.round(a.price.amount / 12) : a.price.amount;
  const [rent, setRent] = useState(a.lease ? fromMinor(a.lease.rent_amount, currency) : monthly ? fromMinor(monthly, currency) : "");
  const [deposit, setDeposit] = useState(a.lease?.deposit_amount != null ? fromMinor(a.lease.deposit_amount, currency) : "");
  const [start, setStart] = useState(a.lease?.start_on ?? a.move_in);
  const [term, setTerm] = useState(a.lease?.term_months ?? a.term_months);
  const [notes, setNotes] = useState(a.lease?.notes ?? "");
  const [bad, setBad] = useState(false);

  function submit() {
    const rentMinor = toMinor(rent, currency);
    const depositMinor = deposit.trim() ? toMinor(deposit, currency) : null;
    if (!rentMinor || (deposit.trim() && depositMinor === null)) return setBad(true);
    onSubmit({ rent_amount: rentMinor, currency, deposit_amount: depositMinor, start_on: start, term_months: term, notes: notes.trim() || null });
  }

  return (
    <div className="space-y-3 rounded-[var(--radius-card)] border border-line p-3">
      <p className="text-sm font-semibold">{t("lease.formTitle")}</p>
      <div className="grid grid-cols-2 gap-3">
        <label className="block">
          <span className="label">{t("lease.rentPerMonth", { currency })}</span>
          <input className="field tabular" inputMode="decimal" value={rent} onChange={(e) => { setRent(e.target.value); setBad(false); }} />
        </label>
        <label className="block">
          <span className="label">{t("lease.deposit")} ({currency})</span>
          <input className="field tabular" inputMode="decimal" value={deposit} onChange={(e) => { setDeposit(e.target.value); setBad(false); }} />
        </label>
        <label className="block">
          <span className="label">{t("lease.start")}</span>
          <input type="date" className="field" value={start} onChange={(e) => setStart(e.target.value)} />
        </label>
        <label className="block">
          <span className="label">{t("lease.term")}</span>
          <input type="number" className="field" min={1} max={120} value={term} onChange={(e) => setTerm(Math.min(120, Math.max(1, Number(e.target.value) || 1)))} />
        </label>
      </div>
      <label className="block">
        <span className="label">{t("lease.notes")}</span>
        <textarea className="field" rows={2} maxLength={1000} value={notes} placeholder={t("lease.notesPlaceholder")}
                  onChange={(e) => setNotes(e.target.value)} dir="auto" />
      </label>
      {bad && <p className="text-sm text-danger" role="alert">{t("lease.badAmount")}</p>}
      <div className="flex gap-2">
        <button className="btn-primary" disabled={busy} onClick={submit}>
          {busy && <Loader2 size={16} className="animate-spin" />} {t("lease.send")}
        </button>
        <button className="btn-ghost" onClick={onCancel}>{t("card.back")}</button>
      </div>
    </div>
  );
}
