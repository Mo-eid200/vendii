import type { Metadata } from "next";
import { Clock3, IdCard, Languages, MapPin, X } from "lucide-react";
import { notFound } from "next/navigation";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { ListingCard } from "@/components/ListingCard";
import { cardSpan } from "@/lib/promo";
import { MapView } from "@/components/MapView";
import { RevealContact } from "@/components/listing/ListingExtras";
import { ProfileHeader } from "@/components/profile/ProfileHeader";
import { ProfileReviews } from "@/components/profile/ProfileReviews";
import { ProjectCard } from "@/components/projects/ProjectCard";
import { Link } from "@/i18n/routing";
import type { PublicTeamMember } from "@/lib/agency";
import { api, ApiError } from "@/lib/api";
import type { ProjectCard as ProjectSummary } from "@/lib/projects";
import type { ListingCard as Card, Profile } from "@/lib/types";
import { getCardLabels } from "../../search/labels";

const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"] as const;

async function load(handle: string, locale: string): Promise<Profile> {
  try {
    return await api<Profile>(`/v1/profiles/${encodeURIComponent(handle)}`, { locale, revalidate: 60 });
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  }
}

export async function generateMetadata({ params }: { params: Promise<{ locale: string; handle: string }> }): Promise<Metadata> {
  const { locale, handle } = await params;
  const p = await load(handle, locale);
  return {
    title: p.name,
    description: (p.tagline ?? p.bio ?? "").slice(0, 160),
    openGraph: { title: p.name, images: p.avatar.large ? [p.avatar.large] : [] },
  };
}

export default async function ProfilePage({ params, searchParams }: {
  params: Promise<{ locale: string; handle: string }>; searchParams: Promise<{ sector?: string; agent?: string }>;
}) {
  const { locale, handle } = await params;
  const { sector, agent: agentParam } = await searchParams;
  setRequestLocale(locale);
  const t = await getTranslations("profile");
  const tsec = await getTranslations("sectors");
  const tp = await getTranslations("projects");
  const p = await load(handle, locale);
  const team = p.kind === "organization"
    ? await api<{ items: PublicTeamMember[] }>(`/v1/profiles/${encodeURIComponent(handle)}/team`, { locale, revalidate: 60 })
        .then((r) => r.items).catch(() => [] as PublicTeamMember[])
    : [];
  // Only someone who chose to appear on the page can filter it; anything else shows every listing.
  const agent = team.find((m) => m.user_id === agentParam) ?? null;
  const [listings, labels, projects] = await Promise.all([
    api<{ items: Card[]; next_cursor: string | null }>(`/v1/profiles/${encodeURIComponent(handle)}/listings`,
      { locale, query: { sector, agent: agent?.user_id, limit: 24 }, revalidate: 60 }).catch(() => ({ items: [], next_cursor: null })),
    getCardLabels(),
    p.kind === "organization"
      ? api<{ items: ProjectSummary[]; total: number }>("/v1/projects", { locale, query: { developer: p.handle ?? p.id, limit: 6 }, revalidate: 300 })
          .catch(() => ({ items: [] as ProjectSummary[], total: 0 }))
      : Promise.resolve({ items: [] as ProjectSummary[], total: 0 }),
  ]);
  const hours = DAYS.filter((d) => p.opening_hours[d]?.length);
  const jsonLd = {
    "@context": "https://schema.org",
    "@type": p.seller_type === "dealership" ? "AutoDealer" : p.seller_type === "agency" ? "RealEstateAgent" : p.kind === "organization" ? "LocalBusiness" : "Person",
    name: p.name,
    image: p.avatar.large ?? undefined,
    address: p.public_address ?? undefined,
  };

  return (
    <div className="container-page space-y-8 py-6 sm:py-10">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }} />
      <ProfileHeader p={p} actions={
        <div className="w-full min-w-[260px]">
          <RevealContact handle={p.handle ?? p.id} phone={p.contact.phone} whatsapp={p.contact.whatsapp} next={`/u/${handle}`} hint={p.phone_hint} />
        </div>
      } />

      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_340px]">
        <section aria-labelledby="listings-title" className="min-w-0">
          {team.length > 0 && (
            <div className="mb-8">
              <h2 className="mb-3 text-2xl font-bold">{t("ourTeam")}</h2>
              <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                {team.map((m) => (
                  <li key={m.user_id}>
                    <Link href={{ pathname: `/u/${handle}`, query: { ...(sector ? { sector } : {}), agent: m.user_id } }} scroll={false}
                          aria-current={agent?.user_id === m.user_id ? "true" : undefined}
                          className={`panel flex items-center gap-3 p-3 transition hover:border-ink/20 ${agent?.user_id === m.user_id ? "ring-2 ring-cobalt" : ""}`}>
                      <span className="flex h-12 w-12 shrink-0 items-center justify-center overflow-hidden rounded-full bg-cobalt-tint text-lg font-bold text-cobalt">
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        {m.picture ? <img src={m.picture} alt="" className="h-full w-full object-cover" /> : m.name[0]?.toUpperCase()}
                      </span>
                      <span className="min-w-0">
                        <span className="block truncate font-semibold" dir="auto">{m.name}</span>
                        <span className="block truncate text-sm text-ink-soft" dir="auto">{m.title ?? t(`teamRole.${m.role}`)}</span>
                        <span className="block text-xs text-ink-faint">{t("agentListings", { n: m.active_listings })}</span>
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {projects.items.length > 0 && (
            <div className="mb-8">
              <div className="mb-3 flex flex-wrap items-baseline gap-2">
                <h2 className="me-auto text-2xl font-bold">{tp("ourProjects")}</h2>
                {projects.total > projects.items.length && (
                  <Link href={{ pathname: "/projects", query: { developer: p.handle ?? p.id } }} className="text-sm font-semibold text-cobalt hover:underline">
                    {tp("seeAllProjects", { n: projects.total })}
                  </Link>
                )}
              </div>
              <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
                {projects.items.map((item) => <ProjectCard key={item.slug} p={item} locale={locale} showDeveloper={false} />)}
              </div>
            </div>
          )}
          <div className="mb-4 flex flex-wrap items-center gap-2">
            <h2 id="listings-title" className="me-auto text-2xl font-bold">{t("listings")}</h2>
            {[undefined, "real_estate", "vehicles", "jobs"].map((s) => (
              <Link key={s ?? "all"} href={{ pathname: `/u/${handle}`, query: { ...(s ? { sector: s } : {}), ...(agent ? { agent: agent.user_id } : {}) } }}
                    className={`chip ${sector === s ? "chip-on" : ""}`}>{s ? tsec(s) : t("all")}</Link>
            ))}
          </div>
          {agent && (
            <p className="mb-4 flex flex-wrap items-center gap-2 text-sm text-ink-soft">
              {t("handledBy", { name: agent.name })}
              <Link href={{ pathname: `/u/${handle}`, query: sector ? { sector } : {} }} scroll={false} className="chip h-8"><X size={14} /> {t("showAll")}</Link>
            </p>
          )}
          {listings.items.length ? (
            <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
              {listings.items.map((item) => <div key={item.id} className={cardSpan(item)}><ListingCard item={item} locale={locale} labels={labels} /></div>)}
            </div>
          ) : (
            <p className="panel p-8 text-center text-ink-soft">{t("noListings")}</p>
          )}
          <div className="mt-10">
            <ProfileReviews handle={p.handle ?? p.id} locale={locale} name={p.name} />
          </div>
        </section>

        <aside className="space-y-4">
          {(p.bio || p.organization) && (
            <section className="panel space-y-3 p-5">
              <h2 className="text-lg font-bold">{t("about")}</h2>
              {p.bio && <p className="whitespace-pre-line text-ink-soft" dir="auto">{p.bio}</p>}
              {p.organization && (
                <dl className="space-y-1 text-sm">
                  {p.organization.founded_year && <Row k={t("founded")} v={String(p.organization.founded_year)} />}
                  {p.organization.team_size > 1 && <Row k={t("team")} v={String(p.organization.team_size)} />}
                  <Row k={t("legalName")} v={p.organization.legal_name} />
                </dl>
              )}
              {p.languages.length > 0 && (
                <p className="flex items-center gap-2 text-sm text-ink-soft"><Languages size={15} /> {p.languages.map((l) => l.toUpperCase()).join(", ")}</p>
              )}
            </section>
          )}
          {p.license && (
            <section className="panel space-y-1 p-5">
              <h2 className="flex items-center gap-2 text-lg font-bold"><IdCard size={18} /> {t("license")}</h2>
              <p className="text-sm">{p.license.number ?? "—"} {p.license.authority && <span className="text-ink-soft">({p.license.authority})</span>}</p>
              <p className={`text-sm font-semibold ${p.license.status.startsWith("verified") ? "text-trust" : "text-ink-soft"}`}>{t(`licenseStatus.${p.license.status}`)}</p>
            </section>
          )}
          {hours.length > 0 && (
            <section className="panel p-5">
              <h2 className="flex items-center gap-2 text-lg font-bold">
                <Clock3 size={18} /> {t("hours")}
                {p.open_now != null && (
                  <span className={`ms-auto text-sm font-semibold ${p.open_now ? "text-trust" : "text-ink-soft"}`}>{p.open_now ? t("openNow") : t("closedNow")}</span>
                )}
              </h2>
              <dl className="mt-3 space-y-1 text-sm">
                {DAYS.map((d) => (
                  <Row key={d} k={t(`days.${d}`)} v={p.opening_hours[d]?.map(([a, b]) => `${a}–${b}`).join(", ") || t("closed")} />
                ))}
              </dl>
            </section>
          )}
          {(p.public_address || p.map) && (
            <section className="panel space-y-3 p-5">
              <h2 className="flex items-center gap-2 text-lg font-bold"><MapPin size={18} /> {t("visit")}</h2>
              {p.public_address && <p className="text-sm" dir="auto">{p.public_address}</p>}
              {p.map && <MapView height={220} ariaLabel={t("visit")} points={[{ lat: p.map.lat, lng: p.map.lng, precision: "exact", label: p.name }]} />}
            </section>
          )}
          <p className="px-1 text-sm text-ink-soft">{t("memberSince", { date: new Date(p.stats.member_since).getFullYear() })}</p>
        </aside>
      </div>
    </div>
  );
}

function Row({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex justify-between gap-4">
      <dt className="text-ink-soft">{k}</dt>
      <dd className="text-end font-medium">{v}</dd>
    </div>
  );
}
