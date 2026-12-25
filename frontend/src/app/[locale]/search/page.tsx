import type { Metadata } from "next";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { ArrowRight, List, Map as MapIcon, X } from "lucide-react";
import { ListingCard } from "@/components/ListingCard";
import { cardSpan } from "@/lib/promo";
import { AdSlot, type Slot } from "@/components/AdSlot";
import { GoBadge } from "@/components/GoBadge";
import { SearchMap } from "@/components/SearchMap";
import { Pagination } from "@/components/Pagination";
import { FilterFold } from "@/components/FilterFold";
import { SearchFilters } from "@/components/SearchFilters";
import { SmartSearch } from "@/components/SmartSearch";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import type { Category, SearchResponse } from "@/lib/types";
import { getCardLabels } from "./labels";

type SP = Record<string, string | string[] | undefined>;
type HeroKey = "real_estate" | "vehicles" | "jobs" | "all";

/** Each section's search has its own header and colour wash, so homes, vehicles and jobs read as separate places. */
/** Parts of the address that aren't filters, so the phone's filter bar counts only what narrows the results. */
const NOT_FILTERS = new Set(["sector", "q", "view", "sort", "page", "cursor", "said"]);

const HERO_TINT: Record<HeroKey, string> = {
  real_estate: "bg-[radial-gradient(1100px_360px_at_10%_-20%,var(--color-trust-tint),transparent_70%)]",
  vehicles: "bg-[radial-gradient(1100px_360px_at_10%_-20%,var(--color-cobalt-tint),transparent_70%)]",
  jobs: "bg-[radial-gradient(1100px_360px_at_10%_-20%,var(--color-signal-tint),transparent_70%)]",
  all: "bg-[radial-gradient(1100px_360px_at_10%_-20%,var(--color-tint-1),transparent_70%)]",
};

export async function generateMetadata({ params, searchParams }: { params: Promise<{ locale: string }>; searchParams: Promise<SP> }): Promise<Metadata> {
  const { locale } = await params;
  const sp = await searchParams;
  const t = await getTranslations({ locale, namespace: "search" });
  const sector = sp.sector === "real_estate" || sp.sector === "vehicles" || sp.sector === "jobs" ? sp.sector : "all";
  const q = typeof sp.q === "string" ? sp.q : undefined;
  // Deep filter combinations should not be indexed; plain category/location pages should.
  const deep = Object.keys(sp).some((k) => k.startsWith("a.") || k === "cursor" || k === "sort" || k === "page");
  // The tab says what is being searched, in the reader's language, not just "Search".
  return { title: q ?? t(`hero.${sector}.title`), robots: deep ? { index: false, follow: true } : undefined };
}

export default async function SearchPage({ params, searchParams }: { params: Promise<{ locale: string }>; searchParams: Promise<SP> }) {
  const { locale } = await params;
  setRequestLocale(locale);
  const sp = await searchParams;
  const query: Record<string, string> = {};
  for (const [k, v] of Object.entries(sp)) if (typeof v === "string" && v) query[k] = v;
  const { said, view, ...apiQuery } = query;
  // The filters keep a draft while someone picks; a new address (another section, a cleared filter) starts a fresh one,
  // so Vehicles never shows the Homes panel it was opened from.
  const formKey = new URLSearchParams(query).toString();

  const t = await getTranslations("search");
  const labels = await getCardLabels();
  const [results, categories, here] = await Promise.all([
    api<SearchResponse>("/v1/search", { query: { limit: view === "map" ? 60 : 24, page: apiQuery.cursor ? undefined : apiQuery.page ?? "1", ...apiQuery }, locale, revalidate: 15 }).catch(
      (): SearchResponse => ({ items: [], next_cursor: null, total: 0 }),
    ),
    api<Category[]>("/v1/catalog/categories", { locale, revalidate: 300 }).catch(() => []),
    api<{ center?: { lat: number; lng: number } | null }>("/v1/geo/country", { locale, revalidate: 3600 }).catch(() => null),
  ]);
  // An empty map opens over the chosen country.
  const mapCenter: [number, number] | undefined = here?.center ? [here.center.lng, here.center.lat] : undefined;
  const searchSlots = await api<{ slots: Slot[] }>("/v1/site/ads", { query: { page: "search", sector: query.sector }, locale, revalidate: 60 })
    .then((r) => r.slots).catch(() => [] as Slot[]);
  const inline = searchSlots.find((x) => x.key === "search.inline");
  const top = searchSlots.find((x) => x.key === "search.top");
  const total = results.total;
  const sorts = ["relevance", "newest", "price_asc", "price_desc"] as const;
  const tc = await getTranslations("chips");
  const ttx = await getTranslations("tx");
  const chips = Object.entries(apiQuery).filter(([k]) => !["cursor", "sort", "currency", "q", "page", "sector"].includes(k)).map(([k, v]) => {
    const { [k]: _drop, cursor: _c, page: _p, ...without } = query;
    let text = v;
    if (k === "tx") text = ttx(v);
    else if (k === "category" || k === "location") text = v.split(".").at(-1)!.replace(/_/g, " ");
    else if (k === "bbox") text = t("mapArea");
    else if (k === "seller") text = v.split(",").map((x) => (t.has(`seller.${x}`) ? t(`seller.${x}`) : x)).join(", ");
    else if (k === "price_min") text = tc("from", { v: Number(v).toLocaleString(locale) });
    else if (k === "price_max") text = tc("upTo", { v: Number(v).toLocaleString(locale) });
    else if (k.startsWith("a.")) {
      const key = k.slice(2);
      const [lo, hi] = v.split("..");
      const name = tc.has(`attr.${key}`) ? tc(`attr.${key}`) : key;
      text = v.includes("..") ? (lo && hi && lo === hi ? `${name}: ${lo}` : lo ? `${name} ≥ ${lo}` : `${name} ≤ ${hi}`) : `${name}: ${v.replace(/_/g, " ")}`;
    }
    return { k, text, href: { pathname: "/search", query: without } };
  });
  const isMap = view === "map";
  const heroKey: HeroKey = query.sector === "real_estate" || query.sector === "vehicles" || query.sector === "jobs" ? query.sector : "all";
  const tp = await getTranslations("period");
  const mapLabels = {
    searchArea: t("searchArea"), searchAsMove: t("searchAsMove"), mapEmpty: t("mapEmpty"), mapFailed: t("mapFailed"),
    close: t("close"), priceOnRequest: labels.priceOnRequest,
    period: Object.fromEntries(["once", "month", "night", "week", "day", "year", "hour"].map((p) => [p, tp(p)])),
  };

  return (
    <>
    <section className="relative isolate overflow-hidden border-b border-line">
      <div aria-hidden className={`absolute inset-0 -z-10 ${HERO_TINT[heroKey]}`} />
      <div className="container-page pb-6 pt-8 sm:pt-10">
        <p className="text-sm font-semibold uppercase tracking-[0.14em] text-cobalt">{t(`hero.${heroKey}.kicker`)}</p>
        <h1 className="display mt-1.5 text-[30px] font-bold leading-tight sm:text-[42px]">{t(`hero.${heroKey}.title`)}</h1>
        <p className="mt-2 max-w-2xl text-ink-soft">{t(`hero.${heroKey}.subtitle`)}</p>
        <div className="mt-5"><SmartSearch key={`${query.sector ?? ""}|${said ?? query.q ?? ""}`} initial={said ?? query.q ?? ""} size="md" /></div>
        {(heroKey === "vehicles" || heroKey === "real_estate") && (
          <Link href={heroKey === "vehicles" ? "/rent" : "/stays"}
                className={`${heroKey === "vehicles" ? "go-car" : "go-stay"} mt-4 inline-flex items-center gap-2 rounded-full bg-book-tint py-1.5 pe-4 ps-1.5 text-sm font-semibold text-book ring-1 ring-book/30 transition hover:ring-book`}>
            <GoBadge /> {t(heroKey === "vehicles" ? "hero.rentCar" : "hero.stays")} <ArrowRight size={15} className="rtl:rotate-180" aria-hidden />
          </Link>
        )}
      </div>
    </section>
    <div className="container-page py-6">
      {chips.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-1.5 text-sm">
          {said && <span className="text-ink-soft">{t("understood")}</span>}
          {chips.map((c) => (
            <Link key={c.k} href={c.href} className="chip chip-on h-8" aria-label={tc("remove", { v: c.text })}>
              {c.text} <X size={13} aria-hidden />
            </Link>
          ))}
        </div>
      )}
      <div className={`mt-6 grid gap-8 ${isMap ? "lg:grid-cols-[minmax(0,1fr)_minmax(420px,46%)] lg:gap-6" : "lg:grid-cols-[280px_1fr]"}`}>
        {isMap ? (
          <div className="order-first lg:order-last">
            <SearchMap items={results.items} query={query} locale={locale} labels={mapLabels} center={mapCenter}
                       className="h-[380px] lg:sticky lg:top-20 lg:h-[calc(100dvh-6.5rem)]" />
          </div>
        ) : (
          <aside className="min-w-0">
            <FilterFold label={heroKey === "all" ? t("filters") : t(`filtersFor.${heroKey}`)} active={Object.keys(query).filter((k) => !NOT_FILTERS.has(k)).length}>
              <SearchFilters key={formKey} categories={categories} current={query} />
            </FilterFold>
          </aside>
        )}
        <section className="min-w-0">
          {isMap && (
            <details className="panel mb-4 p-4">
              <summary className="cursor-pointer font-semibold">{t("filters")}</summary>
              <div className="mt-4"><SearchFilters key={formKey} categories={categories} current={query} /></div>
            </details>
          )}
          <div className="mb-4 flex flex-wrap items-center gap-3">
            <p className="me-auto font-semibold">
              {total === "10000+" ? t("manyResults") : total != null ? t("results", { count: total }) : null}
            </p>
            <div className="flex gap-1 rounded-full bg-surface p-1 ring-1 ring-line">
              <Link href={{ pathname: "/search", query: { ...query, view: "list" } }} aria-current={!isMap ? "true" : undefined}
                    className={`inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-sm ${!isMap ? "bg-ink text-on-ink" : ""}`}><List size={15} /> {t("list")}</Link>
              <Link href={{ pathname: "/search", query: { ...query, view: "map" } }} aria-current={isMap ? "true" : undefined}
                    className={`inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-sm ${isMap ? "bg-ink text-on-ink" : ""}`}><MapIcon size={15} /> {t("map")}</Link>
            </div>
            <nav className="flex flex-wrap gap-1.5" aria-label="sort">
              {sorts.map((s) => {
                const active = (query.sort ?? "relevance") === s;
                const { cursor: _cursor, page: _page, ...rest } = query;
                return (
                  <Link key={s} href={{ pathname: "/search", query: { ...rest, sort: s } }}
                        className={`chip ${active ? "chip-on" : ""}`} aria-current={active ? "true" : undefined}>
                    {query.sector === "jobs" && (s === "price_asc" || s === "price_desc") ? t(`sortSalary.${s}`) : t(`sort.${s}`)}
                  </Link>
                );
              })}
            </nav>
          </div>
          {top && !isMap && <div className="mb-6"><AdSlot slot={top} /></div>}
          {results.items.length === 0 ? (
            <div className="panel p-10 text-center text-ink-soft">{t("empty")}</div>
          ) : (
            <div className={`grid gap-5 [grid-auto-flow:dense] sm:grid-cols-2 ${isMap ? "" : "xl:grid-cols-3"}`}>
              {results.items.flatMap((item, i) => {
                const card = (
                  <div key={item.id} data-map-id={item.id} className={isMap ? "" : cardSpan(item)}>
                    <ListingCard item={item} locale={locale} labels={labels} />
                  </div>
                );
                const every = inline?.every_n ?? 0;
                return !isMap && inline && every && (i + 1) % every === 0 && i + 1 < results.items.length
                  ? [card, <AdSlot key={`ad-${i}`} slot={inline} index={Math.floor(i / every)} />]
                  : [card];
              })}
            </div>
          )}
          {results.pages && results.pages > 1 ? (
            <Pagination page={results.page ?? 1} pages={results.pages} pathname="/search" query={query} />
          ) : results.next_cursor ? (
            <div className="mt-8 flex justify-center">
              <Link href={{ pathname: "/search", query: { ...query, cursor: results.next_cursor } }} className="btn-outline">
                {t("loadMore")}
              </Link>
            </div>
          ) : null}
        </section>
      </div>
    </div>
    </>
  );
}
