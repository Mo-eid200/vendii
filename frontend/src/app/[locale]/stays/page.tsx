import type { Metadata } from "next";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { BedDouble, CalendarCheck2, Coffee, List, Map as MapIcon, ShieldCheck, Sparkles, X } from "lucide-react";
import { Pagination } from "@/components/Pagination";
import { FilterFold } from "@/components/FilterFold";
import { GoTabs } from "@/components/GoTabs";
import { SearchMap } from "@/components/SearchMap";
import { Link, locales } from "@/i18n/routing";
import { api } from "@/lib/api";
import { fmtDay, readStay, STAY_FILTER_KEYS, STAY_PAGE_SIZE, type StaySearch, stayParams, todayIn } from "@/lib/stays";
import { getCardLabels } from "../search/labels";
import { StayFilters, StaySort } from "./StayFilters";
import { StayResult } from "./StayResult";
import { type City, StaySearchBar } from "./StaySearchBar";

type SP = Record<string, string | string[] | undefined>;
type Place = { id: string; path: string; name: string; level: string; lat: number | null; lng: number | null };
type Country = { code: string; name: string; default_currency: string; timezone: string };

const PASS = new Set<string>([...STAY_FILTER_KEYS, "currency", "bbox", "sort"]);

export async function generateMetadata({ params, searchParams }: { params: Promise<{ locale: string }>; searchParams: Promise<SP> }): Promise<Metadata> {
  const { locale } = await params;
  const sp = await searchParams;
  const t = await getTranslations({ locale, namespace: "stays.page" });
  const country = await api<Country>("/v1/geo/country", { locale, revalidate: 3600 }).catch(() => null);
  return {
    title: country ? t("metaTitle", { country: country.name }) : t("title"),
    description: t("intro"),
    // The plain Stays page is for search engines; a page for each set of dates and filters is not.
    robots: Object.keys(sp).length > 0 ? { index: false, follow: true } : undefined,
    alternates: {
      canonical: `/${locale}/stays`,
      languages: { ...Object.fromEntries(locales.map((l) => [l, `/${l}/stays`])), "x-default": "/sq/stays" },
    },
  };
}

/**
 * Stays: hotels, hostels, apartments and every place booked by the night, a booking platform of its own beside Rent a
 * car. Where, when and who first; then the places with rooms free for every night, each priced for the whole stay,
 * with the filters guests use and a map. The visitor's country decides the calendar, the currency and the cities.
 */
export default async function StaysPage({ params, searchParams }: { params: Promise<{ locale: string }>; searchParams: Promise<SP> }) {
  const { locale } = await params;
  setRequestLocale(locale);
  const sp = await searchParams;
  const raw: Record<string, string> = {};
  for (const [k, v] of Object.entries(sp)) if (typeof v === "string" && v) raw[k] = v;

  const here = await api<Country>("/v1/geo/country", { locale, revalidate: 3600 }).catch((): Country | null => null);
  const today = todayIn(here?.timezone ?? "UTC");
  const stay = readStay(raw, today);
  const query: Record<string, string> = { ...raw, ...stayParams(stay) };
  const isMap = raw.view === "map";
  const page = Math.max(1, Math.min(100, Number.parseInt(raw.page ?? "1", 10) || 1));

  const apiQuery: Record<string, string | number> = {
    check_in: stay.check_in, check_out: stay.check_out, adults: stay.adults, children: stay.children, rooms: stay.rooms,
    limit: isMap ? 60 : STAY_PAGE_SIZE, offset: isMap ? 0 : (page - 1) * STAY_PAGE_SIZE,
  };
  for (const [k, v] of Object.entries(raw)) if (PASS.has(k)) apiQuery[k] = v;
  if (apiQuery.price_max && !raw.currency && here) apiQuery.currency = here.default_currency;

  const t = await getTranslations("stays");
  const ts = await getTranslations("search");
  const tp = await getTranslations("period");
  const labels = await getCardLabels();
  const [found, places] = await Promise.all([
    api<StaySearch>("/v1/stays/search", { query: apiQuery, locale, revalidate: 0 })
      .catch((): StaySearch & { failed: true } => ({ items: [], total: 0, has_more: false, nights: stay.nights, price_range: null, failed: true })),
    api<Place[]>("/v1/geo/locations", { query: { limit: 50 }, locale, revalidate: 3600 }).catch((): Place[] => []),
  ]);
  const failed = "failed" in found;
  const cityPlaces = places.filter((p) => p.level === "city");
  const cities: City[] = cityPlaces.map((p) => ({ path: p.path, name: p.name }));
  const pinned = cityPlaces.filter((p) => p.lat != null && p.lng != null);
  const center: [number, number] | undefined = pinned.length
    ? [pinned.reduce((a, p) => a + p.lng!, 0) / pinned.length, pinned.reduce((a, p) => a + p.lat!, 0) / pinned.length]
    : undefined;
  const cityName = cities.find((c) => c.path === raw.location)?.name;
  const when = `${fmtDay(stay.check_in, locale)} – ${fmtDay(stay.check_out, locale)}`;
  const pages = isMap ? 1 : Math.max(1, Math.ceil(found.total / STAY_PAGE_SIZE));
  // On the map a pin shows the price a night for the stay asked.
  const pins = found.items.map((i) => ({ ...i, price: { ...i.price, amount: i.stay.per_night, currency: i.stay.currency, period: "night" as const } }));

  const mapLabels = {
    searchArea: ts("searchArea"), searchAsMove: ts("searchAsMove"), mapEmpty: ts("mapEmpty"), mapFailed: ts("mapFailed"),
    close: ts("close"), priceOnRequest: labels.priceOnRequest,
    period: Object.fromEntries(["once", "month", "night", "week", "day", "year", "hour"].map((p) => [p, tp(p)])),
  };
  const noView = Object.fromEntries(Object.entries(query).filter(([k]) => k !== "view" && k !== "page"));
  const filtered = STAY_FILTER_KEYS.some((k) => k !== "location" && raw[k]) || Boolean(raw.bbox);

  return (
    <div>
      <section className="relative isolate overflow-hidden border-b border-line">
        <div aria-hidden className="absolute inset-0 -z-10 bg-[radial-gradient(1100px_420px_at_10%_-10%,var(--color-book-tint),transparent_70%),radial-gradient(900px_380px_at_100%_0%,var(--color-cobalt-tint),transparent_65%)]" />
        <div className="container-page py-10 sm:py-14">
          <GoTabs current="stays" />
          <h1 className="display mt-5 max-w-3xl text-[34px] font-bold leading-[1.08] sm:text-[52px]">{t("page.title")}</h1>
          <p className="mt-3 max-w-2xl text-lg text-ink-soft">{t("page.intro")}</p>
          <StaySearchBar key={new URLSearchParams(query).toString()} query={query} stay={stay} cities={cities} today={today} />
          <ul className="mt-6 flex flex-wrap gap-x-6 gap-y-2 text-sm text-ink-soft">
            <li className="inline-flex items-center gap-2"><CalendarCheck2 size={16} className="text-book" aria-hidden /> {t("page.why.live")}</li>
            <li className="inline-flex items-center gap-2"><ShieldCheck size={16} className="text-book" aria-hidden /> {t("page.why.free")}</li>
            <li className="inline-flex items-center gap-2"><Coffee size={16} className="text-book" aria-hidden /> {t("page.why.clear")}</li>
            <li className="inline-flex items-center gap-2"><Sparkles size={16} className="text-book" aria-hidden /> {t("page.why.reviews")}</li>
          </ul>
        </div>
      </section>

      <div className={`container-page grid gap-8 py-8 ${isMap ? "lg:grid-cols-[minmax(0,1fr)_minmax(420px,44%)] lg:gap-6" : "lg:grid-cols-[300px_minmax(0,1fr)]"}`}>
        {isMap ? (
          <div className="order-first lg:order-last">
            <SearchMap items={pins} query={query} locale={locale} labels={mapLabels} pathname="/stays" center={center}
                       linkQuery={stayParams(stay)} className="h-[380px] lg:sticky lg:top-20 lg:h-[calc(100dvh-6.5rem)]" />
          </div>
        ) : (
          <aside className="quiet-scroll lg:sticky lg:top-20 lg:max-h-[calc(100dvh-6rem)] lg:self-start lg:overflow-y-auto lg:pb-4">
            <FilterFold label={t("filters.title")} active={STAY_FILTER_KEYS.filter((k) => k !== "location" && query[k]).length}>
              <StayFilters query={query} currency={here?.default_currency ?? "EUR"} nights={stay.nights} />
            </FilterFold>
          </aside>
        )}

        <section className="min-w-0" aria-live="polite">
          {isMap && (
            <details className="panel mb-4 p-4">
              <summary className="cursor-pointer font-semibold">{t("filters.title")}</summary>
              <div className="mt-4"><StayFilters query={query} currency={here?.default_currency ?? "EUR"} nights={stay.nights} /></div>
            </details>
          )}
          <div className="mb-5 flex flex-wrap items-center gap-3">
            <div className="me-auto min-w-0">
              <p className="text-lg font-bold">
                {failed ? t("page.failed") : t("page.found", { n: found.total })}
                {cityName && !failed && <span className="font-normal text-ink-soft"> · {cityName}</span>}
              </p>
              <p className="text-sm text-ink-soft tabular">{when} · {t("nights", { n: stay.nights })}</p>
            </div>
            <StaySort query={query} />
            <div className="flex gap-1 rounded-full bg-surface p-1 ring-1 ring-line">
              <Link href={{ pathname: "/stays", query: noView }} aria-current={!isMap ? "true" : undefined} scroll={false}
                    className={`inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-sm ${!isMap ? "bg-ink text-on-ink" : ""}`}><List size={15} aria-hidden /> {ts("list")}</Link>
              <Link href={{ pathname: "/stays", query: { ...noView, view: "map" } }} aria-current={isMap ? "true" : undefined} scroll={false}
                    className={`inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-sm ${isMap ? "bg-ink text-on-ink" : ""}`}><MapIcon size={15} aria-hidden /> {ts("map")}</Link>
            </div>
          </div>
          {raw.bbox && (
            <div className="mb-4">
              <Link href={{ pathname: "/stays", query: Object.fromEntries(Object.entries(query).filter(([k]) => k !== "bbox")) }} className="chip chip-on h-8">
                {ts("mapArea")} <X size={13} aria-hidden />
              </Link>
            </div>
          )}

          {found.items.length === 0 ? (
            <div className="panel px-6 py-14 text-center">
              <span className="mx-auto grid h-14 w-14 place-items-center rounded-2xl bg-book-tint text-book"><BedDouble size={26} aria-hidden /></span>
              <p className="mt-4 text-lg font-semibold">{failed ? t("page.failed") : filtered ? t("page.none") : t("page.empty")}</p>
              {!failed && <p className="mx-auto mt-2 max-w-md text-ink-soft">{filtered ? t("page.noneHint") : t("page.emptyHint")}</p>}
              <div className="mt-6 flex flex-wrap justify-center gap-3">
                {filtered && <Link href={{ pathname: "/stays", query: stayParams(stay) }} className="btn-ghost inline-flex h-10 px-4">{t("page.reset")}</Link>}
                <Link href="/sell?go=1" className="btn-book inline-flex h-10 px-4">{t("page.listPlace")}</Link>
              </div>
            </div>
          ) : (
            <div className="space-y-4">
              {found.items.map((item, i) => <StayResult key={item.id} item={item} stay={stay} timeZone={here?.timezone ?? "UTC"} priority={i < 2} />)}
            </div>
          )}
          {!isMap && <Pagination page={page} pages={pages} pathname="/stays" query={query} />}
        </section>
      </div>
    </div>
  );
}
