import { BadgeCheck, CalendarCheck, CreditCard, Fuel, Gauge, MapPin, Navigation, Plane, Star, Truck, UserRound, Users, Wallet, Zap } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { Link } from "@/i18n/routing";
import { formatMoney, pick } from "@/lib/format";
import { mediaUrl } from "@/lib/media";
import type { ListingCard } from "@/lib/types";

export type RentalFacts = {
  days: number; total: number | null; daily: number | null; currency: string; instant: boolean; driver_mode: string;
  with_driver: boolean; payment_methods: string[]; fleet: number; cancellation: string; km_per_day: number | null;
  deposit: number | null; delivery: boolean; one_way: boolean; airport?: boolean; min_driver_age: number; rating: number | null;
  reviews: number; trips: number;
};
export type RentItem = ListingCard & { rental: RentalFacts };

const FUELS = new Set(["petrol", "diesel", "hybrid", "plugin_hybrid", "electric", "lpg"]);

/**
 * One car in the rental results, laid out the way renters compare cars: the photo, what it is (gearbox, seats, fuel,
 * year), the owner's terms that decide a booking (free cancellation, km, instant, how to pay), and the price of the
 * whole trip beside the price a day. "See dates" carries the times into the listing, where booking opens filled in.
 */
export function RentResult({ item, query, priority = false }: { item: RentItem; query: Record<string, string>; priority?: boolean }) {
  const t = useTranslations("carRental");
  const locale = useLocale();
  const r = item.rental;
  const a = item.attributes ?? {};
  const img = mediaUrl(item.cover?.url ?? item.cover?.key ?? item.images?.[0]?.key ?? null);
  const money = (amount: number | null) => (amount == null ? null : formatMoney({ amount, currency: r.currency }, locale));
  const seats = typeof a.seats === "number" ? a.seats : null;
  const year = typeof a.year === "number" ? a.year : null;
  const gearbox = a.transmission === "automatic" || a.transmission === "manual" ? (a.transmission as string) : null;
  const fuel = typeof a.fuel_type === "string" && FUELS.has(a.fuel_type) ? a.fuel_type : null;
  const place = pick(item.location?.name ?? null, locale);
  const href = { pathname: `/l/${item.code}`, query: { start: query.start, end: query.end, ...(r.with_driver ? { driver: "true" } : {}) } };
  const free = r.cancellation === "flexible";

  const spec = "inline-flex items-center gap-1.5 text-sm text-ink-soft";
  return (
    <article data-map-id={item.id}
             className="group card grid overflow-hidden transition hover:-translate-y-0.5 hover:shadow-lg sm:grid-cols-[minmax(0,280px)_1fr] xl:grid-cols-[minmax(0,300px)_1fr_220px]">
      <Link href={href} className="relative block aspect-[4/3] bg-canvas sm:aspect-auto sm:min-h-full" tabIndex={-1} aria-hidden>
        {img ? (
          // eslint-disable-next-line @next/next/no-img-element -- sized webp variants from the media worker
          <img src={img} alt="" loading={priority ? "eager" : "lazy"} decoding="async"
               className="absolute inset-0 size-full object-cover transition duration-500 group-hover:scale-[1.03]" />
        ) : <div className="absolute inset-0 grid place-items-center text-ink-faint"><Gauge size={40} /></div>}
        {r.instant && (
          <span className="absolute start-3 top-3 inline-flex items-center gap-1 rounded-full bg-ink/85 px-2.5 py-1 text-xs font-semibold text-on-ink backdrop-blur">
            <Zap size={12} aria-hidden /> {t("instant")}
          </span>
        )}
      </Link>

      <div className="flex min-w-0 flex-col gap-3 p-5">
        <div>
          <h3 className="text-lg font-bold leading-snug"><Link href={href} className="hover:underline">{item.title}</Link></h3>
          <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-ink-soft">
            {place && <span className="inline-flex items-center gap-1"><MapPin size={14} aria-hidden /> {place}</span>}
            {r.rating != null ? (
              <span className="inline-flex items-center gap-1 font-semibold text-ink"><Star size={14} className="fill-signal text-signal" aria-hidden />
                <span className="tabular">{r.rating.toLocaleString(locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 })}</span>
                <span className="font-normal text-ink-soft">({t("section.reviews", { n: r.reviews })})</span></span>
            ) : r.trips > 0 ? <span>{t("section.trips", { n: r.trips })}</span> : <span className="font-medium text-cobalt">{t("section.newCar")}</span>}
            {item.seller?.name && <span className="inline-flex items-center gap-1">{item.seller.badges?.includes("verified") && <BadgeCheck size={14} className="text-trust" aria-hidden />}{item.seller.name}</span>}
          </p>
        </div>
        <ul className="flex flex-wrap gap-x-4 gap-y-2">
          {gearbox && <li className={spec}><Gauge size={16} aria-hidden /> {t(`section.spec.${gearbox}`)}</li>}
          {seats && <li className={spec}><Users size={16} aria-hidden /> {t("section.seatsN", { n: seats })}</li>}
          {fuel && <li className={spec}><Fuel size={16} aria-hidden /> {t(`section.fuel.${fuel}`)}</li>}
          {year && <li className={`${spec} tabular`}><CalendarCheck size={16} aria-hidden /> {year}</li>}
          <li className={spec}><Navigation size={16} aria-hidden /> {r.km_per_day == null ? t("section.unlimitedKm") : t("section.kmDay", { km: r.km_per_day })}</li>
        </ul>
        <ul className="mt-auto flex flex-wrap gap-2 text-xs">
          {free && <li className="inline-flex items-center gap-1 rounded-full bg-trust-tint px-2.5 py-1 font-semibold text-trust">{t("section.freeCancel")}</li>}
          {r.driver_mode !== "none" && <li className="chip h-7 cursor-default"><UserRound size={12} aria-hidden /> {t(`driverMode.${r.driver_mode}`)}</li>}
          {r.airport && <li className="chip h-7 cursor-default"><Plane size={12} aria-hidden /> {t("section.option.airport")}</li>}
          {r.delivery && <li className="chip h-7 cursor-default"><Truck size={12} aria-hidden /> {t("section.option.delivery")}</li>}
          {r.one_way && <li className="chip h-7 cursor-default"><Navigation size={12} aria-hidden /> {t("section.option.one_way")}</li>}
          {r.payment_methods.includes("card") && <li className="chip h-7 cursor-default"><CreditCard size={12} aria-hidden /> {t("pay.card")}</li>}
          {r.payment_methods.includes("cash") && <li className="chip h-7 cursor-default"><Wallet size={12} aria-hidden /> {t("pay.cash")}</li>}
          {r.fleet > 1 && <li className="chip h-7 cursor-default">{t("fleet", { n: r.fleet })}</li>}
        </ul>
      </div>

      <div className="flex flex-col justify-end gap-3 border-t border-line p-5 sm:col-span-2 sm:flex-row sm:items-end sm:justify-between xl:col-span-1 xl:flex-col xl:items-stretch xl:justify-end xl:border-s xl:border-t-0">
        <div className="xl:text-end">
          {r.daily != null && <p className="text-sm text-ink-soft"><span className="tabular">{money(r.daily)}</span> {t("perDay")}</p>}
          {r.total != null ? (
            <>
              <p className="text-2xl font-bold tabular leading-tight">{money(r.total)}</p>
              <p className="text-xs text-ink-soft">{t("section.totalFor", { days: r.days })}{r.with_driver ? ` · ${t("section.driverIn")}` : ""}</p>
            </>
          ) : <p className="font-semibold">{t("section.askPrice")}</p>}
          {r.deposit != null && r.deposit > 0 && <p className="mt-1 text-xs text-ink-soft">{t("section.deposit", { amount: money(r.deposit) ?? "" })}</p>}
        </div>
        <Link href={href} className="btn-book h-11 justify-center px-5">{r.instant ? t("bookNow") : t("section.seeDeal")}</Link>
      </div>
    </article>
  );
}
