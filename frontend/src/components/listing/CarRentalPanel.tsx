"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, Car, CreditCard, KeyRound, Loader2, MapPin, ShieldCheck, Wallet } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useRouter } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { type CarRental, type CarRentalInfo, type CarRentalQuote, fromSearch, nextHour, type PayMethod, type RentalPoint, toLocalInput } from "@/lib/carRental";
import { formatMoney } from "@/lib/format";

const ERRORS = new Set([
  "bad_period", "too_soon", "too_far", "too_short", "too_long", "bad_pickup", "pickup_required", "bad_dropoff",
  "no_delivery", "one_way_unavailable", "bad_extra", "driver_too_young", "license_too_new", "not_available",
  "own_listing", "payment_not_accepted", "payments_unavailable", "too_many_requests", "bookings_paused",
  "listing_closed", "no_price",
]);

/**
 * Renting a car from its listing page: pick-up and return times, where to pick it up and leave it (one of the
 * owner's points, or delivery to an address), with or without a driver, extras and how to pay. The price comes
 * from the API as the choices change, and it is the price the booking keeps.
 */
export function CarRentalPanel({ listingId, code }: { listingId: string; code: string }) {
  const t = useTranslations("carRental");
  const locale = useLocale();
  const router = useRouter();
  const qc = useQueryClient();
  const { session, ready } = useAuth();
  const q = useQuery({
    queryKey: ["car-rental", listingId, Boolean(session)],
    queryFn: () => api<CarRentalInfo>(`/v1/listings/${listingId}/car-rental`),
    enabled: ready,
    staleTime: 30_000,
  });
  const data = q.data;
  const terms = data?.terms;
  const [open, setOpen] = useState(false);
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [pickup, setPickup] = useState<string>("");      // a point id, or "address"
  const [pickupAddr, setPickupAddr] = useState("");
  const [dropoff, setDropoff] = useState<string>("same"); // "same", a point id, or "address"
  const [dropoffAddr, setDropoffAddr] = useState("");
  const [driver, setDriver] = useState(false);
  const [extras, setExtras] = useState<string[]>([]);
  const [age, setAge] = useState("");
  const [licence, setLicence] = useState("");
  const [pay, setPay] = useState<PayMethod>("cash");
  const [note, setNote] = useState("");
  const [quote, setQuote] = useState<CarRentalQuote | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!terms) return;
    const s = nextHour(Math.max(terms.notice_hours, 1) + 12);
    // Coming from the rental search: keep the times and the driver choice the renter searched with.
    const asked = fromSearch(window.location.search);
    setStart((v) => v || toLocalInput(asked?.start ?? s));
    setEnd((v) => v || toLocalInput(asked?.end ?? new Date(s.getTime() + Math.max(terms.min_days, 1) * 86_400_000)));
    setPay((v) => (terms.payment_methods.includes(v) ? v : terms.payment_methods[0] ?? "cash"));
    setDriver(terms.driver_mode === "required" || (asked?.driver === true && terms.driver_mode !== "none"));
    if (asked) setOpen(true);
    const first = data?.points?.find((p) => p.pickup);
    setPickup((v) => v || (first ? first.id : ""));
  }, [terms, data?.points]);

  const body = useMemo(() => {
    if (!start || !end) return null;
    const pp = pickup && pickup !== "address" ? pickup : null;
    return {
      start: new Date(start).toISOString(), end: new Date(end).toISOString(), with_driver: driver, extras,
      pickup_point_id: pp, pickup_address: pickup === "address" ? pickupAddr || null : null,
      dropoff_point_id: dropoff === "same" ? pp : dropoff !== "address" ? dropoff : null,
      dropoff_address: dropoff === "address" ? dropoffAddr || null : null,
    };
  }, [start, end, pickup, pickupAddr, dropoff, dropoffAddr, driver, extras]);

  useEffect(() => {
    if (!open || !body) return;
    const timer = setTimeout(() => {
      api<CarRentalQuote>(`/v1/listings/${listingId}/car-rental/quote`, { method: "POST", body })
        .then((r) => { setQuote(r); setError(r.available === false ? t("errors.not_available") : null); })
        .catch((err) => { setQuote(null); setError(message(err)); });
    }, 350);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, body, listingId]);

  /** "Tirana airport · Airport · +€15": what the point is and its fee, so an airport surcharge shows before booking. */
  function pointLabel(p: RentalPoint): string {
    const kind = p.kind && p.kind !== "office" ? ` · ${t(`pointKind.${p.kind}`)}` : "";
    const fee = p.fee ? ` · +${money(p.fee)}` : "";
    return `${p.name}${kind}${p.address ? ` · ${p.address}` : ""}${fee}`;
  }

  function message(err: unknown): string {
    const c = err instanceof ApiError ? err.problem.code : null;
    return c && ERRORS.has(c) ? t(`errors.${c}`) : err instanceof ApiError ? err.problem.title : t("errors.failed");
  }

  if (!data || data.available === false && !data.is_host && !data.mine) {
    return data?.rented_until ? <RentedUntil until={data.rented_until} /> : null;
  }
  if (!terms) return null;
  const money = (v: number | null | undefined) => formatMoney({ amount: v ?? 0, currency: data.price?.currency ?? "EUR" }, locale) ?? "";

  if (data.is_host) {
    return (
      <div className="grid gap-2">
        <Link href="/account/car-rentals?tab=host" className="btn w-full border border-line-strong">
          <KeyRound size={18} /> {t("host.bookings")}
        </Link>
        <Link href={`/account/listings/${listingId}/car-rental`} className="text-center text-sm font-semibold text-cobalt hover:underline">
          {t("host.settings")}
        </Link>
      </div>
    );
  }
  if (data.mine) return <Mine item={data.mine} />;

  function toggle() {
    if (!session) return router.push({ pathname: "/login", query: { next: `/l/${code}` } });
    setOpen((v) => !v);
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!body) return;
    setBusy(true);
    setError(null);
    try {
      const r = await api<CarRental>(`/v1/listings/${listingId}/car-rentals`, {
        method: "POST",
        body: { ...body, payment_method: pay, note: note || null,
                driver_age: driver ? null : Number(age) || null, license_years: driver ? null : Number(licence) || null },
      });
      await qc.invalidateQueries({ queryKey: ["car-rental", listingId] });
      router.push({ pathname: "/account/car-rentals", query: { id: r.id } });
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  const points = data.points ?? [];
  const pickups = points.filter((p) => p.pickup);
  const dropoffs = points.filter((p) => p.dropoff);
  const delivery = terms.delivery_fee != null;

  return (
    <div className="space-y-3">
      {data.rented_until && <RentedUntil until={data.rented_until} />}
      <div className="flex flex-wrap gap-1.5 text-xs">
        <span className="chip h-7 cursor-default">{terms.instant_book ? t("instant") : t("onRequest")}</span>
        <span className="chip h-7 cursor-default">{t(`cancellation.${terms.cancellation}`)}</span>
        {terms.driver_mode !== "none" && <span className="chip h-7 cursor-default">{t(`driverMode.${terms.driver_mode}`)}</span>}
        {terms.fleet_size > 1 && <span className="chip h-7 cursor-default">{t("fleet", { n: terms.fleet_size })}</span>}
      </div>
      <button type="button" className="btn-book w-full" aria-expanded={open} onClick={toggle}>
        <Car size={18} /> {t("rent")}
      </button>
      {open && (
        <form onSubmit={submit} className="space-y-4 rounded-[var(--radius-card)] border border-line p-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-1 xl:grid-cols-2">
            <label className="block">
              <span className="label">{t("pickupTime")}</span>
              <input type="datetime-local" className="field" step={1800} value={start} onChange={(e) => setStart(e.target.value)} required />
            </label>
            <label className="block">
              <span className="label">{t("returnTime")}</span>
              <input type="datetime-local" className="field" step={1800} value={end} min={start} onChange={(e) => setEnd(e.target.value)} required />
            </label>
          </div>

          {(pickups.length > 0 || delivery) && (
            <label className="block">
              <span className="label inline-flex items-center gap-1.5"><MapPin size={14} /> {t("pickupAt")}</span>
              <select className="field" value={pickup} onChange={(e) => setPickup(e.target.value)}>
                {pickups.length === 0 && <option value="">{t("atListing")}</option>}
                {pickups.map((p) => <option key={p.id} value={p.id}>{pointLabel(p)}</option>)}
                {delivery && <option value="address">{t("deliverTo", { fee: money(terms.delivery_fee) })}</option>}
              </select>
              {pickup === "address" && (
                <input className="field mt-2" maxLength={300} placeholder={t("addressPlaceholder")} value={pickupAddr}
                       onChange={(e) => setPickupAddr(e.target.value)} required dir="auto" />
              )}
            </label>
          )}
          {(dropoffs.length > 0 || delivery) && (
            <label className="block">
              <span className="label">{t("returnAt")}</span>
              <select className="field" value={dropoff} onChange={(e) => setDropoff(e.target.value)}>
                <option value="same">{t("sameAsPickup")}</option>
                {terms.one_way_fee != null && dropoffs.filter((p) => p.id !== pickup).map((p) => (
                  <option key={p.id} value={p.id}>{pointLabel(p)} · {t("oneWay", { fee: money(terms.one_way_fee) })}</option>
                ))}
                {delivery && <option value="address">{t("collectFrom", { fee: money(terms.delivery_fee) })}</option>}
              </select>
              {dropoff === "address" && (
                <input className="field mt-2" maxLength={300} placeholder={t("addressPlaceholder")} value={dropoffAddr}
                       onChange={(e) => setDropoffAddr(e.target.value)} required dir="auto" />
              )}
            </label>
          )}

          {terms.driver_mode === "optional" && (
            <label className="flex items-start gap-2.5 text-sm">
              <input type="checkbox" className="mt-0.5 h-4 w-4 accent-[var(--color-cobalt)]" checked={driver} onChange={(e) => setDriver(e.target.checked)} />
              <span><span className="font-semibold">{t("withDriver")}</span>
                <span className="block text-ink-soft">{t("driverPrice", { price: money(terms.driver_price_day) })}</span></span>
            </label>
          )}
          {terms.driver_mode === "required" && <p className="text-sm text-ink-soft">{t("driverIncluded", { price: money(terms.driver_price_day) })}</p>}

          {!driver && (
            <div className="grid grid-cols-2 gap-3">
              <label className="block">
                <span className="label">{t("driverAge")}</span>
                <input className="field" inputMode="numeric" min={16} max={120} type="number" value={age} onChange={(e) => setAge(e.target.value)} required />
                <span className="mt-1 block text-xs text-ink-soft">{t("minAge", { n: terms.min_driver_age })}</span>
              </label>
              <label className="block">
                <span className="label">{t("licenceYears")}</span>
                <input className="field" inputMode="numeric" min={0} max={90} type="number" value={licence} onChange={(e) => setLicence(e.target.value)} required />
                <span className="mt-1 block text-xs text-ink-soft">{t("minLicence", { n: terms.min_license_years })}</span>
              </label>
            </div>
          )}

          {terms.extras.length > 0 && (
            <fieldset>
              <legend className="label">{t("extras")}</legend>
              <div className="space-y-1.5">
                {terms.extras.map((x) => (
                  <label key={x.key} className="flex items-center gap-2.5 text-sm">
                    <input type="checkbox" className="h-4 w-4 accent-[var(--color-cobalt)]" checked={extras.includes(x.key)}
                           onChange={(e) => setExtras((cur) => e.target.checked ? [...cur, x.key] : cur.filter((k) => k !== x.key))} />
                    <span className="me-auto">{x.name}</span>
                    <span className="tabular text-ink-soft">{money(x.price)}{x.per === "day" ? ` ${t("perDay")}` : ""}</span>
                  </label>
                ))}
              </div>
            </fieldset>
          )}

          {terms.payment_methods.length > 0 && (
            <div role="radiogroup" aria-label={t("payWith")} className="grid grid-cols-2 gap-2">
              {terms.payment_methods.map((m) => {
                const off = m === "card" && !data.payment?.card;
                return (
                  <button key={m} type="button" role="radio" aria-checked={pay === m} disabled={off} onClick={() => setPay(m)}
                          className={`chip justify-center ${pay === m ? "chip-on" : ""} ${off ? "opacity-40" : ""}`}>
                    {m === "card" ? <CreditCard size={15} /> : <Wallet size={15} />} {t(`pay.${m}`)}
                  </button>
                );
              })}
            </div>
          )}
          {pay === "card" && data.payment?.card_test && <p className="text-xs text-ink-soft">{t("cardTest")}</p>}

          <label className="block">
            <span className="label">{t("note")}</span>
            <textarea className="field" rows={2} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} dir="auto" />
          </label>

          {quote && <QuoteTable quote={quote} money={money} />}
          {error && <p className="text-sm text-danger" role="alert">{error}</p>}
          <button type="submit" className="btn-book w-full" disabled={busy || !quote || quote.available === false}>
            {busy ? <Loader2 size={18} className="animate-spin" /> : <CalendarClock size={18} />}
            {terms.instant_book ? t("bookNow") : t("sendRequest")}
          </button>
          <p className="flex items-start gap-1.5 text-xs text-ink-soft">
            <ShieldCheck size={14} className="mt-0.5 shrink-0" />
            {terms.instant_book ? t("instantHint") : t("requestHint", { hours: terms.respond_hours })}
          </p>
        </form>
      )}
    </div>
  );
}

export function QuoteTable({ quote, money }: { quote: CarRentalQuote; money: (v: number) => string }) {
  const t = useTranslations("carRental");
  const rows: [string, number][] = [[t("q.base", { days: quote.days, daily: money(quote.daily) }), quote.base]];
  if (quote.discount) rows.push([t("q.discount", { pct: quote.discount_pct }), -quote.discount]);
  if (quote.driver) rows.push([t("q.driver"), quote.driver]);
  if (quote.delivery) rows.push([t("q.delivery"), quote.delivery]);
  if (quote.one_way > 0) rows.push([t("q.oneWay"), quote.one_way]);
  if ((quote.points ?? 0) > 0) rows.push([t("q.points"), quote.points!]);
  for (const x of quote.extras) rows.push([x.name, x.amount]);
  return (
    <dl className="space-y-1 rounded-[var(--radius-control)] bg-canvas p-3 text-sm">
      {rows.map(([k, v]) => (
        <div key={k} className="flex justify-between gap-3"><dt className="text-ink-soft">{k}</dt><dd className="tabular">{money(v)}</dd></div>
      ))}
      <div className="flex justify-between gap-3 border-t border-line pt-1.5 font-bold"><dt>{t("q.total")}</dt><dd className="tabular">{money(quote.total)}</dd></div>
      {quote.deposit > 0 && <p className="text-xs text-ink-soft">{t("q.deposit", { amount: money(quote.deposit) })}</p>}
      {quote.km_included != null && <p className="text-xs text-ink-soft">{t("q.km", { km: quote.km_included })}</p>}
    </dl>
  );
}

function RentedUntil({ until }: { until: string }) {
  const t = useTranslations("carRental");
  const locale = useLocale();
  const when = new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(until));
  return <p className="rounded-[var(--radius-control)] bg-signal-tint px-3 py-2 text-sm font-semibold">{t("rentedUntil", { when })}</p>;
}

function Mine({ item }: { item: CarRental }) {
  const t = useTranslations("carRental");
  return (
    <div className="rounded-[var(--radius-card)] border border-line p-4 text-sm">
      <p className="inline-flex items-center gap-2 font-semibold"><KeyRound size={18} className="text-cobalt" /> {t(`status.${item.status}`)}</p>
      <Link href={`/account/car-rentals?id=${item.id}`} className="mt-3 inline-block font-semibold text-cobalt hover:underline">{t("openRental")}</Link>
    </div>
  );
}
