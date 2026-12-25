"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, BedDouble, CalendarDays, Check, Coffee, CreditCard, Info, Loader2, Lock, ShieldCheck, Users, Wallet, Zap } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { Suspense, useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useRouter } from "@/i18n/routing";
import { api, ApiError, newClientId } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useAuthPanel } from "@/lib/authPanel";
import { formatMoney } from "@/lib/format";
import { fmtAt, fmtDay, fmtTime, type PropertyPage, type QuoteOut, type RatePlan, readStay, type Reservation, todayIn } from "@/lib/stays";

const ERRORS = new Set([
  "bad_dates", "too_soon", "too_far", "too_long", "adult_per_room", "no_children", "too_many_adults", "too_many_children",
  "min_nights", "max_nights", "closed_to_arrival", "closed", "no_nonrefundable", "no_breakfast", "not_available",
  "own_listing", "payment_not_accepted", "payments_unavailable", "too_many_requests", "too_many_rooms", "bookings_paused",
  "listing_closed", "room_closed", "not_for_stays", "bad_guests",
]);
const HOURS = Array.from({ length: 24 }, (_, h) => `${String(h).padStart(2, "0")}:00`);

export default function CheckoutPage() {
  return <Suspense fallback={<div className="container-page py-10"><div className="skeleton h-96" /></div>}><Checkout /></Suspense>;
}

/**
 * The last step of a stay: who is coming and when they arrive, anything to ask the place, breakfast where it's
 * extra, how to pay (card on VENDII, or at the property), and the price line by line, with what is paid later at
 * the property (the city tax, a deposit). The price shown is the price the booking keeps.
 */
function Checkout() {
  const t = useTranslations("stays");
  const locale = useLocale();
  const router = useRouter();
  const params = useSearchParams();
  const { session, ready } = useAuth();
  const authPanel = useAuthPanel();
  const listingId = params.get("listing") ?? "";
  const code = params.get("code") ?? "";
  const roomId = params.get("room") ?? "";
  const plan: RatePlan = params.get("plan") === "non_refundable" ? "non_refundable" : "standard";

  const page = useQuery({
    queryKey: ["stay-checkout-page", listingId, params.toString()],
    queryFn: async () => {
      const first = await api<PropertyPage>(`/v1/stays/${listingId}`);
      const stay = readStay(Object.fromEntries(params.entries()), todayIn(first.timezone));
      return { stay, page: await api<PropertyPage>(`/v1/stays/${listingId}`, { query: { ...stay } }) };
    },
    enabled: Boolean(listingId && roomId),
    retry: false,
  });
  const stay = page.data?.stay;
  const p = page.data?.page;
  const room = p?.rooms.find((r) => r.id === roomId);
  const methods = useMemo(() => (p ? p.policies.payment_methods.filter((m) => m !== "card" || p.card) : []), [p]);

  const [breakfast, setBreakfast] = useState(false);
  const [name, setName] = useState("");
  const [arrival, setArrival] = useState("");
  const [requests, setRequests] = useState("");
  const [pay, setPay] = useState<"card" | "cash">("card");
  const [agree, setAgree] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [key] = useState(() => newClientId());
  useEffect(() => { if (methods.length && !methods.includes(pay)) setPay(methods[0]!); }, [methods, pay]);

  const quote = useQuery({
    queryKey: ["stay-quote", listingId, roomId, plan, breakfast, stay?.check_in, stay?.check_out, stay?.adults, stay?.children, stay?.rooms],
    queryFn: () => api<QuoteOut>(`/v1/stays/${listingId}/quote`, {
      method: "POST",
      body: { room_type_id: roomId, check_in: stay!.check_in, check_out: stay!.check_out, adults: stay!.adults, children: stay!.children, rooms: stay!.rooms, rate_plan: plan, breakfast },
    }),
    enabled: Boolean(stay && room),
    retry: false,
  });

  const money = (a: number | null | undefined) => (a == null || !p ? null : formatMoney({ amount: a, currency: p.currency }, locale));
  const errText = (err: unknown) => {
    const c = err instanceof ApiError ? err.problem.code : null;
    return c && ERRORS.has(c) ? t(`errors.${c}`, { n: 0 }) : err instanceof ApiError ? err.problem.title : t("errors.failed");
  };

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!session) { authPanel.open({ next: `/stays/checkout?${params.toString()}` }); return; }
    if (!stay || !room) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api<Reservation>(`/v1/stays/${listingId}/reservations`, {
        method: "POST", idempotencyKey: key,
        body: {
          room_type_id: roomId, check_in: stay.check_in, check_out: stay.check_out, adults: stay.adults, children: stay.children,
          rooms: stay.rooms, rate_plan: plan, breakfast, payment_method: pay, guest_name: name.trim() || null,
          arrival_time: arrival || null, special_requests: requests.trim() || null,
        },
      });
      router.push({ pathname: "/account/stays", query: { id: res.id, booked: "1" } });
    } catch (err) {
      setError(errText(err));
      setBusy(false);
    }
  }

  const back = { pathname: `/l/${code}`, query: Object.fromEntries([...params.entries()].filter(([k]) => ["check_in", "check_out", "adults", "children", "rooms"].includes(k))) };
  if (!listingId || !roomId) return <Empty text={t("checkout.missing")} />;
  if (page.isLoading) return <div className="container-page grid gap-6 py-10 lg:grid-cols-[1fr_400px]"><div className="skeleton h-[32rem]" /><div className="skeleton h-80" /></div>;
  if (page.isError || !p || !stay) return <Empty text={page.error ? errText(page.error) : t("errors.failed")} back={code ? back : undefined} />;
  if (!room) return <Empty text={t("errors.room_closed")} back={back} />;
  const q = quote.data?.quote;
  const instant = p.policies.instant_book;
  const who = [t("adults", { n: stay.adults }), stay.children ? t("children", { n: stay.children }) : null].filter(Boolean).join(", ");
  const line = (label: string, amount: number, minus = false) => amount ? (
    <div className="flex justify-between gap-4 text-sm"><dt className="text-ink-soft">{label}</dt><dd className={`tabular ${minus ? "text-trust" : ""}`}>{minus ? "−" : ""}{money(amount)}</dd></div>
  ) : null;

  return (
    <div className="container-page py-6 sm:py-10">
      <Link href={back} className="inline-flex items-center gap-1.5 text-sm text-ink-soft hover:text-ink"><ArrowLeft size={15} className="rtl:rotate-180" /> {t("checkout.back")}</Link>
      <h1 className="display mt-3 text-[30px] font-bold leading-tight sm:text-[40px]">{t("checkout.title")}</h1>
      <ol className="mt-3 flex flex-wrap items-center gap-2 text-sm" aria-label={t("checkout.steps")}>
        {(["choose", "details", "done"] as const).map((s, i) => (
          <li key={s} className={`inline-flex items-center gap-2 ${i === 1 ? "font-bold text-book" : "text-ink-soft"}`}>
            <span className={`grid h-6 w-6 place-items-center rounded-full text-xs ${i === 0 ? "bg-book text-on-book" : i === 1 ? "ring-2 ring-book" : "ring-1 ring-line-strong"}`}>{i === 0 ? <Check size={13} /> : i + 1}</span>
            {t(`checkout.step.${s}`)}{i < 2 && <span aria-hidden className="mx-1 h-px w-6 bg-line-strong" />}
          </li>
        ))}
      </ol>

      <form onSubmit={submit} className="mt-6 grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_400px] lg:gap-8">
        <div className="min-w-0 space-y-6">
          <section className="panel space-y-4 p-5 sm:p-6">
            <h2 className="text-lg font-bold">{t("checkout.who")}</h2>
            {ready && !session && (
              <div className="flex flex-wrap items-center gap-3 rounded-xl bg-cobalt-tint p-4 text-sm">
                <Info size={18} className="shrink-0 text-cobalt" aria-hidden />
                <p className="me-auto">{t("checkout.signInHint")}</p>
                <button type="button" className="btn-primary h-9 px-4" onClick={() => authPanel.open({ next: `/stays/checkout?${params.toString()}` })}>{t("checkout.signIn")}</button>
              </div>
            )}
            <label className="block">
              <span className="label">{t("checkout.name")}</span>
              <input className="field" maxLength={120} autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} dir="auto" placeholder={t("checkout.namePlaceholder")} />
              <span className="mt-1 block text-xs text-ink-soft">{t("checkout.nameHint")}</span>
            </label>
            <div className="grid gap-4 sm:grid-cols-2">
              <label className="block">
                <span className="label">{t("checkout.arrival")}</span>
                <select className="field" value={arrival} onChange={(e) => setArrival(e.target.value)}>
                  <option value="">{t("checkout.arrivalUnknown")}</option>
                  {HOURS.map((h) => <option key={h} value={h}>{fmtTime(h, locale)}</option>)}
                </select>
                <span className="mt-1 block text-xs text-ink-soft">
                  {p.policies.check_in_until
                    ? t("policy.between", { a: fmtTime(p.policies.check_in_from, locale) ?? "", b: fmtTime(p.policies.check_in_until, locale) ?? "" })
                    : t("policy.from", { a: fmtTime(p.policies.check_in_from, locale) ?? "" })}
                </span>
              </label>
              {room.breakfast === "optional" && (
                <label className="flex cursor-pointer items-start gap-3 rounded-xl p-3 ring-1 ring-line sm:mt-6">
                  <input type="checkbox" className="mt-0.5 size-4 accent-book" checked={breakfast} onChange={(e) => setBreakfast(e.target.checked)} />
                  <span><span className="inline-flex items-center gap-1.5 font-semibold"><Coffee size={15} aria-hidden /> {t("checkout.addBreakfast")}</span>
                    <span className="block text-xs text-ink-soft">{t("checkout.breakfastPrice", { amount: money(room.breakfast_price) ?? "" })}</span></span>
                </label>
              )}
            </div>
            <label className="block">
              <span className="label">{t("checkout.requests")}</span>
              <textarea className="field" rows={3} maxLength={1000} value={requests} onChange={(e) => setRequests(e.target.value)} dir="auto" placeholder={t("checkout.requestsPlaceholder")} />
              <span className="mt-1 block text-xs text-ink-soft">{t("checkout.requestsHint")}</span>
            </label>
          </section>

          <section className="panel space-y-4 p-5 sm:p-6">
            <h2 className="text-lg font-bold">{t("checkout.howPay")}</h2>
            {methods.length === 0 ? <p className="text-sm text-danger">{t("errors.payments_unavailable")}</p> : (
              <div className="grid gap-3 sm:grid-cols-2">
                {methods.map((m) => (
                  <label key={m} className={`flex cursor-pointer items-start gap-3 rounded-xl p-4 ring-1 transition ${pay === m ? "bg-book-tint ring-2 ring-book" : "ring-line hover:ring-line-strong"}`}>
                    <input type="radio" name="pay" className="mt-1 size-4 accent-book" checked={pay === m} onChange={() => setPay(m)} />
                    <span>
                      <span className="inline-flex items-center gap-1.5 font-semibold">{m === "card" ? <CreditCard size={16} aria-hidden /> : <Wallet size={16} aria-hidden />} {t(`checkout.pay.${m}`)}</span>
                      <span className="block text-xs text-ink-soft">{t(`checkout.payHint.${m}`, { min: 30 })}</span>
                    </span>
                  </label>
                ))}
              </div>
            )}
            {pay === "card" && methods.includes("card") && (
              <p className="flex items-start gap-2 rounded-xl bg-signal-tint p-3 text-xs leading-relaxed"><Lock size={14} className="mt-0.5 shrink-0" aria-hidden /> {t("checkout.testMode")}</p>
            )}
          </section>

          <section className="panel space-y-3 p-5 sm:p-6">
            <h2 className="text-lg font-bold">{t("policy.title")}</h2>
            <p className="flex items-start gap-2 text-sm"><ShieldCheck size={17} className="mt-0.5 shrink-0 text-book" aria-hidden />
              {plan === "non_refundable" ? t("noRefundLong") : q?.free_until
                ? t("freeCancelUntilLong", { when: fmtAt(q.free_until, locale, p.timezone, { weekday: "long", day: "numeric", month: "long", hour: "numeric", minute: "2-digit" }) })
                : t(`cancellationLong.${p.policies.cancellation}`)}</p>
            <p className="flex items-start gap-2 text-sm">{instant ? <Zap size={17} className="mt-0.5 shrink-0 text-book" aria-hidden /> : <Info size={17} className="mt-0.5 shrink-0 text-book" aria-hidden />}
              {instant ? t("checkout.instant") : t("checkout.request", { h: p.policies.respond_hours })}</p>
            {p.policies.rules && <p className="whitespace-pre-line rounded-xl bg-canvas p-3 text-sm" dir="auto">{p.policies.rules}</p>}
            <label className="flex cursor-pointer items-start gap-3 pt-2 text-sm">
              <input type="checkbox" required className="mt-0.5 size-4 accent-book" checked={agree} onChange={(e) => setAgree(e.target.checked)} />
              <span>{t("checkout.agree")}</span>
            </label>
          </section>
        </div>

        <aside className="space-y-4 lg:sticky lg:top-24">
          <div className="card overflow-hidden">
            <div className="space-y-3 border-b border-line p-5">
              <p className="text-xs font-semibold uppercase tracking-[0.12em] text-book">{t(`type.${p.policies.property_type}`)}</p>
              <p className="text-lg font-bold leading-snug" dir="auto">{p.title}</p>
              <dl className="grid grid-cols-2 gap-3 text-sm">
                <div><dt className="text-xs text-ink-soft">{t("search.checkIn")}</dt><dd className="font-semibold">{fmtDay(stay.check_in, locale)}</dd>
                  <dd className="text-xs text-ink-soft">{t("policy.from", { a: fmtTime(p.policies.check_in_from, locale) ?? "" })}</dd></div>
                <div><dt className="text-xs text-ink-soft">{t("search.checkOut")}</dt><dd className="font-semibold">{fmtDay(stay.check_out, locale)}</dd>
                  <dd className="text-xs text-ink-soft">{t("policy.until", { a: fmtTime(p.policies.check_out_until, locale) ?? "" })}</dd></div>
              </dl>
              <ul className="space-y-1 text-sm text-ink-soft">
                <li className="flex items-center gap-2"><CalendarDays size={15} aria-hidden /> {t("nights", { n: stay.nights })}</li>
                <li className="flex items-center gap-2"><BedDouble size={15} aria-hidden /> <span dir="auto">{room.name}</span>{stay.rooms > 1 ? ` × ${stay.rooms}` : ""}</li>
                <li className="flex items-center gap-2"><Users size={15} aria-hidden /> {who}</li>
              </ul>
              <Link href={back} className="text-sm font-semibold text-book hover:underline">{t("checkout.change")}</Link>
            </div>
            <div className="space-y-2 p-5">
              <h2 className="font-bold">{t("checkout.price")}</h2>
              {quote.isLoading ? <div className="skeleton h-28" /> : quote.isError ? <p className="text-sm text-danger" role="alert">{errText(quote.error)}</p> : q && (
                <dl className="space-y-1.5">
                  {line(t("checkout.lineRooms", { n: q.nights, rooms: q.rooms }), q.room_total)}
                  {line(t("checkout.lineExtra"), q.extra_guests)}
                  {line(t("checkout.lineChildren"), q.children_fee)}
                  {line(t("checkout.lineBreakfast"), q.breakfast)}
                  {line(t("checkout.lineCleaning"), q.cleaning)}
                  {line(t(`discount.${q.discount_kind ?? "weekly"}`, { n: q.discount_pct }), q.discount, true)}
                  {line(t("plan.non_refundable"), q.nonref_discount, true)}
                  <div className="flex items-end justify-between gap-4 border-t border-line pt-3">
                    <dt className="font-bold">{t("checkout.total")}</dt>
                    <dd className="text-2xl font-bold tabular">{money(q.total)}</dd>
                  </div>
                  {(q.city_tax > 0 || (q.deposit ?? 0) > 0) && (
                    <div className="space-y-1 rounded-xl bg-canvas p-3 text-xs text-ink-soft">
                      <p className="font-semibold text-ink">{t("checkout.atProperty")}</p>
                      {q.city_tax > 0 && <p className="flex justify-between"><span>{t("policy.cityTax")}</span><span className="tabular">{money(q.city_tax)}</span></p>}
                      {(q.deposit ?? 0) > 0 && <p className="flex justify-between"><span>{t("policy.deposit")}</span><span className="tabular">{money(q.deposit)}</span></p>}
                    </div>
                  )}
                </dl>
              )}
              {quote.data && !quote.data.enough && <p className="text-sm font-semibold text-danger">{t("errors.not_available")}</p>}
              {error && <p className="rounded-xl bg-danger/10 p-3 text-sm text-danger" role="alert">{error}</p>}
              <button type="submit" className="btn-book mt-2 h-12 w-full justify-center text-base"
                      disabled={busy || !q || !quote.data?.enough || methods.length === 0 || !agree}>
                {busy && <Loader2 size={18} className="animate-spin" />}
                {!session ? t("checkout.signInToBook") : instant ? (pay === "card" ? t("checkout.bookPay") : t("checkout.book")) : t("checkout.sendRequest")}
              </button>
              <p className="text-center text-xs text-ink-soft">{instant ? (pay === "card" ? t("checkout.afterCard") : t("checkout.afterCash")) : t("checkout.afterRequest")}</p>
            </div>
          </div>
        </aside>
      </form>
    </div>
  );
}

function Empty({ text, back }: { text: string; back?: { pathname: string; query: Record<string, string> } }) {
  const t = useTranslations("stays");
  return (
    <div className="container-page py-16">
      <div className="panel mx-auto max-w-lg px-6 py-12 text-center">
        <span className="mx-auto grid h-14 w-14 place-items-center rounded-2xl bg-book-tint text-book"><BedDouble size={26} aria-hidden /></span>
        <p className="mt-4 text-lg font-semibold">{text}</p>
        <div className="mt-6 flex justify-center gap-3">
          {back && <Link href={back} className="btn-ghost h-10 px-4">{t("checkout.back")}</Link>}
          <Link href="/stays" className="btn-book h-10 px-4">{t("checkout.searchAgain")}</Link>
        </div>
      </div>
    </div>
  );
}
