"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BedDouble, CalendarDays, Check, CheckCircle2, Clock, CreditCard, KeyRound, Loader2, LogIn, LogOut, MessageSquareText, Star, UserRound, Users, Wallet, X,
} from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { Suspense, useEffect, useRef, useState } from "react";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { fmtAt, fmtDay, fmtTime, type Reservation, statusTone } from "@/lib/stays";

type Tab = "guest" | "host";
type Scope = "upcoming" | "past";

const ERRORS = new Set([
  "reservation_closed", "time_passed", "not_available", "nothing_to_pay", "payment_expired", "payments_unavailable",
  "not_ready", "not_paid", "too_early", "not_checked_in", "not_finished", "already_reviewed", "failed",
]);
const TONE: Record<ReturnType<typeof statusTone>, string> = {
  trust: "bg-trust-tint text-trust", signal: "bg-signal-tint text-ink", danger: "bg-danger/10 text-danger", quiet: "bg-ink/5 text-ink-soft", book: "bg-book-tint text-book",
};
const SCORE_KEYS = ["cleanliness", "comfort", "location", "facilities", "staff", "value"] as const;

export default function StaysAccountPage() {
  return <Suspense fallback={<div className="skeleton h-40" />}><Stays /></Suspense>;
}

/** Stays in one place: the places I booked, and, for my places, the bookings with what I can do on each now. */
function Stays() {
  const t = useTranslations("stays");
  const params = useSearchParams();
  const focusId = params.get("id");
  const [tab, setTab] = useState<Tab>(params.get("tab") === "host" ? "host" : "guest");
  const [scope, setScope] = useState<Scope>("upcoming");
  const focused = useQuery({
    queryKey: ["stay-res", focusId],
    queryFn: () => api<Reservation>(`/v1/stays/reservations/${focusId}`),
    enabled: Boolean(focusId),
    retry: false,
  });
  useEffect(() => { if (focused.data) setTab(focused.data.role); }, [focused.data]);

  return (
    <div className="space-y-6">
      <div className="flex items-start gap-3">
        <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-book text-on-book"><BedDouble size={22} /></span>
        <div><h1 className="text-[28px] font-bold leading-tight">{t("mine.title")}</h1><p className="text-ink-soft">{t("mine.subtitle")}</p></div>
      </div>
      {params.get("booked") === "1" && focused.data && (
        <div className="flex items-start gap-3 rounded-2xl bg-trust-tint p-4 text-trust" role="status">
          <CheckCircle2 size={22} className="shrink-0" aria-hidden />
          <div><p className="font-bold">{t(`mine.booked.${focused.data.status === "requested" ? "requested" : focused.data.status === "awaiting_payment" ? "pay" : "confirmed"}`)}</p>
            <p className="text-sm text-ink">{t("mine.bookedHint", { code: focused.data.code })}</p></div>
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        {(["guest", "host"] as const).map((k) => (
          <button key={k} type="button" onClick={() => setTab(k)} aria-pressed={tab === k} className={`chip h-9 ${tab === k ? "chip-on" : ""}`}>
            {k === "guest" ? <BedDouble size={15} /> : <KeyRound size={15} />} {t(`mine.tabs.${k}`)}
          </button>
        ))}
        <div className="ms-auto flex gap-1.5">
          {(["upcoming", "past"] as const).map((k) => (
            <button key={k} type="button" onClick={() => setScope(k)} aria-pressed={scope === k} className={`chip h-8 ${scope === k ? "chip-on" : ""}`}>{t(`mine.scope.${k}`)}</button>
          ))}
        </div>
      </div>
      {focused.data && focused.data.role === tab && <ul><Item r={focused.data} focused /></ul>}
      <List role={tab} scope={scope} skip={focused.data?.id ?? null} />
    </div>
  );
}

function List({ role, scope, skip }: { role: Tab; scope: Scope; skip: string | null }) {
  const t = useTranslations("stays");
  const q = useQuery({ queryKey: ["my-stays", role, scope], queryFn: () => api<{ items: Reservation[] }>("/v1/me/stays", { query: { role, scope } }) });
  if (q.isLoading) return <div className="skeleton h-40" />;
  if (q.isError) return <p className="panel p-6 text-danger">{t("errors.failed")}</p>;
  const items = (q.data?.items ?? []).filter((r) => r.id !== skip);
  if (items.length === 0 && !skip) {
    return (
      <div className="panel px-6 py-12 text-center">
        <span className="mx-auto grid h-12 w-12 place-items-center rounded-2xl bg-book-tint text-book">{role === "guest" ? <BedDouble size={22} /> : <KeyRound size={22} />}</span>
        <p className="mt-3 font-semibold">{role === "guest" ? t("mine.noneGuest") : t("mine.noneHost")}</p>
        <Link href={role === "guest" ? "/stays" : "/account/listings"} className="btn-book mt-5 inline-flex h-10 px-4">{role === "guest" ? t("mine.find") : t("mine.manage")}</Link>
      </div>
    );
  }
  return <ul className="space-y-3">{items.map((r) => <Item key={r.id} r={r} focused={false} />)}</ul>;
}

function Item({ r, focused }: { r: Reservation; focused: boolean }) {
  const t = useTranslations("stays");
  const locale = useLocale();
  const qc = useQueryClient();
  const ref = useRef<HTMLLIElement>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [panel, setPanel] = useState<"decline" | "cancel" | "review" | null>(null);
  const [reason, setReason] = useState("");
  const [open, setOpen] = useState(focused);
  useEffect(() => { if (focused) ref.current?.scrollIntoView({ block: "center" }); }, [focused]);
  const money = (v: number | null | undefined) => (v == null ? "" : formatMoney({ amount: v, currency: r.currency }, locale) ?? "");
  const host = r.role === "host";

  async function act(path: string, body: unknown = {}) {
    setBusy(path);
    setError(null);
    try {
      await api(`/v1/stays/reservations/${r.id}/${path}`, { method: "POST", body });
      setPanel(null);
      setReason("");
      await Promise.all([qc.invalidateQueries({ queryKey: ["my-stays"] }), qc.invalidateQueries({ queryKey: ["stay-res"] })]);
    } catch (err) {
      const c = err instanceof ApiError ? err.problem.code : null;
      setError(c && ERRORS.has(c) ? t(`errors.${c}`, { n: 0 }) : err instanceof ApiError ? err.problem.title : t("errors.failed"));
    } finally {
      setBusy(null);
    }
  }
  const has = (a: string) => r.actions.includes(a);
  const btn = (key: string, label: string, onClick: () => void, kind: "primary" | "chip" | "danger" = "chip", Icon?: typeof Check) => (
    <button key={key} type="button" disabled={busy !== null} onClick={onClick}
            className={kind === "primary" ? "btn-book h-9 px-3 text-sm" : kind === "danger" ? "chip h-9 text-danger" : "chip h-9"}>
      {busy === key ? <Loader2 size={14} className="animate-spin" /> : Icon ? <Icon size={14} /> : null} {label}
    </button>
  );
  const who = [t("adults", { n: r.adults }), r.children ? t("children", { n: r.children }) : null].filter(Boolean).join(", ");

  return (
    <li ref={ref} className={`panel overflow-hidden ${focused ? "ring-2 ring-book" : ""}`}>
      <div className="flex flex-wrap gap-4 p-4">
        {r.listing.cover ? (
          // eslint-disable-next-line @next/next/no-img-element -- media worker variant
          <img src={r.listing.cover} alt="" className="h-24 w-32 shrink-0 rounded-[var(--radius-control)] object-cover" />
        ) : <div className="grid h-24 w-32 shrink-0 place-items-center rounded-[var(--radius-control)] bg-canvas text-ink-faint"><BedDouble size={28} /></div>}
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className={`inline-flex h-6 items-center rounded-full px-2.5 text-xs font-semibold ${TONE[statusTone(r.status)]}`}>{t(`status.${r.status}`)}</span>
            <span className="text-xs text-ink-faint tabular">{r.code}</span>
          </div>
          <Link href={`/l/${r.listing.code}`} className="block truncate font-semibold hover:text-book" dir="auto">{r.listing.title}</Link>
          <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-ink-soft">
            <span className="inline-flex items-center gap-1 tabular"><CalendarDays size={14} aria-hidden /> {fmtDay(r.check_in, locale)} – {fmtDay(r.check_out, locale)} · {t("nights", { n: r.nights })}</span>
            <span className="inline-flex items-center gap-1"><BedDouble size={14} aria-hidden /> <span dir="auto">{r.room.name}</span>{r.rooms > 1 ? ` × ${r.rooms}` : ""}</span>
            <span className="inline-flex items-center gap-1"><Users size={14} aria-hidden /> {who}</span>
            {host && <span className="inline-flex items-center gap-1"><UserRound size={14} aria-hidden /> {r.guest.name}</span>}
          </p>
        </div>
        <div className="text-end">
          <p className="text-lg font-bold tabular">{money(r.total)}</p>
          <p className="inline-flex items-center gap-1 text-xs text-ink-soft">
            {r.payment.method === "card" ? <CreditCard size={12} aria-hidden /> : <Wallet size={12} aria-hidden />}
            {t(`payState.${r.payment.method}.${r.payment.status === "paid" ? "paid" : "due"}`)}{r.payment.test ? ` · ${t("testMode")}` : ""}
          </p>
          {host && r.payout && <p className="text-xs text-ink-soft">{t("mine.net", { amount: money(r.payout.net) })}</p>}
        </div>
      </div>

      {(r.status === "awaiting_payment" && !host && r.payment.pay_by) && (
        <p className="mx-4 mb-3 flex items-center gap-2 rounded-xl bg-signal-tint px-3 py-2 text-sm"><Clock size={15} aria-hidden /> {t("mine.payBy", { when: fmtAt(r.payment.pay_by, locale, Intl.DateTimeFormat().resolvedOptions().timeZone) })}</p>
      )}
      {(r.status === "requested" && r.respond_by) && (
        <p className="mx-4 mb-3 flex items-center gap-2 rounded-xl bg-signal-tint px-3 py-2 text-sm"><Clock size={15} aria-hidden />
          {host ? t("mine.answerBy", { when: fmtAt(r.respond_by, locale, Intl.DateTimeFormat().resolvedOptions().timeZone) }) : t("mine.waiting")}</p>
      )}

      <div className="flex flex-wrap items-center gap-2 border-t border-line px-4 py-3">
        {has("pay") && btn("pay-test", t("mine.act.pay", { amount: money(r.total) }), () => void act("pay-test"), "primary", CreditCard)}
        {has("accept") && btn("accept", t("mine.act.accept"), () => void act("accept"), "primary", Check)}
        {has("decline") && btn("decline", t("mine.act.decline"), () => setPanel(panel === "decline" ? null : "decline"), "danger", X)}
        {has("check_in") && btn("check-in", t("mine.act.checkIn"), () => void act("check-in"), "primary", LogIn)}
        {has("check_out") && btn("check-out", t("mine.act.checkOut"), () => void act("check-out"), "primary", LogOut)}
        {has("no_show") && btn("no-show", t("mine.act.noShow"), () => void act("no-show"), "danger")}
        {has("review") && btn("review", t("mine.act.review"), () => setPanel(panel === "review" ? null : "review"), "primary", Star)}
        {has("cancel") && btn("cancel", t("mine.act.cancel"), () => setPanel(panel === "cancel" ? null : "cancel"), "danger", X)}
        <button type="button" className="ms-auto text-sm font-semibold text-book hover:underline" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
          {open ? t("mine.less") : t("mine.details")}
        </button>
      </div>

      {(panel === "decline" || panel === "cancel") && (
        <div className="space-y-3 border-t border-line bg-canvas p-4">
          {panel === "cancel" && !host && (
            <p className="text-sm">{r.payment.status === "paid"
              ? (r.refund_if_cancelled ? t("mine.refund", { amount: money(r.refund_if_cancelled) }) : t("mine.noRefund"))
              : t("mine.cancelFree")}</p>
          )}
          {panel === "cancel" && host && <p className="text-sm">{t("mine.hostCancel")}</p>}
          <textarea className="field" rows={2} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} placeholder={t("mine.reason")} dir="auto" />
          <div className="flex gap-2">
            {btn(panel, panel === "cancel" ? t("mine.act.confirmCancel") : t("mine.act.confirmDecline"), () => void act(panel, { reason: reason.trim() || null }), "danger")}
            <button type="button" className="btn-ghost h-9 px-3 text-sm" onClick={() => setPanel(null)}>{t("mine.keep")}</button>
          </div>
        </div>
      )}
      {panel === "review" && <Review host={host} busy={busy !== null} onSend={(body) => void act("review", body)} />}
      {error && <p className="border-t border-line px-4 py-3 text-sm text-danger" role="alert">{error}</p>}

      {open && (
        <div className="grid gap-4 border-t border-line p-4 text-sm sm:grid-cols-2">
          <dl className="space-y-1.5">
            <div className="flex justify-between gap-3"><dt className="text-ink-soft">{t("search.checkIn")}</dt><dd>{fmtDay(r.check_in, locale)}</dd></div>
            <div className="flex justify-between gap-3"><dt className="text-ink-soft">{t("search.checkOut")}</dt><dd>{fmtDay(r.check_out, locale)}</dd></div>
            <div className="flex justify-between gap-3"><dt className="text-ink-soft">{t("mine.rate")}</dt><dd>{t(`plan.${r.rate_plan}`)}{r.breakfast || r.quote.breakfast_included ? ` · ${t("breakfastIncluded")}` : ""}</dd></div>
            <div className="flex justify-between gap-3"><dt className="text-ink-soft">{t("policy.cancellation")}</dt><dd>{r.rate_plan === "non_refundable" ? t("noRefund") : t(`cancellation.${r.cancellation}`)}</dd></div>
            {r.guest.arrival_time && <div className="flex justify-between gap-3"><dt className="text-ink-soft">{t("checkout.arrival")}</dt><dd>{fmtTime(r.guest.arrival_time, locale)}</dd></div>}
            {r.pay_at_property > 0 && <div className="flex justify-between gap-3"><dt className="text-ink-soft">{t("checkout.atProperty")}</dt><dd className="tabular">{money(r.pay_at_property)}</dd></div>}
            {host && r.payout && <div className="flex justify-between gap-3"><dt className="text-ink-soft">{t("mine.fee")}</dt><dd className="tabular">{money(r.payout.fee)}</dd></div>}
            {r.payment.refund > 0 && <div className="flex justify-between gap-3"><dt className="text-ink-soft">{t("mine.refunded")}</dt><dd className="tabular">{money(r.payment.refund)}</dd></div>}
          </dl>
          <div className="space-y-2">
            {r.guest.requests && <p className="flex gap-2 rounded-xl bg-canvas p-3"><MessageSquareText size={15} className="mt-0.5 shrink-0 text-ink-soft" aria-hidden /> <span dir="auto">{r.guest.requests}</span></p>}
            {r.closed_reason && <p className="rounded-xl bg-canvas p-3 text-ink-soft" dir="auto">{r.closed_reason}</p>}
            <p className="text-ink-soft">{host ? t("mine.guestIs", { name: r.guest.name }) : t("mine.hostIs", { name: r.host.name })}</p>
            {host && <Link href={`/account/listings/${r.listing.id}/stay`} className="font-semibold text-book hover:underline">{t("owner.manage")}</Link>}
            {r.payment.method === "card" && <Link href="/account/payments" className="block font-semibold text-book hover:underline">{t("mine.payments")}</Link>}
          </div>
        </div>
      )}
    </li>
  );
}

/** A review after the stay: the guest scores the place (overall and six parts); the place scores the guest. */
function Review({ host, busy, onSend }: { host: boolean; busy: boolean; onSend: (body: { overall: number; scores: Record<string, number>; body: string | null }) => void }) {
  const t = useTranslations("stays");
  const [overall, setOverall] = useState(0);
  const [scores, setScores] = useState<Record<string, number>>({});
  const [text, setText] = useState("");
  const stars = (value: number, set: (n: number) => void, label: string) => (
    <div className="flex items-center gap-1" role="radiogroup" aria-label={label}>
      {[1, 2, 3, 4, 5].map((n) => (
        <button key={n} type="button" role="radio" aria-checked={value === n} aria-label={String(n)} onClick={() => set(n)} className="p-0.5">
          <Star size={22} className={n <= value ? "fill-signal text-signal" : "text-line-strong"} />
        </button>
      ))}
    </div>
  );
  return (
    <div className="space-y-4 border-t border-line bg-canvas p-4">
      <div><p className="mb-1 text-sm font-semibold">{host ? t("review.guest") : t("review.overall")}</p>{stars(overall, setOverall, t("review.overall"))}</div>
      {!host && (
        <div className="grid gap-3 sm:grid-cols-2">
          {SCORE_KEYS.map((k) => (
            <div key={k} className="flex items-center justify-between gap-2 text-sm"><span>{t(`reviewScore.${k}`)}</span>{stars(scores[k] ?? 0, (n) => setScores((s) => ({ ...s, [k]: n })), t(`reviewScore.${k}`))}</div>
          ))}
        </div>
      )}
      <textarea className="field" rows={3} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} placeholder={t("review.placeholder")} dir="auto" />
      <button type="button" className="btn-book h-10 px-4" disabled={busy || overall === 0}
              onClick={() => onSend({ overall, scores: host ? {} : scores, body: text.trim() || null })}>{t("review.send")}</button>
      <p className="text-xs text-ink-soft">{t("review.hint")}</p>
    </div>
  );
}
