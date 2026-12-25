import type { Metadata } from "next";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { CreditCard, List, Map as MapIcon, ShieldCheck, UserRound, X, Zap } from "lucide-react";
import { Pagination } from "@/components/Pagination";
import { FilterFold } from "@/components/FilterFold";
import { GoTabs } from "@/components/GoTabs";
import { SearchMap } from "@/components/SearchMap";
import { Link, locales } from "@/i18n/routing";
import { api } from "@/lib/api";
import { getCardLabels } from "../search/labels";
import { RentFilters, RentSort } from "./RentFilters";
import { RentResult, type RentItem } from "./RentResult";
import { RentSearchBar, type City } from "./RentSearchBar";
import { defaultTimes, omit, PAGE_SIZE, readTime, RENT_FILTER_KEYS } from "@/lib/rentQuery";

type SP = Record<string, string | string[] | undefined>;
type Place = { id: string; path: string; name: string; level: string; lat: number | null; lng: number | null };
type Country = { code: string; name: string; default_currency: string; timezone: string };
type Found = { items: RentItem[]; has_more: boolean; days: number; total: number; price_range_eur: { min: number; max: number } | null };

const PASS = new Set<string>([...RENT_FILTER_KEYS, "currency", "bbox", "sort"]);

export async function generateMetadata({ params, searchParams }: { params: Promise<{ locale: string }>; searchParams: Promise<SP> }): Promise<Metadata> {
  const { locale } = await params;
  const sp = await searchParams;
  const t = await getTranslations({ locale, namespace: "carRental.section" });
  const country = await api<Country>("/v1/geo/country", { locale, revalidate: 3600 }).catch(() => null);
  // The plain rental page is for search engines; a page per set of dates and filters is not.
  const deep = Object.keys(sp).length > 0;
  return {
    title: country ? t("metaTitle", { country: country.name }) : t("title"),
    description: t("intro"),
    robots: deep ? { index: false, follow: true } : undefined,
    alternates: {
      canonical: `/${locale}/rent`,
      languages: { ...Object.fromEntries(locales.map((l) => [l, `/${l}/rent`])), "x-default": "/sq/rent" },
    },
  };
}

/**
 * The car rental search, its own page apart from the general search: where and when first, then the cars that are
 * free for those exact times, priced for the whole trip, with the filters renters use and a map.
 */
export default async function RentPage({ params, searchParams }: { params: Promise<{ locale: string }>; searchParams: Promise<SP> }) {
  const { locale } = await params;
  setRequestLocale(locale);
  const sp = await searchParams;
  const raw: Record<string, string> = {};
  for (const [k, v] of Object.entries(sp)) if (typeof v === "string" && v) raw[k] = v;

  // The visitor's country decides the clock, the currency and the cities (VENDII is not one country).
  const here = await api<Country>("/v1/geo/country", { locale, revalidate: 3600 }).catch((): Country | null => null);
  const tz = here?.timezone ?? "UTC";
  const fallback = defaultTimes(new Date(), tz);
  let start = readTime(raw.start) ?? fallback.start;
  let end = readTime(raw.end) ?? fallback.end;
  if (new Date(end) <= new Date(start)) { start = fallback.start; end = fallback.end; }
  const query: Record<string, string> = { ...raw, start, end };
  const isMap = raw.view === "map";
  const page = Math.max(1, Math.min(80, Number.parseInt(raw.page ?? "1", 10) || 1));

  const apiQuery: Record<string, string | number> = { start, end, limit: isMap ? 60 : PAGE_SIZE, offset: isMap ? 0 : (page - 1) * PAGE_SIZE };
  for (const [k, v] of Object.entries(raw)) if (PASS.has(k)) apiQuery[k] = v;
  if (apiQuery.price_max && !raw.currency && here) apiQuery.currency = here.default_currency;

  const t = await getTranslations("carRental");
  const ts = await getTranslations("search");
  const tp = await getTranslations("period");
  const labels = await getCardLabels();
  const [found, places] = await Promise.all([
    api<Found>("/v1/car-rentals/search", { query: apiQuery, locale, revalidate: 0 })
      .catch((): Found & { failed: true } => ({ items: [], has_more: false, days: 0, total: 0, price_range_eur: null, failed: true })),
    api<Place[]>("/v1/geo/locations", { query: { limit: 50 }, locale, revalidate: 3600 }).catch((): Place[] => []),
  ]);
  const failed = "failed" in found;
  const cityPlaces = places.filter((p) => p.level === "city");
  const cities: City[] = cityPlaces.map((p) => ({ path: p.path, name: p.name }));
  // An empty map opens on the middle of the country's cities.
  const pinned = cityPlaces.filter((p) => p.lat != null && p.lng != null);
  const center: [number, number] | undefined = pinned.length
    ? [pinned.reduce((a, p) => a + p.lng!, 0) / pinned.length, pinned.reduce((a, p) => a + p.lat!, 0) / pinned.length]
    : undefined;
  const cityName = cities.find((c) => c.path === raw.location)?.name;

  const fmt = new Intl.DateTimeFormat(locale === "ar" ? "ar" : locale, {
    timeZone: tz, weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
  });
  const when = `${fmt.format(new Date(start))} – ${fmt.format(new Date(end))}`;
  const pages = isMap ? 1 : Math.max(1, Math.ceil(found.total / PAGE_SIZE));

  const mapLabels = {
    searchArea: ts("searchArea"), searchAsMove: ts("searchAsMove"), mapEmpty: ts("mapEmpty"), mapFailed: ts("mapFailed"),
    close: ts("close"), priceOnRequest: labels.priceOnRequest,
    period: Object.fromEntries(["once", "month", "night", "week", "day", "year", "hour"].map((p) => [p, tp(p)])),
  };
  const noView = omit(query, "view", "page");

  return (
    <div>
      <section className="relative isolate overflow-hidden border-b border-line">
        <div aria-hidden className="absolute inset-0 -z-10 bg-[radial-gradient(1200px_420px_at_15%_-10%,var(--color-book-tint),transparent_70%),radial-gradient(900px_380px_at_95%_0%,var(--color-cobalt-tint),transparent_65%)]" />
        <div className="container-page py-10 sm:py-14">
          <GoTabs current="rent" />
          <h1 className="display mt-5 max-w-3xl text-[34px] font-bold leading-[1.08] sm:text-[52px]">{t("section.title")}</h1>
          <p className="mt-3 max-w-2xl text-lg text-ink-soft">{t("section.intro")}</p>
          <RentSearchBar key={new URLSearchParams(query).toString()} query={query} cities={cities} timeZone={tz} />
          <ul className="mt-6 flex flex-wrap gap-x-6 gap-y-2 text-sm text-ink-soft">
            <li className="inline-flex items-center gap-2"><Zap size={16} className="text-book" aria-hidden /> {t("section.why.instant.title")}</li>
            <li className="inline-flex items-center gap-2"><UserRound size={16} className="text-book" aria-hidden /> {t("section.why.driver.title")}</li>
            <li className="inline-flex items-center gap-2"><CreditCard size={16} className="text-book" aria-hidden /> {t("section.why.pay.title")}</li>
            <li className="inline-flex items-center gap-2"><ShieldCheck size={16} className="text-book" aria-hidden /> {t("section.why.check.title")}</li>
          </ul>
        </div>
      </section>

      <div className={`container-page grid gap-8 py-8 ${isMap ? "lg:grid-cols-[minmax(0,1fr)_minmax(420px,44%)] lg:gap-6" : "lg:grid-cols-[300px_minmax(0,1fr)]"}`}>
        {isMap ? (
          <div className="order-first lg:order-last">
            <SearchMap items={found.items} query={query} locale={locale} labels={mapLabels} pathname="/rent" center={center}
                       className="h-[380px] lg:sticky lg:top-20 lg:h-[calc(100dvh-6.5rem)]" />
          </div>
        ) : (
          <aside className="quiet-scroll lg:sticky lg:top-20 lg:max-h-[calc(100dvh-6rem)] lg:self-start lg:overflow-y-auto lg:pb-4">
            <FilterFold label={t("section.filters")} active={RENT_FILTER_KEYS.filter((k) => k !== "location" && query[k]).length}>
              <RentFilters query={query} currency={here?.default_currency ?? "EUR"} />
            </FilterFold>
          </aside>
        )}

        <section className="min-w-0" aria-live="polite">
          {isMap && (
            <details className="panel mb-4 p-4">
              <summary className="cursor-pointer font-semibold">{t("section.filters")}</summary>
              <div className="mt-4"><RentFilters query={query} currency={here?.default_currency ?? "EUR"} /></div>
            </details>
          )}
          <div className="mb-5 flex flex-wrap items-center gap-3">
            <div className="me-auto min-w-0">
              <p className="text-lg font-bold">
                {failed ? t("section.failed") : t("section.found", { n: found.total, days: found.days })}
                {cityName && !failed && <span className="font-normal text-ink-soft"> · {cityName}</span>}
              </p>
              <p className="text-sm text-ink-soft tabular">{when}</p>
            </div>
            <RentSort query={query} />
            <div className="flex gap-1 rounded-full bg-surface p-1 ring-1 ring-line">
              <Link href={{ pathname: "/rent", query: noView }} aria-current={!isMap ? "true" : undefined} scroll={false}
                    className={`inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-sm ${!isMap ? "bg-ink text-on-ink" : ""}`}><List size={15} aria-hidden /> {ts("list")}</Link>
              <Link href={{ pathname: "/rent", query: { ...noView, view: "map" } }} aria-current={isMap ? "true" : undefined} scroll={false}
                    className={`inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-sm ${isMap ? "bg-ink text-on-ink" : ""}`}><MapIcon size={15} aria-hidden /> {ts("map")}</Link>
            </div>
          </div>
          {raw.bbox && (
            <div className="mb-4">
              <Link href={{ pathname: "/rent", query: omit(query, "bbox") }} className="chip chip-on h-8">
                {ts("mapArea")} <X size={13} aria-hidden />
              </Link>
            </div>
          )}

          {found.items.length === 0 ? (
            <div className="panel px-6 py-14 text-center">
              <p className="text-lg font-semibold">{failed ? t("section.failed") : t("section.none")}</p>
              {!failed && <p className="mx-auto mt-2 max-w-md text-ink-soft">{t("section.noneHint")}</p>}
              <Link href={{ pathname: "/rent", query: { start, end } }} className="btn-ghost mt-6 inline-flex h-10 px-4">{t("section.reset")}</Link>
            </div>
          ) : (
            <div className="space-y-4">
              {found.items.map((item, i) => <RentResult key={item.id} item={item} query={query} priority={i < 2} />)}
            </div>
          )}
          {!isMap && <Pagination page={page} pages={pages} pathname="/rent" query={query} />}
        </section>
      </div>
    </div>
  );
}
