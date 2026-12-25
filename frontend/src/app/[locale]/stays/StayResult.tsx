import { BadgeCheck, BedDouble, Check, Coffee, MapPin, Star, Wallet, Zap } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { Link } from "@/i18n/routing";
import { formatMoney, pick } from "@/lib/format";
import { mediaUrl } from "@/lib/media";
import { fmtAt, scoreWord, type StayAsk, type StayItem, stayParams } from "@/lib/stays";

/**
 * One place in the Stays results, laid out the way guests compare: the photo, the name with its stars and where it
 * is, the guest score in words, the room the price is for, the terms that decide a booking (free cancellation,
 * breakfast, pay at the property, only a few left) and the price of the whole stay. The link carries the dates
 * and guests into the place's page, where the rooms open priced for them.
 */
export function StayResult({ item, stay, timeZone, priority = false }: { item: StayItem; stay: StayAsk; timeZone: string; priority?: boolean }) {
  const t = useTranslations("stays");
  const locale = useLocale();
  const s = item.stay;
  const img = mediaUrl(item.cover?.url ?? item.cover?.key ?? item.images?.[0]?.key ?? null);
  const money = (amount: number | null) => (amount == null ? null : formatMoney({ amount, currency: s.currency }, locale));
  const place = pick(item.location?.name ?? null, locale);
  const href = { pathname: `/l/${item.code}`, query: stayParams(stay) };
  const score = s.reviews?.score ?? null;
  const who = [t("adults", { n: stay.adults }), stay.children ? t("children", { n: stay.children }) : null].filter(Boolean).join(", ");

  return (
    <article data-map-id={item.id}
             className="group card grid overflow-hidden transition hover:-translate-y-0.5 hover:shadow-lg sm:grid-cols-[minmax(0,260px)_1fr] xl:grid-cols-[minmax(0,280px)_1fr_230px]">
      <Link href={href} className="relative block aspect-[4/3] bg-canvas sm:aspect-auto sm:min-h-full" tabIndex={-1} aria-hidden>
        {img ? (
          // eslint-disable-next-line @next/next/no-img-element -- sized webp variants from the media worker
          <img src={img} alt="" loading={priority ? "eager" : "lazy"} decoding="async"
               className="absolute inset-0 size-full object-cover transition duration-500 group-hover:scale-[1.03]" />
        ) : <div className="absolute inset-0 grid place-items-center text-ink-faint"><BedDouble size={40} /></div>}
        <span className="absolute start-3 top-3 rounded-full bg-ink/80 px-2.5 py-1 text-xs font-semibold text-on-ink backdrop-blur">{t(`type.${s.type}`)}</span>
      </Link>

      <div className="flex min-w-0 flex-col gap-3 p-5">
        <div className="flex items-start gap-3">
          <div className="min-w-0 flex-1">
            <h3 className="text-lg font-bold leading-snug">
              <Link href={href} className="hover:underline">{item.title}</Link>
              {s.stars ? (
                <span className="ms-2 inline-flex translate-y-[2px] items-center gap-0.5" aria-label={t("starsN", { n: s.stars })}>
                  {Array.from({ length: s.stars }, (_, i) => <Star key={i} size={13} className="fill-signal text-signal" aria-hidden />)}
                </span>
              ) : null}
            </h3>
            <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-ink-soft">
              {place && <span className="inline-flex items-center gap-1"><MapPin size={14} aria-hidden /> {place}</span>}
              {item.seller?.name && (
                <span className="inline-flex items-center gap-1">
                  {item.seller.badges?.includes("verified") && <BadgeCheck size={14} className="text-trust" aria-hidden />}{item.seller.name}
                </span>
              )}
            </p>
          </div>
          {score != null ? (
            <div className="flex shrink-0 items-center gap-2 text-end">
              <div className="hidden sm:block">
                <p className="text-sm font-bold leading-tight">{t(`score.${scoreWord(score)}`)}</p>
                <p className="text-xs text-ink-soft">{t("reviewsN", { n: s.reviews?.count ?? 0 })}</p>
              </div>
              <span className="grid h-9 min-w-9 place-items-center rounded-lg rounded-es-none bg-book px-1.5 text-sm font-bold text-on-book tabular">
                {score.toLocaleString(locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 })}
              </span>
            </div>
          ) : <span className="shrink-0 rounded-full bg-cobalt-tint px-2.5 py-1 text-xs font-semibold text-cobalt">{t("newPlace")}</span>}
        </div>

        <div className="rounded-xl border-s-2 border-book/60 bg-book-tint/50 px-3 py-2 text-sm">
          <p className="font-semibold">{s.room.name}</p>
          <p className="text-xs text-ink-soft">{t(`kind.${s.room.kind}`)}{stay.rooms > 1 ? ` · ${t("roomsX", { n: stay.rooms })}` : ""}</p>
        </div>

        <ul className="mt-auto space-y-1 text-sm">
          {s.free_until && (
            <li className="flex items-center gap-1.5 font-semibold text-trust">
              <Check size={15} aria-hidden /> {t("freeCancelUntil", { day: fmtAt(s.free_until, locale, timeZone, { day: "numeric", month: "short" }) })}
            </li>
          )}
          {s.breakfast_included && <li className="flex items-center gap-1.5 font-semibold text-trust"><Coffee size={15} aria-hidden /> {t("breakfastIncluded")}</li>}
          {s.pay_at_property && <li className="flex items-center gap-1.5 text-ink-soft"><Wallet size={15} aria-hidden /> {t("payAtProperty")}</li>}
          {s.instant && <li className="flex items-center gap-1.5 text-ink-soft"><Zap size={15} aria-hidden /> {t("instantConfirm")}</li>}
          {s.rooms_left != null && <li className="font-semibold text-danger">{t("roomsLeft", { n: s.rooms_left })}</li>}
        </ul>
      </div>

      <div className="flex flex-col justify-end gap-3 border-t border-line p-5 sm:col-span-2 sm:flex-row sm:items-end sm:justify-between xl:col-span-1 xl:flex-col xl:items-stretch xl:justify-end xl:border-s xl:border-t-0">
        <div className="xl:text-end">
          <p className="text-xs text-ink-soft">{t("nightsFor", { n: s.nights, who })}</p>
          <p className="text-2xl font-bold tabular leading-tight">{money(s.total)}</p>
          <p className="text-xs text-ink-soft"><span className="tabular">{money(s.per_night)}</span> {t("perNight")}</p>
          {s.city_tax ? <p className="mt-0.5 text-xs text-ink-soft">{t("plusCityTax", { amount: money(s.city_tax) ?? "" })}</p> : null}
        </div>
        <Link href={href} className="btn-book h-11 justify-center px-5">{t("seeRooms")}</Link>
      </div>
    </article>
  );
}
