"use client";

import { useQuery } from "@tanstack/react-query";
import {
  BedDouble, CalendarDays, Check, Clock, Coffee, Info, KeyRound, Loader2, Maximize2, Settings2, ShieldCheck, Star, Users, Wallet, Zap,
} from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { Guests } from "@/app/[locale]/stays/StaySearchBar";
import { GoBadge } from "@/components/GoBadge";
import { Link, usePathname, useRouter } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import {
  addDays, fmtAt, fmtDay, fmtTime, type GuestRoom, MAX_NIGHTS, nightsBetween, type Offer, type PropertyPage, readStay, scoreWord, type StayAsk,
  stayParams, todayIn,
} from "@/lib/stays";

const REASONS = new Set([
  "sold_out", "adult_per_room", "no_children", "too_many_adults", "too_many_children", "min_nights", "max_nights",
  "closed_to_arrival", "closed", "bad_guests", "too_soon", "too_far", "too_long", "bad_dates",
]);

/** The stay asked in the address, read the same way on the server and in the browser. */
function useStay(tz: string): StayAsk {
  const params = useSearchParams();
  return useMemo(() => readStay(Object.fromEntries(params.entries()), todayIn(tz)), [params, tz]);
}

/** The property for the stay asked: each room priced for those nights, or why it can't be booked. */
function usePriced(page: PropertyPage, stay: StayAsk) {
  return useQuery({
    queryKey: ["stay-page", page.listing_id, stay.check_in, stay.check_out, stay.adults, stay.children, stay.rooms],
    queryFn: () => api<PropertyPage>(`/v1/stays/${page.listing_id}`, { query: { ...stay } }),
    staleTime: 30_000,
    retry: false,
  });
}

function errorText(t: ReturnType<typeof useTranslations>, err: unknown, limit?: number | null): string {
  const c = err instanceof ApiError ? err.problem.code : typeof err === "string" ? err : null;
  return c && REASONS.has(c) ? t(`errors.${c}`, { n: limit ?? 0 }) : t("errors.failed");
}

/**
 * The booking card beside a place's photos: the dates and guests (the rooms below follow them), the cheapest price
 * for that stay, the guest score and the terms at a glance. The owner sees the way to their rooms, prices and
 * bookings instead.
 */
export function StayBox({ page, isOwner }: { page: PropertyPage; isOwner: boolean }) {
  const t = useTranslations("stays");
  const locale = useLocale();
  const stay = useStay(page.timezone);
  const priced = usePriced(page, stay);
  const money = (a: number | null | undefined) => (a == null ? null : formatMoney({ amount: a, currency: page.currency }, locale));
  const offers = (priced.data?.rooms ?? []).flatMap((r) => r.offers ?? []);
  const best = offers.reduce<Offer | null>((b, o) => (b == null || o.total < b.total ? o : b), null);
  const from = Math.min(...page.rooms.map((r) => r.from_price ?? r.base_price));
  const p = page.policies;
  const score = page.reviews?.score ?? null;

  if (isOwner) {
    return (
      <div className="grid gap-2">
        <Link href={`/account/listings/${page.listing_id}/stay`} className="btn-book w-full"><Settings2 size={18} /> {t("owner.manage")}</Link>
        <Link href="/account/stays?tab=host" className="btn w-full border border-line-strong"><KeyRound size={18} /> {t("owner.bookings")}</Link>
      </div>
    );
  }
  return (
    <div className="space-y-4 rounded-2xl bg-book-tint/60 p-4 ring-1 ring-book/25">
      <p className="flex items-center gap-2 text-xs font-semibold text-book"><GoBadge /> {t("bookedOnGo")}</p>
      <div className="flex items-start gap-3">
        <div className="me-auto min-w-0">
          {priced.isLoading ? <div className="skeleton h-8 w-32" /> : best ? (
            <>
              <p className="text-2xl font-bold tabular leading-tight">{money(best.total)}</p>
              <p className="text-xs text-ink-soft">{t("nightsFor", { n: stay.nights, who: t("adults", { n: stay.adults }) })}</p>
            </>
          ) : (
            <>
              <p className="text-sm text-ink-soft">{t("from")}</p>
              <p className="text-2xl font-bold tabular leading-tight">{money(from)} <span className="text-sm font-medium text-ink-soft">{t("perNight")}</span></p>
            </>
          )}
        </div>
        {score != null && (
          <div className="flex items-center gap-2 text-end">
            <div><p className="text-sm font-bold leading-tight">{t(`score.${scoreWord(score)}`)}</p>
              <p className="text-xs text-ink-soft">{t("reviewsN", { n: page.reviews?.count ?? 0 })}</p></div>
            <span className="grid h-9 min-w-9 place-items-center rounded-lg rounded-es-none bg-book px-1.5 text-sm font-bold text-on-book tabular">
              {score.toLocaleString(locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 })}
            </span>
          </div>
        )}
      </div>
      <StayPicker page={page} stay={stay} />
      {!priced.isLoading && !best && priced.data && <p className="text-sm font-semibold text-danger">{t("noRoomsForStay")}</p>}
      {priced.isError && <p className="text-sm text-danger" role="alert">{errorText(t, priced.error)}</p>}
      <a href="#rooms" className="btn-book h-11 w-full justify-center">{t("seeRooms")}</a>
      <ul className="space-y-1.5 text-sm">
        <li className="flex items-center gap-2"><Clock size={15} className="text-book" aria-hidden />
          {t("checkInOut", { in: fmtTime(p.check_in_from, locale) ?? "—", out: fmtTime(p.check_out_until, locale) ?? "—" })}</li>
        <li className="flex items-center gap-2"><ShieldCheck size={15} className="text-book" aria-hidden /> {t(`cancellation.${p.cancellation}`)}</li>
        <li className="flex items-center gap-2">{p.instant_book ? <Zap size={15} className="text-book" aria-hidden /> : <Info size={15} className="text-book" aria-hidden />}
          {p.instant_book ? t("instantConfirm") : t("onRequest", { h: p.respond_hours })}</li>
        {p.payment_methods.includes("cash") && <li className="flex items-center gap-2"><Wallet size={15} className="text-book" aria-hidden /> {t("payAtProperty")}</li>}
      </ul>
    </div>
  );
}

/** Dates and guests that rewrite the address, so the booking card and the rooms below always agree. */
function StayPicker({ page, stay, row = false }: { page: PropertyPage; stay: StayAsk; row?: boolean }) {
  const t = useTranslations("stays");
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const today = todayIn(page.timezone);
  const [error, setError] = useState<string | null>(null);
  function set(patch: Partial<StayAsk>) {
    const next = { ...stay, ...patch };
    if (patch.check_in && next.check_out <= next.check_in) next.check_out = addDays(next.check_in, Math.max(1, stay.nights));
    if (next.check_out <= next.check_in || nightsBetween(next.check_in, next.check_out) > MAX_NIGHTS) {
      setError(t("errors.bad_dates"));
      return;
    }
    setError(null);
    const rest = Object.fromEntries([...params.entries()].filter(([k]) => !["check_in", "check_out", "adults", "children", "rooms"].includes(k)));
    router.replace({ pathname, query: { ...rest, ...stayParams(next) } }, { scroll: false });
  }
  return (
    <div className={row ? "grid gap-2 sm:grid-cols-[1fr_1fr_1.3fr]" : "grid grid-cols-2 gap-2"}>
      <label className="block">
        <span className="label">{t("search.checkIn")}</span>
        <input type="date" className="field h-11 tabular" min={today} value={stay.check_in} onChange={(e) => e.target.value && set({ check_in: e.target.value })} />
      </label>
      <label className="block">
        <span className="label">{t("search.checkOut")}</span>
        <input type="date" className="field h-11 tabular" min={addDays(stay.check_in, 1)} value={stay.check_out} onChange={(e) => e.target.value && set({ check_out: e.target.value })} />
      </label>
      <div className={row ? "" : "col-span-2"}>
        <span className="label">{t("search.who")}</span>
        <Guests inline adults={stay.adults} kids={stay.children} rooms={stay.rooms}
                setAdults={(n) => set({ adults: n, rooms: Math.min(stay.rooms, n) })} setKids={(n) => set({ children: n })}
                setRooms={(n) => set({ rooms: n, adults: Math.max(stay.adults, n) })} />
      </div>
      {error && <p role="alert" className={`text-sm text-danger ${row ? "sm:col-span-3" : "col-span-2"}`}>{error}</p>}
    </div>
  );
}

/**
 * The rooms of a place for the stay asked, the way booking sites lay them out: each room with its beds, size, guests
 * and facilities, then each rate the owner offers (the standard one with its cancellation terms, a cheaper
 * non-refundable one), the price of the whole stay, and Reserve, which opens the checkout with everything filled in.
 */
export function StayRooms({ page, isOwner }: { page: PropertyPage; isOwner: boolean }) {
  const t = useTranslations("stays");
  const locale = useLocale();
  const stay = useStay(page.timezone);
  const priced = usePriced(page, stay);
  const rooms: GuestRoom[] = priced.data?.rooms ?? page.rooms;
  const anyOffer = rooms.some((r) => (r.offers ?? []).length > 0);

  return (
    <section id="rooms" aria-labelledby="rooms-h" className="scroll-mt-24 space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <div className="me-auto">
          <h2 id="rooms-h" className="text-2xl font-bold">{t("rooms.title")}</h2>
          <p className="text-sm text-ink-soft tabular">
            {fmtDay(stay.check_in, locale)} – {fmtDay(stay.check_out, locale)} · {t("nights", { n: stay.nights })}
          </p>
        </div>
        {priced.isFetching && <Loader2 size={18} className="animate-spin text-book" aria-label={t("loading")} />}
      </div>
      <div className="panel p-4"><StayPicker page={page} stay={stay} row /></div>
      {priced.isError && <p className="panel p-4 text-sm text-danger" role="alert">{errorText(t, priced.error)}</p>}
      {priced.data && !anyOffer && !priced.isFetching && (
        <p className="rounded-xl bg-signal-tint p-4 text-sm">{t("noRoomsForStay")} {t("noRoomsHint")}</p>
      )}
      <ul className="space-y-4">
        {rooms.map((r) => <RoomCard key={r.id} room={r} page={page} stay={stay} loading={priced.isLoading} isOwner={isOwner} />)}
      </ul>
    </section>
  );
}

function RoomCard({ room, page, stay, loading, isOwner }: { room: GuestRoom; page: PropertyPage; stay: StayAsk; loading: boolean; isOwner: boolean }) {
  const t = useTranslations("stays");
  const locale = useLocale();
  const money = (a: number | null | undefined) => (a == null ? null : formatMoney({ amount: a, currency: page.currency }, locale));
  const beds = room.beds.map((b) => t("bedN", { n: b.count, bed: t(`bed.${b.type}`) })).join(" · ");
  const photo = room.photos[0];
  const who = [t("adults", { n: stay.adults }), stay.children ? t("children", { n: stay.children }) : null].filter(Boolean).join(", ");
  return (
    <li className="card overflow-hidden">
      <div className="grid gap-0 md:grid-cols-[minmax(0,1fr)_minmax(0,1.35fr)]">
        <div className="space-y-3 p-5">
          {photo && (
            // eslint-disable-next-line @next/next/no-img-element -- media worker variant
            <img src={photo} alt="" loading="lazy" className="aspect-[16/10] w-full rounded-xl object-cover" />
          )}
          <div>
            <h3 className="text-lg font-bold leading-snug" dir="auto">{room.name}</h3>
            <p className="text-sm text-ink-soft">{t(`kind.${room.kind}`)}</p>
          </div>
          <ul className="flex flex-wrap gap-x-4 gap-y-1.5 text-sm text-ink-soft">
            {beds && <li className="inline-flex items-center gap-1.5"><BedDouble size={15} aria-hidden /> {beds}</li>}
            <li className="inline-flex items-center gap-1.5"><Users size={15} aria-hidden /> {t("sleeps", { n: room.max_adults + room.max_children })}</li>
            {room.size_m2 && <li className="inline-flex items-center gap-1.5 tabular"><Maximize2 size={15} aria-hidden /> {room.size_m2} m²</li>}
          </ul>
          {room.amenities.length > 0 && (
            <ul className="flex flex-wrap gap-1.5">
              {room.amenities.slice(0, 10).map((a) => <li key={a} className="chip h-7 cursor-default text-xs"><Check size={12} aria-hidden /> {t(`roomAmenity.${a}`)}</li>)}
            </ul>
          )}
          {room.description && <p className="line-clamp-4 text-sm leading-relaxed text-ink-soft" dir="auto">{room.description}</p>}
        </div>

        <div className="border-t border-line md:border-s md:border-t-0">
          {loading ? <div className="space-y-3 p-5"><div className="skeleton h-16" /><div className="skeleton h-16" /></div> : (room.offers ?? []).length === 0 ? (
            <div className="flex h-full flex-col justify-center gap-2 p-5">
              <p className="font-semibold text-danger">{room.reason ? errorText(t, room.reason, room.limit) : t("errors.sold_out")}</p>
              {room.from_price != null && <p className="text-sm text-ink-soft">{t("from")} {money(room.from_price)} {t("perNight")}</p>}
            </div>
          ) : (
            <ul className="divide-y divide-line">
              {(room.offers ?? []).map((o) => {
                const href = { pathname: "/stays/checkout", query: { listing: page.listing_id, code: page.code, room: room.id, plan: o.rate_plan, ...stayParams(stay) } };
                const saving = o.rate_plan === "non_refundable" && room.nonref_discount_pct ? room.nonref_discount_pct : null;
                return (
                  <li key={o.rate_plan} className="grid gap-3 p-5 sm:grid-cols-[1fr_auto] sm:items-end">
                    <div className="space-y-1.5 text-sm">
                      <p className="font-semibold">{t(`plan.${o.rate_plan}`)}
                        {saving && <span className="ms-2 rounded-full bg-trust-tint px-2 py-0.5 text-xs font-bold text-trust">{t("save", { n: saving })}</span>}
                      </p>
                      {o.free_until ? (
                        <p className="flex items-center gap-1.5 font-medium text-trust"><Check size={15} aria-hidden />
                          {t("freeCancelUntil", { day: fmtAt(o.free_until, locale, page.timezone, { day: "numeric", month: "short" }) })}</p>
                      ) : <p className="text-ink-soft">{o.rate_plan === "non_refundable" ? t("noRefund") : t(`cancellation.${page.policies.cancellation}`)}</p>}
                      {o.breakfast_included ? <p className="flex items-center gap-1.5 font-medium text-trust"><Coffee size={15} aria-hidden /> {t("breakfastIncluded")}</p>
                        : room.breakfast === "optional" ? <p className="flex items-center gap-1.5 text-ink-soft"><Coffee size={15} aria-hidden /> {t("breakfastExtra", { amount: money(room.breakfast_price) ?? "" })}</p> : null}
                      {room.available != null && room.available <= 3 && <p className="font-semibold text-danger">{t("roomsLeft", { n: room.available })}</p>}
                    </div>
                    <div className="space-y-2 sm:text-end">
                      <div>
                        <p className="text-xs text-ink-soft">{t("nightsFor", { n: stay.nights, who })}</p>
                        <p className="text-xl font-bold tabular leading-tight">{money(o.total)}</p>
                        {o.quote.discount > 0 && <p className="text-xs font-semibold text-trust">{t(`discount.${o.quote.discount_kind ?? "weekly"}`, { n: o.quote.discount_pct })}</p>}
                        {o.city_tax ? <p className="text-xs text-ink-soft">{t("plusCityTax", { amount: money(o.city_tax) ?? "" })}</p> : null}
                      </div>
                      {isOwner ? <span className="text-xs text-ink-soft">{t("owner.preview")}</span>
                        : <Link href={href} className="btn-book h-10 w-full justify-center px-5 sm:w-auto">{t("reserve")}</Link>}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </div>
    </li>
  );
}

/**
 * What a guest should know before booking: arrival and departure, cancellation, children and pets, smoking and
 * parties, quiet hours, the deposit and the city tax, languages spoken, facilities, and the owner's own rules.
 */
export function StayPolicies({ page }: { page: PropertyPage }) {
  const t = useTranslations("stays");
  const locale = useLocale();
  const p = page.policies;
  const money = (a: number | null) => (a == null ? null : formatMoney({ amount: a, currency: page.currency }, locale));
  const langs = p.languages.map((l) => { try { return new Intl.DisplayNames([locale], { type: "language" }).of(l) ?? l; } catch { return l; } });
  const rows: [string, string][] = [
    [t("policy.checkIn"), p.check_in_until ? t("policy.between", { a: fmtTime(p.check_in_from, locale) ?? "", b: fmtTime(p.check_in_until, locale) ?? "" }) : t("policy.from", { a: fmtTime(p.check_in_from, locale) ?? "—" })],
    [t("policy.checkOut"), t("policy.until", { a: fmtTime(p.check_out_until, locale) ?? "—" })],
    [t("policy.cancellation"), t(`cancellationLong.${p.cancellation}`)],
    [t("policy.children"), p.children_allowed ? t("policy.childrenYes") : t("policy.childrenNo")],
    [t("policy.age"), t("policy.ageN", { n: p.min_checkin_age })],
    [t("policy.pets"), p.pets === "yes" ? (p.pet_fee ? t("policy.petsFee", { amount: money(p.pet_fee) ?? "" }) : t("policy.petsYes")) : p.pets === "on_request" ? t("policy.petsAsk") : t("policy.petsNo")],
    [t("policy.smoking"), p.smoking ? t("policy.allowed") : t("policy.notAllowed")],
    [t("policy.parties"), p.parties ? t("policy.allowed") : t("policy.notAllowed")],
  ];
  if (p.quiet_from && p.quiet_until) rows.push([t("policy.quiet"), `${fmtTime(p.quiet_from, locale)} – ${fmtTime(p.quiet_until, locale)}`]);
  if (p.deposit_amount) rows.push([t("policy.deposit"), t("policy.depositText", { amount: money(p.deposit_amount) ?? "" })]);
  if (p.city_tax) rows.push([t("policy.cityTax"), t(`policy.cityTaxBasis.${p.city_tax_basis}`, { amount: money(p.city_tax) ?? "" })]);
  if (p.cleaning_fee) rows.push([t("policy.cleaning"), money(p.cleaning_fee) ?? ""]);
  if (p.weekly_discount_pct || p.monthly_discount_pct) {
    rows.push([t("policy.longStays"), [p.weekly_discount_pct ? t("discount.weekly", { n: p.weekly_discount_pct }) : null, p.monthly_discount_pct ? t("discount.monthly", { n: p.monthly_discount_pct }) : null].filter(Boolean).join(" · ")]);
  }
  if (langs.length) rows.push([t("policy.languages"), langs.join(", ")]);

  return (
    <section aria-labelledby="stay-policies" className="space-y-6">
      {p.amenities.length > 0 && (
        <div>
          <h2 className="mb-3 text-2xl font-bold">{t("facilities")}</h2>
          <ul className="grid grid-cols-1 gap-x-6 gap-y-2.5 sm:grid-cols-2 lg:grid-cols-3">
            {p.amenities.map((a) => <li key={a} className="flex items-center gap-2 text-[15px]"><Check size={17} className="shrink-0 text-trust" aria-hidden /> {t(`amenity.${a}`)}</li>)}
          </ul>
        </div>
      )}
      <div>
        <h2 id="stay-policies" className="mb-3 text-2xl font-bold">{t("policy.title")}</h2>
        <dl className="overflow-hidden rounded-[var(--radius-card)] ring-1 ring-line">
          {rows.map(([k, v]) => (
            <div key={k} className="grid gap-1 border-b border-line px-4 py-3 last:border-b-0 sm:grid-cols-[200px_1fr] sm:gap-4">
              <dt className="font-semibold">{k}</dt><dd className="text-ink-soft">{v}</dd>
            </div>
          ))}
        </dl>
        {p.rules && <p className="mt-4 whitespace-pre-line rounded-xl bg-canvas p-4 text-sm leading-relaxed" dir="auto">{p.rules}</p>}
        {p.stars ? (
          <p className="mt-3 inline-flex items-center gap-1 text-sm text-ink-soft">
            {Array.from({ length: p.stars }, (_, i) => <Star key={i} size={13} className="fill-signal text-signal" aria-hidden />)} {t("starsN", { n: p.stars })}
          </p>
        ) : null}
      </div>
      {page.reviews && page.reviews.count > 0 && Object.keys(page.reviews.scores).length > 0 && (
        <div>
          <h2 className="mb-3 text-2xl font-bold">{t("guestScores")}</h2>
          <ul className="grid gap-x-8 gap-y-3 sm:grid-cols-2">
            {Object.entries(page.reviews.scores).map(([k, v]) => (
              <li key={k}>
                <div className="flex justify-between text-sm"><span>{t(`reviewScore.${k}`)}</span><span className="font-bold tabular">{v.toLocaleString(locale, { maximumFractionDigits: 1 })}</span></div>
                <div className="mt-1 h-2 overflow-hidden rounded-full bg-line"><div className="h-full rounded-full bg-book" style={{ width: `${Math.min(100, v * 10)}%` }} /></div>
              </li>
            ))}
          </ul>
        </div>
      )}
      <p className="flex items-center gap-2 text-xs text-ink-soft"><CalendarDays size={14} aria-hidden /> {t("datesLocal")}</p>
    </section>
  );
}
