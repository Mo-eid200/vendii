import { Briefcase, Building2, Car, MapPin, ShieldCheck, Sparkles, Store } from "lucide-react";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { AdSlot, type Slot } from "@/components/AdSlot";
import { ListingCard } from "@/components/ListingCard";
import { Rail } from "@/components/Rail";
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
  const [data, ads, halo] = await Promise.all([
    api<{ sections: Section[] }>("/v1/site/homepage", { locale, revalidate: 30 }).catch(() => null),
    api<{ slots: Slot[] }>("/v1/site/ads", { query: { page: "home" }, locale, revalidate: 60 }).catch(() => ({ slots: [] })),
    api<SearchResponse>("/v1/search", { query: { promoted: 4, limit: 4, sort: "newest" }, locale, revalidate: 30 })
      .catch(() => null),
  ]);
  const sections = data?.sections.length ? data.sections : FALLBACK;
  const between = ads.slots.find((x) => x.key === "home.between_rails");
  let railsShown = 0;

  return (
    <>
      {sections.map((s) => {
        switch (s.kind) {
          case "hero":
            return (
              <div key={s.key}>
                <Hero title={s.title || t("title")} subtitle={s.subtitle || t("subtitle")} t={t} />
                {halo && halo.items.length > 0 && (
                  <section aria-labelledby="spotlight-title" className="container-page pt-10 sm:pt-14">
                    <div className="mb-5 flex items-end gap-3">
                      <div className="me-auto">
                        <h2 id="spotlight-title" className="section-title"><span className="halo-text">{t("spotlight")}</span></h2>
                        <p className="mt-1 text-ink-soft">{t("spotlightSub")}</p>
                      </div>
                    </div>
                    <div className="grid gap-6 lg:grid-cols-2">
                      {halo.items.slice(0, 2).map((item, i) => (
                        <div key={item.id}><ListingCard item={item} locale={locale} labels={labels} priority={i === 0} /></div>
                      ))}
                    </div>
                  </section>
                )}
              </div>
            );
          case "listing_rail": {
            const sector = typeof s.config?.sector === "string" ? s.config.sector : s.more_query?.sector;
            const accent = sector === "vehicles"
              ? <span aria-hidden className="hidden h-12 w-12 items-center justify-center rounded-2xl bg-[#0f1626] text-white sm:flex"><Car size={22} /></span>
              : sector === "real_estate"
                ? <span aria-hidden className="hidden h-12 w-12 items-center justify-center rounded-2xl bg-brand-deep text-white sm:flex"><Building2 size={22} /></span>
                : null;
            if (!s.items?.length) return null;
            railsShown += 1;
            const band = sector === "vehicles" ? "bg-tint-2" : sector === "real_estate" ? "bg-tint-1" : "";
            return (
              <div key={s.key}>
                <div className={band}>
                  <Rail id={s.key} title={s.title} subtitle={s.subtitle} items={s.items} locale={locale}
                        labels={labels} accent={accent} moreLabel={ts("seeAll")}
                        moreHref={{ pathname: "/search", query: s.more_query }} />
                </div>
                {railsShown === 1 && between && (
                  <div className="container-page py-8"><AdSlot slot={between} /></div>
                )}
              </div>
            );
          }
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
        <div className="grid grid-cols-2 gap-3 sm:gap-4">
          <Facade href={{ pathname: "/search", query: { sector: "real_estate" } }} label={t("homes")} sub={t("homesSub")} kind="homes" />
          <Facade href={{ pathname: "/search", query: { sector: "vehicles" } }} label={t("vehicles")} sub={t("vehiclesSub")} kind="vehicles" />
          <JobsFacade href={{ pathname: "/search", query: { sector: "jobs" } }} label={t("jobs")} sub={t("jobsSub")} />
        </div>
      </div>
    </section>
  );
}

/** The two doors into the marketplace, drawn as a building facade and a road at night. */
function Facade({ href, label, sub, kind }: {
  href: { pathname: string; query: Record<string, string> }; label: string; sub: string; kind: "homes" | "vehicles";
}) {
  const homes = kind === "homes";
  const lit = new Set([2, 7, 9, 14, 16, 21]);
  return (
    <Link href={href}
          className={`group relative flex aspect-[4/5] flex-col justify-end overflow-hidden rounded-[var(--radius-page)] p-5 text-on-cobalt sm:p-6 ${homes ? "bg-brand-deep" : "bg-[#0f1626]"}`}>
      <div aria-hidden className="absolute inset-0">
        {homes ? (
          <div className="absolute inset-x-5 top-5 grid grid-cols-4 gap-2 sm:inset-x-6 sm:top-6">
            {Array.from({ length: 24 }, (_, i) => (
              <span key={i}
                    className={`aspect-[3/4] rounded-[5px] transition-colors duration-500 ${lit.has(i) ? "bg-signal group-hover:bg-white" : "bg-white/14 group-hover:bg-white/22"}`} />
            ))}
          </div>
        ) : (
          <svg viewBox="0 0 200 250" className="absolute inset-0 h-full w-full" preserveAspectRatio="xMidYMid slice">
            <path d="M70 250 L95 60 L105 60 L130 250 Z" fill="rgb(255 255 255 / 0.07)" />
            {[0, 1, 2, 3, 4].map((i) => (
              <rect key={i} x={99} y={75 + i * 34} width={2 + i * 0.6} height={14 + i * 3} rx={1}
                    className="fill-signal transition-transform duration-700 group-hover:translate-y-3" />
            ))}
            <circle cx="62" cy="40" r="2" fill="white" opacity="0.6" />
            <circle cx="150" cy="28" r="1.5" fill="white" opacity="0.5" />
            <circle cx="170" cy="70" r="1.2" fill="white" opacity="0.4" />
          </svg>
        )}
      </div>
      <div className="relative">
        <p className="display flex items-center gap-2 text-2xl font-bold sm:text-[28px]">
          {homes ? <Building2 size={22} /> : <Car size={22} />} {label}
        </p>
        <p className="mt-1 text-sm text-white/75">{sub}</p>
      </div>
    </Link>
  );
}

/** Jobs: a wide tile under the two sector tiles, drawn as a stack of job cards. */
function JobsFacade({ href, label, sub }: { href: { pathname: string; query: Record<string, string> }; label: string; sub: string }) {
  return (
    <Link href={href}
          className="group relative col-span-2 flex min-h-36 flex-col justify-end overflow-hidden rounded-[var(--radius-page)] bg-[#12302b] p-5 text-on-cobalt sm:p-6">
      <div aria-hidden className="absolute inset-y-4 end-4 flex w-[46%] flex-col justify-center gap-2 sm:end-6">
        {[0, 1, 2].map((i) => (
          <span key={i} className="flex items-center gap-2 rounded-xl bg-white/10 p-2 transition-transform duration-500 group-hover:-translate-x-1.5 rtl:group-hover:translate-x-1.5"
                style={{ transitionDelay: `${i * 60}ms`, opacity: 1 - i * 0.22 }}>
            <span className="h-6 w-6 shrink-0 rounded-lg bg-signal" />
            <span className="flex-1 space-y-1"><span className="block h-1.5 w-3/4 rounded-full bg-white/50" /><span className="block h-1.5 w-1/2 rounded-full bg-white/25" /></span>
          </span>
        ))}
      </div>
      <div className="relative max-w-[50%]">
        <p className="display flex items-center gap-2 text-2xl font-bold sm:text-[28px]"><Briefcase size={22} /> {label}</p>
        <p className="mt-1 text-sm text-white/75">{sub}</p>
      </div>
    </Link>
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
