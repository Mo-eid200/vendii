import type { Metadata } from "next";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { Link, locales } from "@/i18n/routing";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { VEHICLE_DEAL_SLUGS, vehicleLandingTitle } from "@/lib/landing";
import type { VehicleLandingPage } from "@/lib/types";

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "vehicleLanding" });
  return {
    title: t("hubTitle"),
    description: t("hubIntro"),
    alternates: {
      canonical: `/${locale}/vehicles`,
      languages: { ...Object.fromEntries(locales.map((l) => [l, `/${l}/vehicles`])), "x-default": "/sq/vehicles" },
    },
  };
}

/** Vehicles hub: buy, daily rent and long-term rent, each with its cities, types and makes. */
export default async function VehiclesHub({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("landing");
  const tv = await getTranslations("vehicleLanding");
  const tp = await getTranslations("period");
  const pages = await Promise.all(VEHICLE_DEAL_SLUGS.map((d) =>
    api<VehicleLandingPage>("/v1/site/landing", { query: { path: d, sector: "vehicles" }, locale, revalidate: 300 })
      .catch(() => null)));

  return (
    <div className="container-page py-8 sm:py-12">
      <header className="max-w-3xl">
        <h1 className="display text-[34px] font-bold leading-tight sm:text-[48px]">{tv("hubTitle")}</h1>
        <p className="mt-3 text-lg text-ink-soft">{tv("hubIntro")}</p>
      </header>
      <div className="mt-10 grid gap-6 lg:grid-cols-3">
        {pages.map((p, i) => {
          const deal = VEHICLE_DEAL_SLUGS[i]!;
          const median = p?.stats ? formatMoney({ amount: p.stats.median, currency: p.stats.currency }, locale) : null;
          return (
            <section key={deal} aria-labelledby={`deal-${deal}`} className="panel flex flex-col p-6">
              <h2 id={`deal-${deal}`} className="text-xl font-bold">
                <Link href={`/vehicles/${deal}`} className="hover:text-cobalt">{vehicleLandingTitle(tv, deal, null, null, null)}</Link>
              </h2>
              <p className="mt-1 text-sm text-ink-soft">
                {t("live", { count: p?.count ?? 0 })}
                {median && <> · {t("median")}: <span className="font-semibold text-ink tabular">{median}</span>{p?.stats?.period !== "once" ? ` ${tp(p!.stats!.period)}` : ""}</>}
              </p>
              {p && (p.makes ?? []).length > 0 && (
                <>
                  <h3 className="mt-5 text-sm font-semibold text-ink-soft">{tv("makes")}</h3>
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {(p.makes ?? []).slice(0, 12).map((x) => (
                      <Link key={x.path} href={`/vehicles/${x.path}`} className="chip h-8">{x.name}</Link>
                    ))}
                  </div>
                </>
              )}
              {p && p.places.length > 0 && (
                <>
                  <h3 className="mt-5 text-sm font-semibold text-ink-soft">{t("cities")}</h3>
                  <ul className="mt-2 space-y-1">
                    {p.places.slice(0, 8).map((x) => (
                      <li key={x.path}>
                        <Link href={`/vehicles/${x.path}`} className="flex items-baseline gap-2 hover:text-cobalt">
                          <span className="me-auto">{x.name}</span><span className="tabular text-sm text-ink-faint">{x.count}</span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                </>
              )}
              {p && p.types.length > 0 && (
                <>
                  <h3 className="mt-5 text-sm font-semibold text-ink-soft">{tv("types")}</h3>
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {p.types.map((x) => (
                      <Link key={x.path} href={`/vehicles/${x.path}`} className="chip h-8">{x.name}</Link>
                    ))}
                  </div>
                </>
              )}
              <Link href={`/vehicles/${deal}`} className="btn-outline mt-6 self-start">{t("seeDeal")}</Link>
            </section>
          );
        })}
      </div>
    </div>
  );
}
