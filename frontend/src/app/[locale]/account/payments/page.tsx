"use client";

import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { ArrowUpRight, Banknote, CalendarCheck2, ChevronDown, CircleDollarSign, CreditCard, FlaskConical, HandCoins, Hourglass, Wallet } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useFormatter, useLocale, useTranslations } from "next-intl";
import { Suspense, useState, type ReactNode } from "react";
import { ProblemNote } from "@/components/billing/bits";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { bookingHref, gatewayRate, PAYOUT_FILTERS, payoutTone, type Payout, type PayoutPage, type PayoutTotals } from "@/lib/payouts";

const PAGE = 30;
type Filter = (typeof PAYOUT_FILTERS)[number];

export default function PaymentsPage() {
  return <Suspense fallback={<div className="skeleton h-40" />}><Payments /></Suspense>;
}

/**
 * The money of every booking taken on VENDII (car rentals now, Stays next): what the customer paid, the payment
 * gateway's fee, VENDII's fee, and what the merchant gets and when, or, for cash, the fee the merchant owes.
 */
function Payments() {
  const t = useTranslations("payments");
  const params = useSearchParams();
  const focusId = params.get("id");
  const [filter, setFilter] = useState<Filter>("all");

  const list = useInfiniteQuery({
    queryKey: ["my-payments", filter],
    initialPageParam: 0,
    queryFn: ({ pageParam }) => {
      const q = new URLSearchParams({ limit: String(PAGE), offset: String(pageParam) });
      if (filter !== "all") q.set("status", filter);
      return api<PayoutPage>(`/v1/me/payments?${q}`);
    },
    getNextPageParam: (last, all) => (last.has_more ? all.length * PAGE : undefined),
  });
  const focused = useQuery({
    queryKey: ["my-payment", focusId],
    queryFn: () => api<Payout>(`/v1/me/payments/${focusId}`),
    enabled: Boolean(focusId),
  });

  const first = list.data?.pages[0];
  const items = list.data?.pages.flatMap((p) => p.items) ?? [];
  const anyTest = items.some((i) => i.test) || Boolean(focused.data?.test);

  return (
    <div className="space-y-6">
      <header className="relative overflow-hidden rounded-2xl border border-book/20 bg-book-tint p-5 sm:p-6">
        <div className="flex items-start gap-3">
          <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-book text-on-book"><Wallet size={22} /></span>
          <div className="min-w-0">
            <h1 className="font-display text-2xl font-bold">{t("title")}</h1>
            <p className="mt-1 max-w-2xl text-sm text-ink-soft">{t("subtitle", { days: first?.payout_business_days ?? 10 })}</p>
          </div>
        </div>
        <ul className="mt-4 grid gap-2 text-xs text-ink-soft sm:grid-cols-2">
          <li className="flex items-start gap-2"><CreditCard size={14} className="mt-0.5 shrink-0 text-book-strong" /> {t("howCard", { days: first?.payout_business_days ?? 10 })}</li>
          <li className="flex items-start gap-2"><Banknote size={14} className="mt-0.5 shrink-0 text-book-strong" /> {t("howCash")}</li>
        </ul>
      </header>

      {anyTest ? (
        <p className="flex items-center gap-2 rounded-xl border border-amber-300/60 bg-amber-50 px-4 py-2.5 text-sm text-amber-900">
          <FlaskConical size={16} className="shrink-0" /> {t("testNote")}
        </p>
      ) : null}

      {focused.data ? (
        <section className="panel border-book/40 ring-2 ring-book/20">
          <Row p={focused.data} open />
        </section>
      ) : null}

      {list.isLoading ? <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">{[0, 1, 2, 3].map((i) => <div key={i} className="skeleton h-24" />)}</div> : null}
      {first ? (first.totals.length ? first.totals.map((tot) => <Summary key={tot.currency} totals={tot} multi={first.totals.length > 1} />) : null) : null}

      <div className="flex gap-1.5 overflow-x-auto pb-1" role="tablist">
        {PAYOUT_FILTERS.map((f) => (
          <button key={f} type="button" role="tab" aria-selected={filter === f} onClick={() => setFilter(f)}
                  className={`shrink-0 rounded-full border px-3 py-1.5 text-xs font-semibold transition ${filter === f
                    ? "border-book bg-book text-on-book" : "border-ink/10 bg-surface text-ink-soft hover:border-book/40 hover:text-ink"}`}>
            {t(`filter.${f}`)}
          </button>
        ))}
      </div>

      <section className="panel overflow-hidden">
        <ProblemNote error={list.error} fallback={t("loadFailed")} />
        {list.isLoading ? <div className="skeleton h-40" /> : null}
        {list.data && items.length === 0 ? (
          <div className="p-10 text-center">
            <CircleDollarSign size={28} className="mx-auto text-ink-soft/60" />
            <p className="mt-2 text-sm font-semibold">{t(filter === "all" ? "empty" : "emptyFilter")}</p>
            {filter === "all" ? <p className="mx-auto mt-1 max-w-md text-xs text-ink-soft">{t("emptyHint")}</p> : null}
          </div>
        ) : null}
        {items.length ? <ul className="divide-y divide-ink/5">{items.map((p) => <li key={p.id}><Row p={p} /></li>)}</ul> : null}
        {list.hasNextPage ? (
          <div className="border-t border-ink/5 p-3 text-center">
            <button type="button" className="btn-ghost text-sm" disabled={list.isFetchingNextPage} onClick={() => list.fetchNextPage()}>
              {t("more")}
            </button>
          </div>
        ) : null}
      </section>
    </div>
  );
}

/** Four figures for one currency: on its way, to be sent, sent, and fees owed on cash bookings. */
function Summary({ totals, multi }: { totals: PayoutTotals; multi: boolean }) {
  const t = useTranslations("payments");
  const locale = useLocale();
  const f = useFormatter();
  const money = (n: number) => formatMoney({ amount: n, currency: totals.currency }, locale) ?? "—";
  const date = (d: string | null | undefined) => (d ? f.dateTime(new Date(`${String(d).slice(0, 10)}T12:00:00Z`), { dateStyle: "medium" }) : null);
  const owedFee = (totals.owed?.platform_fee ?? 0) + (totals.pending?.platform_fee ?? 0);

  return (
    <section aria-label={totals.currency}>
      {multi ? <h2 className="mb-2 text-xs font-bold uppercase tracking-wide text-ink-soft">{totals.currency}</h2> : null}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Card icon={<Hourglass size={16} />} label={t("sum.held")} value={money(totals.held?.net ?? 0)}
              hint={t("sum.heldHint", { n: totals.held?.count ?? 0 })} />
        <Card icon={<CalendarCheck2 size={16} />} label={t("sum.due")} value={money(totals.due?.net ?? 0)} strong
              hint={totals.due?.next_due ? t("sum.dueHint", { date: date(totals.due.next_due) ?? "" }) : t("sum.dueNone")} />
        <Card icon={<ArrowUpRight size={16} />} label={t("sum.paid")} value={money(totals.paid?.net ?? 0)}
              hint={t("sum.paidHint", { n: totals.paid?.count ?? 0 })} />
        <Card icon={<HandCoins size={16} />} label={t("sum.owed")} value={money(owedFee)} warn={Boolean(totals.owed?.count)}
              hint={totals.owed?.next_due ? t("sum.owedHint", { date: date(totals.owed.next_due) ?? "" }) : t("sum.owedNone")} />
      </div>
    </section>
  );
}

function Card({ icon, label, value, hint, strong, warn }: { icon: ReactNode; label: string; value: string; hint: string; strong?: boolean; warn?: boolean }) {
  return (
    <div className={`panel p-4 ${strong ? "border-book/30 bg-book-tint/60" : ""} ${warn ? "border-amber-300/70" : ""}`}>
      <p className={`flex items-center gap-1.5 text-xs font-semibold ${strong ? "text-book-strong" : warn ? "text-amber-700" : "text-ink-soft"}`}>{icon} {label}</p>
      <p className="mt-1.5 font-display text-2xl font-bold tabular-nums">{value}</p>
      <p className="mt-0.5 text-xs text-ink-soft">{hint}</p>
    </div>
  );
}

/** One booking: its headline figures, and the full breakdown when opened. */
function Row({ p, open: startOpen = false }: { p: Payout; open?: boolean }) {
  const t = useTranslations("payments");
  const locale = useLocale();
  const f = useFormatter();
  const [open, setOpen] = useState(startOpen);
  const money = (n: number) => formatMoney({ amount: n, currency: p.currency }, locale) ?? "—";
  const day = (d: string | null) => (d ? f.dateTime(new Date(`${String(d).slice(0, 10)}T12:00:00Z`), { dateStyle: "medium" }) : "—");
  const when = p.starts_at && p.ends_at
    ? f.dateTimeRange(new Date(p.starts_at), new Date(p.ends_at), { dateStyle: "medium" })
    : f.dateTime(new Date(p.created_at), { dateStyle: "medium" });
  const cash = p.method === "cash";
  const headline = p.status === "cancelled" ? money(0) : cash ? `−${money(p.platform_fee)}` : money(p.net);

  return (
    <div>
      <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open}
              className="flex w-full items-center gap-3 px-4 py-3 text-start hover:bg-ink/[0.03]">
        <span className={`grid size-9 shrink-0 place-items-center rounded-lg ${cash ? "bg-amber-50 text-amber-700" : "bg-book-tint text-book-strong"}`}>
          {cash ? <Banknote size={17} /> : <CreditCard size={17} />}
        </span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold">{p.title}</p>
          <p className="truncate text-xs text-ink-soft">
            <span className="font-mono">{p.code}</span> · {t(`source.${p.source}`)} · {when}
          </p>
        </div>
        <div className="hidden text-end sm:block">
          <p className="text-xs text-ink-soft">{t("col.amount")}</p>
          <p className="text-sm tabular-nums">{money(p.gross)}</p>
        </div>
        <div className="w-28 text-end">
          <p className="text-xs text-ink-soft">{cash ? t("col.youOwe") : t("col.youGet")}</p>
          <p className={`text-sm font-bold tabular-nums ${cash && p.status !== "cancelled" ? "text-amber-700" : ""}`}>{headline}</p>
        </div>
        <span className={`hidden shrink-0 rounded-full px-2 py-0.5 text-[11px] font-semibold md:inline ${payoutTone(p.status)}`}>{t(`status.${p.status}`)}</span>
        <ChevronDown size={16} className={`shrink-0 text-ink-soft transition ${open ? "rotate-180" : ""}`} />
      </button>

      {open ? (
        <div className="grid gap-4 bg-ink/[0.02] px-4 pb-4 pt-1 md:grid-cols-[1fr_auto]">
          <dl className="max-w-md space-y-1.5 text-sm">
            <Line k={t("line.booked")} v={money(p.booked)} />
            {p.refunded ? <Line k={t("line.refunded")} v={`−${money(p.refunded)}`} /> : null}
            {cash ? <Line k={t("line.collected")} v={money(p.gross)} /> : (
              <Line k={t("line.gateway", { rate: gatewayRate(p), fixed: money(p.gateway_fee_fixed) })} v={`−${money(p.gateway_fee)}`} />
            )}
            <Line k={t("line.vendii", { pct: p.platform_fee_pct })} v={`−${money(p.platform_fee)}`} />
            <div className="border-t border-ink/10 pt-1.5">
              <Line k={cash ? t("line.youOwe") : t("line.youGet")} v={headline} bold />
            </div>
          </dl>
          <div className="space-y-2 text-sm md:min-w-56">
            <span className={`inline-block rounded-full px-2 py-0.5 text-[11px] font-semibold md:hidden ${payoutTone(p.status)}`}>{t(`status.${p.status}`)}</span>
            <p className="text-xs text-ink-soft">{t(`explain.${p.status}`)}</p>
            {p.due_on && !p.paid_at ? <Fact k={cash ? t("fact.feeDue") : t("fact.payoutOn")} v={day(p.due_on)} /> : null}
            {p.paid_at ? <Fact k={cash ? t("fact.received") : t("fact.paidOn")} v={day(p.paid_at)} /> : null}
            {p.reference ? <Fact k={t("fact.reference")} v={p.reference} mono /> : null}
            {p.test ? <p className="flex items-center gap-1 text-xs font-semibold text-amber-700"><FlaskConical size={13} /> {t("test")}</p> : null}
            <Link href={bookingHref(p)} className="inline-flex items-center gap-1 text-xs font-semibold text-book-strong hover:underline">
              {t("openBooking")} <ArrowUpRight size={13} className="rtl:-scale-x-100" />
            </Link>
          </div>
        </div>
      ) : null}
    </div>
  );
}

function Line({ k, v, bold }: { k: string; v: string; bold?: boolean }) {
  return (
    <div className={`flex items-baseline justify-between gap-6 ${bold ? "font-bold" : ""}`}>
      <dt className={bold ? "" : "text-ink-soft"}>{k}</dt>
      <dd className="tabular-nums">{v}</dd>
    </div>
  );
}

function Fact({ k, v, mono }: { k: string; v: string; mono?: boolean }) {
  return (
    <p className="text-xs"><span className="text-ink-soft">{k}: </span><span className={`font-semibold ${mono ? "font-mono" : ""}`} dir={mono ? "ltr" : undefined}>{v}</span></p>
  );
}
