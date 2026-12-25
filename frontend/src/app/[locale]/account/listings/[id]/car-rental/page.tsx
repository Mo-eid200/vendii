"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CalendarOff, Car, Link2, Loader2, MapPin, Plus, Trash2 } from "lucide-react";
import { useParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { CalendarFeed } from "@/components/go/CalendarFeed";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { type Cancellation, type DriverMode, type FuelPolicy, type OwnerTerms, type PayMethod, type PointKind, toLocalInput } from "@/lib/carRental";
import { formatMoney, fromMinor, toMinor } from "@/lib/format";

type Point = { name: string; address: string; pickup: boolean; dropoff: boolean; kind: PointKind; fee: string };
const POINT_KINDS: PointKind[] = ["office", "airport", "station", "port", "hotel", "other"];
type Extra = { key: string; name: string; price: string; per: "day" | "trip" };

const ERRORS = new Set(["max_below_min", "driver_price_required", "duplicate_extra", "no_pickup_point", "fleet_in_use",
  "bad_location", "not_for_rent", "bad_period", "bad_unit", "block_overlaps_booking"]);

/**
 * How a car is rented: how many identical cars the listing stands for, instant or on request, card and/or cash,
 * the driver option, pick-up and drop-off points, delivery and one-way fees, discounts, limits, deposit, extras,
 * the cancellation policy, and dates a car is off the road.
 */
export default function CarRentalSettings() {
  const { id } = useParams<{ id: string }>();
  const t = useTranslations("carRental.settings");
  const q = useQuery({ queryKey: ["car-rental-terms", id], queryFn: () => api<OwnerTerms>(`/v1/listings/${id}/car-rental/terms`), retry: false });
  if (q.isLoading) return <div className="space-y-3"><div className="skeleton h-16" /><div className="skeleton h-96" /></div>;
  if (!q.data) return <p className="panel p-6 text-ink-soft">{t("notFound")}</p>;
  return (
    <div className="space-y-6">
      <Link href="/account/listings" className="inline-flex items-center gap-1.5 text-sm text-ink-soft hover:text-ink">
        <ArrowLeft size={15} className="rtl:rotate-180" /> {t("back")}
      </Link>
      <div className="flex items-start gap-3">
        <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-cobalt text-on-cobalt"><Car size={22} /></span>
        <div><h1 className="text-[28px] font-bold leading-tight">{t("title")}</h1><p className="text-ink-soft">{t("subtitle")}</p></div>
      </div>
      <TermsForm listingId={id} initial={q.data} />
      <Blocks listingId={id} terms={q.data} />
      <Feed listingId={id} terms={q.data} />
    </div>
  );
}

function TermsForm({ listingId, initial }: { listingId: string; initial: OwnerTerms }) {
  const t = useTranslations("carRental.settings");
  const tr = useTranslations("carRental");
  const locale = useLocale();
  const qc = useQueryClient();
  const cur = initial.price.currency;
  const m = (v: number | null) => (v == null ? "" : fromMinor(v, cur));
  const [f, setF] = useState(() => ({
    enabled: initial.enabled, fleet_size: String(initial.fleet_size), instant_book: initial.instant_book,
    payment_methods: initial.payment_methods as PayMethod[], driver_mode: initial.driver_mode as DriverMode,
    driver_price_day: m(initial.driver_price_day), delivery_fee: m(initial.delivery_fee), one_way_fee: m(initial.one_way_fee),
    weekly_discount_pct: String(initial.weekly_discount_pct), monthly_discount_pct: String(initial.monthly_discount_pct),
    min_days: String(initial.min_days), max_days: initial.max_days ? String(initial.max_days) : "",
    min_driver_age: String(initial.min_driver_age), min_license_years: String(initial.min_license_years),
    km_per_day: initial.km_per_day ? String(initial.km_per_day) : "", extra_km_fee: m(initial.extra_km_fee),
    fuel_policy: initial.fuel_policy as FuelPolicy, deposit_amount: m(initial.deposit_amount),
    cancellation: initial.cancellation as Cancellation, late_fee_hour: m(initial.late_fee_hour),
    notice_hours: String(initial.notice_hours), respond_hours: String(initial.respond_hours), rules: initial.rules ?? "",
  }));
  const [points, setPoints] = useState<Point[]>(() => initial.points.map((p) => ({
    name: p.name, address: p.address ?? "", pickup: p.pickup, dropoff: p.dropoff, kind: p.kind ?? "office", fee: m(p.fee ?? null),
  })));
  const [extras, setExtras] = useState<Extra[]>(() => initial.extras.map((x) => ({ key: x.key, name: x.name, price: fromMinor(x.price, cur), per: x.per })));
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => setSaved(false), [f, points, extras]);
  const set = <K extends keyof typeof f>(k: K, v: (typeof f)[K]) => setF((x) => ({ ...x, [k]: v }));
  const money = (s: string) => (s.trim() === "" ? null : toMinor(s, cur));
  const int = (s: string) => (s.trim() === "" ? null : Number(s));

  async function save() {
    setBusy(true);
    setError(null);
    try {
      await api(`/v1/listings/${listingId}/car-rental/terms`, {
        method: "PUT",
        body: {
          enabled: f.enabled, fleet_size: int(f.fleet_size) ?? 1, instant_book: f.instant_book, payment_methods: f.payment_methods,
          driver_mode: f.driver_mode, driver_price_day: money(f.driver_price_day), delivery_fee: money(f.delivery_fee),
          one_way_fee: money(f.one_way_fee), weekly_discount_pct: int(f.weekly_discount_pct) ?? 0,
          monthly_discount_pct: int(f.monthly_discount_pct) ?? 0, min_days: int(f.min_days) ?? 1, max_days: int(f.max_days),
          min_driver_age: int(f.min_driver_age) ?? 21, min_license_years: int(f.min_license_years) ?? 0,
          km_per_day: int(f.km_per_day), extra_km_fee: money(f.extra_km_fee), fuel_policy: f.fuel_policy,
          deposit_amount: money(f.deposit_amount), cancellation: f.cancellation, late_fee_hour: money(f.late_fee_hour),
          notice_hours: int(f.notice_hours) ?? 12, respond_hours: int(f.respond_hours) ?? 12, rules: f.rules || null,
          points: points.filter((p) => p.name.trim()).map((p) => ({
            name: p.name.trim(), address: p.address.trim() || null, pickup: p.pickup, dropoff: p.dropoff, kind: p.kind, fee: money(p.fee),
          })),
          extras: extras.filter((x) => x.name.trim()).map((x, i) => ({
            key: x.key || x.name.toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "") || `extra_${i + 1}`,
            name: x.name.trim(), price: toMinor(x.price || "0", cur) ?? 0, per: x.per })),
        },
      });
      await qc.invalidateQueries({ queryKey: ["car-rental-terms", listingId] });
      setSaved(true);
    } catch (err) {
      const c = err instanceof ApiError ? err.problem.code : null;
      setError(c && ERRORS.has(c) ? t(`errors.${c}`) : err instanceof ApiError ? err.problem.title : t("errors.failed"));
    } finally {
      setBusy(false);
    }
  }

  const num = (k: keyof typeof f, label: string, hint?: string, unit?: string) => (
    <label className="block">
      <span className="label">{label}{unit ? ` (${unit})` : ""}</span>
      <input className="field" inputMode="decimal" value={f[k] as string} onChange={(e) => set(k, e.target.value as never)} />
      {hint && <span className="mt-1 block text-xs text-ink-soft">{hint}</span>}
    </label>
  );
  const daily = initial.price.amount != null ? formatMoney({ amount: initial.price.amount, currency: cur }, locale) : null;

  return (
    <section className="panel space-y-6 p-5 sm:p-6">
      <label className="flex items-start gap-3">
        <input type="checkbox" className="mt-1 h-4 w-4 accent-[var(--color-cobalt)]" checked={f.enabled} onChange={(e) => set("enabled", e.target.checked)} />
        <span><span className="font-semibold">{t("enabled")}</span><span className="block text-sm text-ink-soft">{t("enabledHint", { price: daily ?? "—" })}</span></span>
      </label>

      <div className="grid gap-4 sm:grid-cols-3">
        {num("fleet_size", t("fleetSize"), t("fleetSizeHint"))}
        <label className="block"><span className="label">{t("booking")}</span>
          <select className="field" value={f.instant_book ? "instant" : "request"} onChange={(e) => set("instant_book", e.target.value === "instant")}>
            <option value="instant">{tr("instant")}</option><option value="request">{tr("onRequest")}</option>
          </select></label>
        <fieldset><legend className="label">{t("payment")}</legend>
          <div className="flex gap-2">
            {(["cash", "card"] as const).map((pm) => (
              <label key={pm} className="chip h-10 cursor-pointer">
                <input type="checkbox" className="h-4 w-4" checked={f.payment_methods.includes(pm)}
                       onChange={(e) => set("payment_methods", e.target.checked ? [...f.payment_methods, pm] : f.payment_methods.filter((x) => x !== pm))} />
                {tr(`pay.${pm}`)}
              </label>
            ))}
          </div>
          <span className="mt-1 block text-xs text-ink-soft">{t("cardHint")}</span>
        </fieldset>
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        <label className="block"><span className="label">{t("driver")}</span>
          <select className="field" value={f.driver_mode} onChange={(e) => set("driver_mode", e.target.value as DriverMode)}>
            {(["none", "optional", "required"] as const).map((d) => <option key={d} value={d}>{tr(`driverMode.${d}`)}</option>)}
          </select></label>
        {f.driver_mode !== "none" && num("driver_price_day", t("driverPrice"), undefined, cur)}
        <label className="block"><span className="label">{t("cancellation")}</span>
          <select className="field" value={f.cancellation} onChange={(e) => set("cancellation", e.target.value as Cancellation)}>
            {(["flexible", "moderate", "strict"] as const).map((c) => <option key={c} value={c}>{tr(`cancellation.${c}`)}</option>)}
          </select>
          <span className="mt-1 block text-xs text-ink-soft">{t(`cancellationHint.${f.cancellation}`)}</span></label>
      </div>

      <div>
        <div className="mb-2 flex items-center gap-2">
          <h2 className="inline-flex items-center gap-1.5 font-semibold"><MapPin size={16} className="text-cobalt" /> {t("points")}</h2>
          <button type="button" className="chip ms-auto" disabled={points.length >= 20}
                  onClick={() => setPoints((p) => [...p, { name: "", address: "", pickup: true, dropoff: true, kind: "office", fee: "" }])}><Plus size={14} /> {t("addPoint")}</button>
        </div>
        {points.length === 0 && <p className="text-sm text-ink-soft">{t("pointsHint")}</p>}
        <ul className="space-y-2">
          {points.map((p, i) => (
            <li key={i} className="grid items-center gap-2 rounded-[var(--radius-control)] border border-line p-2 sm:grid-cols-[150px_1fr_1.3fr] lg:grid-cols-[150px_1fr_1.3fr_120px_auto_auto_auto]">
              <select className="field h-10" value={p.kind} aria-label={t("pointKind")}
                      onChange={(e) => setPoints((cur) => cur.map((x, j) => j === i ? { ...x, kind: e.target.value as PointKind } : x))}>
                {POINT_KINDS.map((k) => <option key={k} value={k}>{tr(`pointKind.${k}`)}</option>)}
              </select>
              <input className="field h-10" maxLength={120} placeholder={t("pointName")} value={p.name} dir="auto"
                     onChange={(e) => setPoints((cur) => cur.map((x, j) => j === i ? { ...x, name: e.target.value } : x))} />
              <input className="field h-10" maxLength={300} placeholder={t("pointAddress")} value={p.address} dir="auto"
                     onChange={(e) => setPoints((cur) => cur.map((x, j) => j === i ? { ...x, address: e.target.value } : x))} />
              <div className="relative">
                <input className="field h-10 pe-10 tabular" inputMode="decimal" placeholder={t("pointFee")} value={p.fee} aria-label={t("pointFee")}
                       onChange={(e) => setPoints((cur) => cur.map((x, j) => j === i ? { ...x, fee: e.target.value } : x))} />
                <span className="pointer-events-none absolute inset-y-0 end-3 flex items-center text-xs text-ink-soft">{cur}</span>
              </div>
              <label className="inline-flex items-center gap-1 text-sm"><input type="checkbox" checked={p.pickup}
                     onChange={(e) => setPoints((cur) => cur.map((x, j) => j === i ? { ...x, pickup: e.target.checked } : x))} /> {t("pickup")}</label>
              <label className="inline-flex items-center gap-1 text-sm"><input type="checkbox" checked={p.dropoff}
                     onChange={(e) => setPoints((cur) => cur.map((x, j) => j === i ? { ...x, dropoff: e.target.checked } : x))} /> {t("dropoff")}</label>
              <button type="button" className="btn-ghost h-9 w-9 p-0 text-danger" aria-label={t("remove")}
                      onClick={() => setPoints((cur) => cur.filter((_, j) => j !== i))}><Trash2 size={16} /></button>
            </li>
          ))}
        </ul>
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        {num("delivery_fee", t("deliveryFee"), t("deliveryHint"), cur)}
        {num("one_way_fee", t("oneWayFee"), t("oneWayHint"), cur)}
        {num("deposit_amount", t("deposit"), t("depositHint"), cur)}
        {num("weekly_discount_pct", t("weekly"), undefined, "%")}
        {num("monthly_discount_pct", t("monthly"), undefined, "%")}
        {num("late_fee_hour", t("lateFee"), t("lateFeeHint"), cur)}
        {num("km_per_day", t("kmPerDay"), t("kmHint"))}
        {num("extra_km_fee", t("extraKmFee"), undefined, cur)}
        <label className="block"><span className="label">{t("fuel")}</span>
          <select className="field" value={f.fuel_policy} onChange={(e) => set("fuel_policy", e.target.value as FuelPolicy)}>
            {(["full_to_full", "same_to_same", "prepaid"] as const).map((x) => <option key={x} value={x}>{tr(`fuelPolicy.${x}`)}</option>)}
          </select></label>
        {num("min_days", t("minDays"))}
        {num("max_days", t("maxDays"), t("maxDaysHint"))}
        {num("notice_hours", t("notice"), t("noticeHint"))}
        {num("min_driver_age", t("minAge"))}
        {num("min_license_years", t("minLicence"))}
        {num("respond_hours", t("respond"), t("respondHint"))}
      </div>

      <div>
        <div className="mb-2 flex items-center gap-2">
          <h2 className="font-semibold">{t("extras")}</h2>
          <button type="button" className="chip ms-auto" disabled={extras.length >= 12}
                  onClick={() => setExtras((x) => [...x, { key: "", name: "", price: "", per: "day" }])}><Plus size={14} /> {t("addExtra")}</button>
        </div>
        {extras.length === 0 && <p className="text-sm text-ink-soft">{t("extrasHint")}</p>}
        <ul className="space-y-2">
          {extras.map((x, i) => (
            <li key={i} className="grid items-center gap-2 sm:grid-cols-[1.5fr_1fr_auto_auto]">
              <input className="field h-10" maxLength={80} placeholder={t("extraName")} value={x.name} dir="auto"
                     onChange={(e) => setExtras((cur) => cur.map((y, j) => j === i ? { ...y, name: e.target.value } : y))} />
              <input className="field h-10" inputMode="decimal" placeholder={cur} value={x.price}
                     onChange={(e) => setExtras((cur) => cur.map((y, j) => j === i ? { ...y, price: e.target.value } : y))} />
              <select className="field h-10" value={x.per} onChange={(e) => setExtras((cur) => cur.map((y, j) => j === i ? { ...y, per: e.target.value as "day" | "trip" } : y))}>
                <option value="day">{tr("perDay")}</option><option value="trip">{t("perTrip")}</option>
              </select>
              <button type="button" className="btn-ghost h-9 w-9 p-0 text-danger" aria-label={t("remove")}
                      onClick={() => setExtras((cur) => cur.filter((_, j) => j !== i))}><Trash2 size={16} /></button>
            </li>
          ))}
        </ul>
      </div>

      <label className="block"><span className="label">{t("rules")}</span>
        <textarea className="field" rows={3} maxLength={2000} placeholder={t("rulesPlaceholder")} value={f.rules} onChange={(e) => set("rules", e.target.value)} dir="auto" /></label>

      {error && <p className="text-sm text-danger" role="alert">{error}</p>}
      <div className="flex items-center gap-3">
        <button type="button" className="btn-primary" disabled={busy || f.payment_methods.length === 0} onClick={() => void save()}>
          {busy && <Loader2 size={16} className="animate-spin" />} {t("save")}
        </button>
        {saved && <span className="text-sm text-trust" role="status">{t("saved")}</span>}
      </div>
    </section>
  );
}

function Blocks({ listingId, terms }: { listingId: string; terms: OwnerTerms }) {
  const t = useTranslations("carRental.settings");
  const locale = useLocale();
  const qc = useQueryClient();
  const [start, setStart] = useState(() => toLocalInput(new Date(Date.now() + 86_400_000)));
  const [end, setEnd] = useState(() => toLocalInput(new Date(Date.now() + 2 * 86_400_000)));
  const [unit, setUnit] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const fmt = (iso: string) => new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(iso));
  async function call(path: string, method: string, body?: unknown) {
    setError(null);
    try {
      await api(path, { method, body });
      await qc.invalidateQueries({ queryKey: ["car-rental-terms", listingId] });
    } catch (err) {
      const c = err instanceof ApiError ? err.problem.code : null;
      setError(c && ERRORS.has(c) ? t(`errors.${c}`) : err instanceof ApiError ? err.problem.title : t("errors.failed"));
    }
  }
  return (
    <section className="panel space-y-4 p-5 sm:p-6">
      <h2 className="inline-flex items-center gap-1.5 text-lg font-semibold"><CalendarOff size={18} className="text-cobalt" /> {t("blocks")}</h2>
      <p className="text-sm text-ink-soft">{t("blocksHint")}</p>
      <ul className="space-y-1.5">
        {terms.blocks.map((b) => (
          <li key={b.id} className="flex items-center gap-2 text-sm">
            <span className="tabular">{fmt(b.start)} → {fmt(b.end)}</span>
            <span className="text-ink-soft">{b.unit ? `#${b.unit}` : t("allCars")}{b.reason ? ` · ${b.reason}` : ""}</span>
            <button type="button" className="btn-ghost ms-auto h-8 w-8 p-0 text-danger" aria-label={t("remove")}
                    onClick={() => void call(`/v1/listings/${listingId}/car-rental/blocks/${b.id}`, "DELETE")}><Trash2 size={15} /></button>
          </li>
        ))}
      </ul>
      <div className="grid items-end gap-2 sm:grid-cols-[1fr_1fr_auto_1fr_auto]">
        <input type="datetime-local" className="field" value={start} onChange={(e) => setStart(e.target.value)} aria-label={t("from")} />
        <input type="datetime-local" className="field" value={end} onChange={(e) => setEnd(e.target.value)} aria-label={t("to")} />
        <select className="field" value={unit} onChange={(e) => setUnit(e.target.value)} aria-label={t("whichCar")}>
          <option value="">{t("allCars")}</option>
          {Array.from({ length: terms.fleet_size }, (_, i) => <option key={i} value={i + 1}>#{i + 1}</option>)}
        </select>
        <input className="field" maxLength={200} placeholder={t("reason")} value={reason} onChange={(e) => setReason(e.target.value)} dir="auto" />
        <button type="button" className="btn-primary"
                onClick={() => void call(`/v1/listings/${listingId}/car-rental/blocks`, "POST", {
                  start: new Date(start).toISOString(), end: new Date(end).toISOString(), unit: unit ? Number(unit) : null, reason: reason || null })}>
          {t("addBlock")}
        </button>
      </div>
      {error && <p className="text-sm text-danger" role="alert">{error}</p>}
    </section>
  );
}

/** A private calendar address for the car, for another rental site or the host's own calendar. */
function Feed({ listingId, terms }: { listingId: string; terms: OwnerTerms }) {
  const t = useTranslations("goCalendar");
  const qc = useQueryClient();
  async function rotate(off: boolean) {
    const out = await api<OwnerTerms>(`/v1/listings/${listingId}/car-rental/calendar`, { method: "POST", query: { off } });
    qc.setQueryData(["car-rental-terms", listingId], out);
  }
  return (
    <section className="panel space-y-4 p-5 sm:p-6">
      <h2 className="inline-flex items-center gap-1.5 text-lg font-semibold"><Link2 size={18} className="text-book" /> {t("title")}</h2>
      <p className="text-sm text-ink-soft">{t("hintCar")}</p>
      <CalendarFeed path="car-rentals" token={terms.ical_token} onRotate={rotate} />
      <p className="text-xs text-ink-soft">{t("private")}</p>
    </section>
  );
}
