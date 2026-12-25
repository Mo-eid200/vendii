import type { Metadata } from "next";
import { ArrowRight, Map as MapIcon } from "lucide-react";
import { notFound } from "next/navigation";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { ListingCard } from "@/components/ListingCard";
import { MakeLogo } from "@/components/MakeLogo";
import { Link, locales } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { vehicleCrumbLabel, vehicleLandingTitle, countryName } from "@/lib/landing";
import type { SearchResponse, VehicleLandingPage } from "@/lib/types";
import { getCardLabels } from "../../search/labels";

const SITE = (process.env.NEXT_PUBLIC_SITE_URL || "").replace(/\/$/, "");
const GRID = 24;

type Params = Promise<{ locale: string; slug: string[] }>;

async function load(slug: string[], locale: string): Promise<VehicleLandingPage> {
  const path = slug.map((s) => decodeURIComponent(s).toLowerCase()).join("/");
  if (!/^[a-z0-9-]+(\/[a-z0-9-]+){0,4}$/.test(path)) notFound();
  try {
    return await api<VehicleLandingPage>("/v1/site/landing", { query: { path, sector: "vehicles" }, locale, revalidate: 300 });
  } catch (e) {
    if (e instanceof ApiError && (e.status === 404 || e.status === 422)) notFound();
    throw e;
  }
}

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const { locale, slug } = await params;
  const p = await load(slug, locale);
  const t = await getTranslations({ locale, namespace: "landing" });
  const tv = await getTranslations({ locale, namespace: "vehicleLanding" });
  const title = vehicleLandingTitle(tv, p.deal, p.category, p.make?.name, p.area?.name ?? p.city?.name, await countryName(locale));
  const median = p.stats ? formatMoney({ amount: p.stats.median, currency: p.stats.currency }, locale) : null;
  const description = median
    ? t("metaWithPrice", { count: p.count, title, price: median })
    : t("meta", { count: p.count, title });
  const path = `/vehicles/${p.path}`;
  return {
    title,
    description,
    alternates: {
      canonical: `/${locale}${path}`,
      languages: { ...Object.fromEntries(locales.map((l) => [l, `/${l}${path}`])), "x-default": `/sq${path}` },
    },
    // A page with almost nothing on it helps no one who lands from a search engine.
    robots: p.indexable ? undefined : { index: false, follow: true },
    openGraph: { title, description, type: "website" },
  };
}

export default async function VehicleLanding({ params }: { params: Params }) {
  const { locale, slug } = await params;
  setRequestLocale(locale);
  const p = await load(slug, locale);
  const t = await getTranslations("landing");
  const tv = await getTranslations("vehicleLanding");
  const tp = await getTranslations("period");
  const [results, labels] = await Promise.all([
    p.count
      ? api<SearchResponse>("/v1/search", { query: { ...p.search, limit: GRID }, locale, revalidate: 120 })
        .catch((): SearchResponse => ({ items: [], next_cursor: null, total: 0 }))
      : Promise.resolve<SearchResponse>({ items: [], next_cursor: null, total: 0 }),
    getCardLabels(),
  ]);
  const place = p.area?.name ?? p.city?.name ?? null;
  const title = vehicleLandingTitle(tv, p.deal, p.category, p.make?.name, place, await countryName(locale));
  const money = (v: number) => formatMoney({ amount: v, currency: p.stats?.currency ?? "EUR" }, locale) ?? "";
  const period = p.stats && p.stats.period !== "once" ? tp(p.stats.period) : "";
  const crumbs = p.breadcrumbs;
  const url = (path: string) => `${SITE}/${locale}/vehicles/${path}`;

  const jsonLd = [
    {
      "@context": "https://schema.org", "@type": "BreadcrumbList",
      itemListElement: [
        { "@type": "ListItem", position: 1, name: t("home"), item: `${SITE}/${locale}` },
        { "@type": "ListItem", position: 2, name: tv("hubCrumb"), item: `${SITE}/${locale}/vehicles` },
        ...crumbs.map((c, i) => ({ "@type": "ListItem", position: i + 3, name: vehicleCrumbLabel(tv, c), item: url(c.path) })),
      ],
    },
    results.items.length > 0 && {
      "@context": "https://schema.org", "@type": "ItemList", name: title, numberOfItems: p.count,
      itemListElement: results.items.map((it, i) => ({ "@type": "ListItem", position: i + 1, url: `${SITE}/${locale}/l/${it.code}`, name: it.title })),
    },
  ].filter(Boolean);

  const searchHref = { pathname: "/search", query: p.search };
  const typeLinks = p.types.filter((x) => !x.current);
  const makeLinks = (p.makes ?? []).filter((x) => !x.current);
  const deals = p.deals.filter((d) => d.count > 0 || d.current);

  return (
    <div className="container-page py-6 sm:py-10">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }} />
      <nav aria-label={t("breadcrumb")} className="text-sm text-ink-soft">
        <ol className="flex flex-wrap items-center gap-x-1.5 gap-y-1">
          <li><Link href="/" className="hover:text-ink">{t("home")}</Link></li>
          <li aria-hidden>›</li>
          <li><Link href="/vehicles" className="hover:text-ink">{tv("hubCrumb")}</Link></li>
          {crumbs.map((c, i) => (
            <li key={c.path} className="inline-flex items-center gap-1.5">
              <span aria-hidden>›</span>
              {i === crumbs.length - 1
                ? <span aria-current="page" className="font-medium text-ink">{vehicleCrumbLabel(tv, c)}</span>
                : <Link href={`/vehicles/${c.path}`} className="hover:text-ink">{vehicleCrumbLabel(tv, c)}</Link>}
            </li>
          ))}
        </ol>
      </nav>

      <header className="mt-4 max-w-3xl">
        <h1 className="display text-[32px] font-bold leading-tight sm:text-[44px]">{title}</h1>
        <p className="mt-2 text-lg text-ink-soft">{t("live", { count: p.count })}</p>
      </header>

      {deals.length > 1 && (
        <nav aria-label={t("deals")} className="mt-5 flex flex-wrap gap-1.5">
          {deals.map((d) => (
            <Link key={d.path} href={`/vehicles/${d.path}`} className={`chip ${d.current ? "chip-on" : ""}`}
                  aria-current={d.current ? "page" : undefined}>
              {tv(`dealNav.${d.deal}`)} <span className="tabular text-ink-faint">{d.count}</span>
            </Link>
          ))}
        </nav>
      )}

      {p.stats && (
        <dl className="mt-6 grid gap-3 sm:grid-cols-3">
          <div className="panel p-4">
            <dt className="text-sm text-ink-soft">{t("median")}</dt>
            <dd className="mt-1 text-2xl font-bold tabular">{money(p.stats.median)}<span className="text-base font-medium text-ink-soft"> {period}</span></dd>
          </div>
          <div className="panel p-4">
            <dt className="text-sm text-ink-soft">{t("range")}</dt>
            <dd className="mt-1 text-lg font-semibold tabular">{money(p.stats.p25)} – {money(p.stats.p75)}</dd>
          </div>
          <p className="text-xs text-ink-faint sm:col-span-3">{t("basedOn", { count: p.stats.count })}</p>
        </dl>
      )}

      {typeLinks.length > 0 && (
        <section aria-labelledby="types" className="mt-8">
          <h2 id="types" className="mb-3 text-lg font-bold">{tv("types")}</h2>
          <div className="flex flex-wrap gap-1.5">
            {typeLinks.map((x) => (
              <Link key={x.path} href={`/vehicles/${x.path}`} className="chip ps-1.5">
                {x.slug && <MakeLogo make={x.slug} name={x.name ?? ""} size="sm" />}{x.name} <span className="tabular text-ink-faint">{x.count}</span>
              </Link>
            ))}
          </div>
        </section>
      )}

      {makeLinks.length > 0 && (
        <section aria-labelledby="makes" className="mt-8">
          <h2 id="makes" className="mb-3 text-lg font-bold">{tv("makes")}</h2>
          <div className="flex flex-wrap gap-1.5">
            {makeLinks.map((x) => (
              <Link key={x.path} href={`/vehicles/${x.path}`} className="chip ps-1.5">
                {x.slug && <MakeLogo make={x.slug} name={x.name ?? ""} size="sm" />}{x.name} <span className="tabular text-ink-faint">{x.count}</span>
              </Link>
            ))}
          </div>
        </section>
      )}

      <section aria-labelledby="listings" className="mt-10">
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <h2 id="listings" className="me-auto section-title">{t("latest")}</h2>
          {p.count > 0 && (
            <>
              <Link href={{ pathname: "/search", query: { ...p.search, view: "map" } }} className="btn-outline h-10">
                <MapIcon size={16} aria-hidden /> {t("onMap")}
              </Link>
              <Link href={searchHref} className="btn-dark h-10">{t("seeAll", { count: p.count })} <ArrowRight size={16} className="rtl:rotate-180" aria-hidden /></Link>
            </>
          )}
        </div>
        {results.items.length === 0 ? (
          <div className="panel p-10 text-center text-ink-soft">{t("empty")}</div>
        ) : (
          <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {results.items.map((item, i) => <ListingCard key={item.id} item={item} locale={locale} labels={labels} priority={i < 4} />)}
          </div>
        )}
      </section>

      {p.places.length > 0 && (
        <section aria-labelledby="places" className="mt-12">
          <h2 id="places" className="mb-4 text-lg font-bold">{p.city ? t("areasIn", { place: p.city.name }) : t("cities")}</h2>
          <ul className="grid gap-x-6 gap-y-2 sm:grid-cols-2 lg:grid-cols-3">
            {p.places.map((x) => (
              <li key={x.path}>
                <Link href={`/vehicles/${x.path}`} aria-current={x.current ? "page" : undefined}
                      className={`flex items-baseline gap-2 rounded-lg px-2 py-1.5 hover:bg-ink/5 ${x.current ? "font-semibold text-cobalt" : ""}`}>
                  <span className="me-auto">{vehicleLandingTitle(tv, p.deal, p.category, p.make?.name, x.name)}</span>
                  <span className="tabular text-sm text-ink-faint">{x.count}</span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
