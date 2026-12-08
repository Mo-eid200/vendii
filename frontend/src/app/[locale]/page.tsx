import { Briefcase, Building2, Car, MapPin, ShieldCheck, Sparkles, Store } from "lucide-react";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { AdSlot, type Slot } from "@/components/AdSlot";
import { MotionRow } from "@/components/home/MotionRow";
import { SectorScenes } from "@/components/home/SectorScenes";
import { SmartSearch } from "@/components/SmartSearch";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import type { ListingCard as Card, SearchResponse } from "@/lib/types";
import { getCardLabels } from "./search/labels";

interface Section {
  key: string;
  kind: "hero" | "listing_rail" | "category_grid" | "location_grid" | "banner_slot" | "search_suggestions" | "ai_recommendations";
  title: string;
  subtitle: string;
  config?: Record<string, unknown>;
  items?: Card[];
  more_query?: Record<string, string>;
  categories?: { id: string; path: string; name: string; icon: string | null; sector_key: string }[];
  locations?: { id: string; path: string; name: string }[];
}

const FALLBACK: Section[] = [{ key: "hero", kind: "hero", title: "", subtitle: "" }];

/**
 * Homepage, assembled from Dashboard → Website → Homepage sections. The default order is
 * hero → homes → vehicles → places → latest; the owner can reorder, retitle or scope them per country.
 */
export default async function Home({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("home");
  const ts = await getTranslations("search");
  const labels = await getCardLabels();
  const row = (sector: string) => api<SearchResponse>("/v1/search", {
    query: { sector, sort: "newest", limit: 16 }, locale, revalidate: 30,
  }).catch(() => null);
  const [data, ads, homes, vehicles, jobs] = await Promise.all([
    api<{ sections: Section[] }>("/v1/site/homepage", { locale, revalidate: 30 }).catch(() => null),
    api<{ slots: Slot[] }>("/v1/site/ads", { query: { page: "home" }, locale, revalidate: 60 }).catch(() => ({ slots: [] })),
    row("real_estate"), row("vehicles"), row("jobs"),
  ]);
  const sections = data?.sections.length ? data.sections : FALLBACK;
  const slot = (key: string) => ads.slots.find((x) => x.key === key);
  const afterHomes = slot("home.after_homes") ?? slot("home.between_rails");
  const afterVehicles = slot("home.after_vehicles");
  const rtl = locale === "ar";
  const rows = [
    { key: "homes", sector: "real_estate", items: homes?.items ?? [], title: t("rowHomes"), sub: t("rowHomesSub"),
      accent: <span aria-hidden className="hidden h-12 w-12 items-center justify-center rounded-2xl bg-brand-deep text-white sm:flex"><Building2 size={22} /></span>,
      after: afterHomes },
    { key: "vehicles", sector: "vehicles", items: vehicles?.items ?? [], title: t("rowVehicles"), sub: t("rowVehiclesSub"),
      accent: <span aria-hidden className="hidden h-12 w-12 items-center justify-center rounded-2xl bg-[#0f1626] text-white sm:flex"><Car size={22} /></span>,
      after: afterVehicles },
    { key: "jobs", sector: "jobs", items: jobs?.items ?? [], title: t("rowJobs"), sub: t("rowJobsSub"),
      accent: <span aria-hidden className="hidden h-12 w-12 items-center justify-center rounded-2xl bg-[#12302b] text-white sm:flex"><Briefcase size={22} /></span>,
      after: undefined },
  ];

  return (
    <>
      {sections.map((s) => {
        switch (s.kind) {
          case "hero":
            return (
              <div key={s.key}>
                <Hero title={s.title || t("title")} subtitle={s.subtitle || t("subtitle")} t={t} />
                {rows.map((r) => (
                  <div key={r.key}>
                    <MotionRow id={`row-${r.key}`} title={r.title} subtitle={r.sub} accent={r.accent} items={r.items}
                               locale={locale} labels={labels} rtl={rtl} moreLabel={ts("seeAll")}
                               moreHref={{ pathname: "/search", query: { sector: r.sector } }}
                               empty={{ title: t(`rowEmpty.${r.key}`), body: t("rowEmptyBody"), cta: t("rowEmptyCta"), href: "/sell" }} />
                    {r.items.length > 0 && r.after && <div className="container-page pb-4"><AdSlot slot={r.after} /></div>}
                  </div>
                ))}
              </div>
            );
          case "listing_rail":
            return null; // the three moving rows above replace the old rails
          case "category_grid":
            return (
              <section key={s.key} className="container-page pt-8">
                {s.title && <h2 className="section-title mb-4">{s.title}</h2>}
                <div className="flex flex-wrap gap-2">
                  {(s.categories ?? []).map((c) => (
                    <Link key={c.id} href={{ pathname: "/search", query: { category: c.path } }} className="chip h-11 px-4">
                      {c.sector_key === "vehicles" ? <Car size={16} /> : c.sector_key === "jobs" ? <Briefcase size={16} /> : <Building2 size={16} />} {c.name}
                    </Link>
                  ))}
                </div>
              </section>
            );
          case "location_grid":
            return (
              <section key={s.key} className="container-page py-10">
                {s.title && <h2 className="section-title mb-5">{s.title}</h2>}
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
                  {(s.locations ?? []).map((l) => (
                    <Link key={l.id} href={{ pathname: "/search", query: { location: l.path } }}
                          className="panel flex items-center gap-3 p-4 font-semibold transition-colors hover:border-cobalt hover:text-cobalt">
                      <MapPin size={18} className="shrink-0 text-cobalt" /> <span className="truncate">{l.name}</span>
                    </Link>
                  ))}
                </div>
              </section>
            );
          case "banner_slot": {
            const cfg = s.config ?? {};
            const href = typeof cfg.link === "string" && cfg.link.startsWith("/") ? cfg.link : null;  // internal links only
            const inner = (
              <div className="flex items-center gap-6 overflow-hidden rounded-[var(--radius-page)] bg-[#0f1626] p-7 text-white sm:p-10">
                <div className="flex-1">
                  <p className="display text-2xl font-bold sm:text-3xl">{s.title}</p>
                  {s.subtitle && <p className="mt-2 text-white/75">{s.subtitle}</p>}
                </div>
                {typeof cfg.cta === "string" && cfg.cta && <span className="btn bg-white text-[#182033]">{cfg.cta}</span>}
              </div>
            );
            return (
              <section key={s.key} className="container-page py-6">
                {href ? <Link href={href}>{inner}</Link> : inner}
              </section>
            );
          }
          default:
            return null;
        }
      })}
      <TrustStrip t={t} />
    </>
  );
}

type T = Awaited<ReturnType<typeof getTranslations<"home">>>;

function Hero({ title, subtitle, t }: { title: string; subtitle: string; t: T }) {
  const examples = [t("example1"), t("example2"), t("example3")];
  return (
    <section className="relative overflow-hidden border-b border-line bg-surface">
      <div className="container-page grid gap-10 py-10 sm:py-16 lg:grid-cols-[1.15fr_1fr] lg:items-center lg:gap-14">
        <div className="animate-rise">
          <h1 className="text-[40px] font-bold sm:text-[56px] lg:text-[64px]">{title}</h1>
          <p className="mt-4 max-w-xl text-lg text-ink-soft">{subtitle}</p>
          <div className="mt-8 max-w-2xl">
            <SmartSearch examples={examples} />
          </div>
        </div>
        <SectorScenes labels={{ homes: t("homes"), homesSub: t("homesSub"), vehicles: t("vehicles"), vehiclesSub: t("vehiclesSub"), jobs: t("jobs"), jobsSub: t("jobsSub") }} />
      </div>
    </section>
  );
}


function TrustStrip({ t }: { t: T }) {
  const items = [
    { icon: <ShieldCheck size={22} />, title: t("trust1Title"), body: t("trust1Body") },
    { icon: <Sparkles size={22} />, title: t("trust2Title"), body: t("trust2Body") },
    { icon: <Store size={22} />, title: t("trust3Title"), body: t("trust3Body"), href: "/pros" },
  ];
  return (
    <section className="container-page pb-16 pt-4">
      <div className="grid gap-3 rounded-[var(--radius-page)] bg-surface p-3 sm:grid-cols-3">
        {items.map((it) => {
          const inner = (
            <>
              <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-trust-tint text-trust">{it.icon}</span>
              <span className="mt-3 block font-semibold">{it.title}</span>
              <span className="mt-1 block text-sm text-ink-soft">{it.body}</span>
            </>
          );
          return it.href ? (
            <Link key={it.title} href={it.href} className="rounded-[var(--radius-card)] p-5 transition-colors hover:bg-canvas">{inner}</Link>
          ) : (
            <div key={it.title} className="rounded-[var(--radius-card)] p-5">{inner}</div>
          );
        })}
      </div>
    </section>
  );
}
