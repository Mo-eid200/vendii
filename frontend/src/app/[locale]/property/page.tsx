import type { Metadata } from "next";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { GoBadge } from "@/components/GoBadge";
import { Link, locales } from "@/i18n/routing";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { countryName, DEAL_SLUGS, landingTitle } from "@/lib/landing";
import type { DealSlug, LandingPage } from "@/lib/types";

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "landing" });
  const country = await countryName(locale);
  return {
    title: country ? t("hubTitle", { country }) : t("hubTitleAll"),
    description: t("hubIntro"),
    alternates: {
      canonical: `/${locale}/property`,
      languages: { ...Object.fromEntries(locales.map((l) => [l, `/${l}/property`])), "x-default": "/sq/property" },
    },
  };
}

/** Property hub: buy, rent and short stays, each with its cities and property types. */
export default async function PropertyHub({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("landing");
  const tp = await getTranslations("period");
  const country = await countryName(locale);
  const pages = await Promise.all(DEAL_SLUGS.map((d) =>
    api<LandingPage>("/v1/site/landing", { query: { path: d }, locale, revalidate: 300 }).catch(() => null)));

  return (
    <div className="container-page py-8 sm:py-12">
      <header className="max-w-3xl">
        <h1 className="display text-[34px] font-bold leading-tight sm:text-[48px]">{country ? t("hubTitle", { country }) : t("hubTitleAll")}</h1>
        <p className="mt-3 text-lg text-ink-soft">{t("hubIntro")}</p>
      </header>
      <div className="mt-10 grid gap-6 lg:grid-cols-3">
        {pages.map((p, i) => {
          const deal = DEAL_SLUGS[i] as DealSlug;
          const median = p?.stats ? formatMoney({ amount: p.stats.median, currency: p.stats.currency }, locale) : null;
          return (
            <section key={deal} aria-labelledby={`deal-${deal}`}
                     className={`panel flex flex-col p-6 ${deal === "short-stay" ? "go-stay ring-1 ring-book/30" : ""}`}>
              {/* By the day is VENDII Go's: the column says so and books there, apart from buying and renting by the month. */}
              {deal === "short-stay" && <p className="mb-2 flex items-center gap-2 text-sm font-bold text-book"><GoBadge /> VENDII Go</p>}
              <h2 id={`deal-${deal}`} className="text-xl font-bold">
                <Link href={`/property/${deal}`} className="hover:text-cobalt">{landingTitle(t, deal, null, null, country)}</Link>
              </h2>
              <p className="mt-1 text-sm text-ink-soft">
                {t("live", { count: p?.count ?? 0 })}
                {median && <> · {t("median")}: <span className="font-semibold text-ink tabular">{median}</span>{p?.stats?.period !== "once" ? ` ${tp(p!.stats!.period)}` : ""}</>}
              </p>
              {p && p.places.length > 0 && (
                <>
                  <h3 className="mt-5 text-sm font-semibold text-ink-soft">{t("cities")}</h3>
                  <ul className="mt-2 space-y-1">
                    {p.places.slice(0, 8).map((x) => (
                      <li key={x.path}>
                        <Link href={`/property/${x.path}`} className="flex items-baseline gap-2 hover:text-cobalt">
                          <span className="me-auto">{x.name}</span><span className="tabular text-sm text-ink-faint">{x.count}</span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                </>
              )}
              {p && p.types.length > 0 && (
                <>
                  <h3 className="mt-5 text-sm font-semibold text-ink-soft">{t("types")}</h3>
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {p.types.filter((x) => x.leaf !== false).map((x) => (
                      <Link key={x.path} href={`/property/${x.path}`} className="chip h-8">{x.name}</Link>
                    ))}
                  </div>
                </>
              )}
              <Link href={`/property/${deal}`} className="btn-outline mt-6 self-start">{t("seeDeal")}</Link>
              {deal === "short-stay" && <Link href="/stays" className="btn-book mt-3 self-start">{t("bookOnGo")}</Link>}
            </section>
          );
        })}
      </div>
    </div>
  );
}
