import type { Metadata } from "next";
import { BadgeCheck, Search } from "lucide-react";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { Avatar } from "@/components/Avatar";
import { TrustBadges } from "@/components/TrustBadges";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import type { Profile } from "@/lib/types";

const TYPES = ["agency", "broker", "dealership", "developer", "store"] as const;

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "pros" });
  return { title: t("title") };
}

/** Directory of professionals in the current country: agencies, brokers, dealerships, developers, stores. */
export default async function Pros({ params, searchParams }: {
  params: Promise<{ locale: string }>; searchParams: Promise<{ type?: string; q?: string; verified?: string; cursor?: string }>;
}) {
  const { locale } = await params;
  const sp = await searchParams;
  setRequestLocale(locale);
  const t = await getTranslations("pros");
  const st = await getTranslations("sellerType");
  const type = TYPES.includes(sp.type as (typeof TYPES)[number]) ? sp.type : undefined;
  const page = await api<{ items: Profile[]; next_cursor: string | null }>("/v1/directory", {
    locale, revalidate: 60, query: { type, q: sp.q, verified: sp.verified === "1" ? true : undefined, cursor: sp.cursor },
  }).catch(() => ({ items: [], next_cursor: null }));

  return (
    <div className="container-page py-8 sm:py-12">
      <h1 className="text-[34px] font-bold sm:text-[44px]">{t("title")}</h1>
      <p className="mt-2 max-w-2xl text-lg text-ink-soft">{t("subtitle")}</p>

      <form className="mt-6 flex flex-wrap items-center gap-2" role="search">
        {type && <input type="hidden" name="type" value={type} />}
        <label className="relative min-w-[240px] flex-1">
          <span className="sr-only">{t("search")}</span>
          <Search size={18} className="pointer-events-none absolute start-4 top-1/2 -translate-y-1/2 text-ink-faint" />
          <input name="q" defaultValue={sp.q} placeholder={t("search")} className="field ps-11" />
        </label>
        <label className="chip h-12 cursor-pointer px-4">
          <input type="checkbox" name="verified" value="1" defaultChecked={sp.verified === "1"} className="accent-[var(--color-trust)]" />
          {t("verifiedOnly")}
        </label>
        <button className="btn-primary h-12">{t("go")}</button>
      </form>

      <nav className="mt-4 flex flex-wrap gap-2" aria-label={t("types")}>
        <Link href={{ pathname: "/pros", query: sp.q ? { q: sp.q } : {} }} className={`chip ${!type ? "chip-on" : ""}`}>{t("all")}</Link>
        {TYPES.map((k) => (
          <Link key={k} href={{ pathname: "/pros", query: { type: k, ...(sp.q ? { q: sp.q } : {}) } }} className={`chip ${type === k ? "chip-on" : ""}`}>
            {st(k)}
          </Link>
        ))}
      </nav>

      {page.items.length ? (
        <ul className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {page.items.map((p) => (
            <li key={p.id}>
              <Link href={`/u/${p.handle ?? p.id}`} className="card flex h-full flex-col gap-4 p-5 transition-shadow hover:shadow-[var(--shadow-float)]">
                <div className="flex items-center gap-4">
                  <Avatar name={p.name} images={p.avatar} type={p.seller_type} size="md" />
                  <div className="min-w-0">
                    <p className="flex items-center gap-1.5 truncate font-semibold">
                      {p.name} {p.verified && <BadgeCheck size={18} className="shrink-0 fill-trust text-surface" />}
                    </p>
                    <p className="text-sm text-ink-soft">{st(p.seller_type)}{p.city ? `, ${p.city}` : ""}</p>
                  </div>
                </div>
                {p.tagline && <p className="line-clamp-2 text-sm" dir="auto">{p.tagline}</p>}
                <TrustBadges badges={p.badges} max={3} compact />
                <p className="mt-auto text-sm text-ink-soft">{t("listingsCount", { count: p.stats.active_listings })}
                  {p.open_now != null && <span className={p.open_now ? " text-trust" : ""}>{" "}{p.open_now ? t("openNow") : t("closedNow")}</span>}
                </p>
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <p className="panel mt-8 p-10 text-center text-ink-soft">{t("empty")}</p>
      )}
      {page.next_cursor && (
        <div className="mt-8 text-center">
          <Link href={{ pathname: "/pros", query: { ...sp, cursor: page.next_cursor } }} className="btn-outline">{t("more")}</Link>
        </div>
      )}
    </div>
  );
}
