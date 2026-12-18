import type { Metadata } from "next";
import { BadgeCheck, Building2, CalendarDays, Clock3, Factory, Globe, IdCard, Languages, MapPin, UsersRound, X } from "lucide-react";
import { notFound } from "next/navigation";
import { getTranslations, setRequestLocale } from "next-intl/server";
import type { ComponentProps, ReactNode } from "react";
import { ListingCard, type CardLabels } from "@/components/ListingCard";
import { cardSpan } from "@/lib/promo";
import { MapView } from "@/components/MapView";
import { RevealContact } from "@/components/listing/ListingExtras";
import { FollowButton } from "@/components/profile/FollowButton";
import { JobRow } from "@/components/profile/JobRow";
import { ProfileHeader } from "@/components/profile/ProfileHeader";
import { ProfileReviews } from "@/components/profile/ProfileReviews";
import { ProjectCard } from "@/components/projects/ProjectCard";
import { Link } from "@/i18n/routing";
import type { PublicTeamMember } from "@/lib/agency";
import { api, ApiError } from "@/lib/api";
import type { ProjectCard as ProjectSummary } from "@/lib/projects";
import type { ListingCard as Card, JobRow as Job, Profile } from "@/lib/types";
import { getCardLabels } from "../../search/labels";

const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"] as const;
const TABS = ["overview", "listings", "jobs", "reviews"] as const;
type Tab = (typeof TABS)[number];
/** Jobs have their own tab on a business page, so its listings tab offers the other sectors only. */
const LISTING_SECTORS = ["real_estate", "vehicles"] as const;
type Href = ComponentProps<typeof Link>["href"];
type Search = { sector?: string; agent?: string; tab?: string };
type Page<T> = { items: T[]; next_cursor: string | null };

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
  params: Promise<{ locale: string; handle: string }>; searchParams: Promise<Search>;
}) {
  const { locale, handle } = await params;
  const search = await searchParams;
  setRequestLocale(locale);
  const p = await load(handle, locale);
  const website = p.organization?.website ?? null;
  const jsonLd = {
    "@context": "https://schema.org",
    "@type": p.seller_type === "dealership" ? "AutoDealer" : p.seller_type === "agency" ? "RealEstateAgent" : p.kind === "organization" ? "LocalBusiness" : "Person",
    name: p.name,
    image: p.avatar.large ?? undefined,
    address: p.public_address ?? undefined,
    ...(website ? { url: website } : {}),
  };
  return (
    <div className="container-page space-y-8 py-6 sm:py-10">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }} />
      {p.kind === "organization"
        ? <CompanyPage p={p} handle={handle} locale={locale} search={search} />
        : <PersonPage p={p} handle={handle} locale={locale} search={search} />}
    </div>
  );
}

// --- a business: one page with tabs for its story, listings, jobs and reviews ---------------------------------

async function CompanyPage({ p, handle, locale, search }: { p: Profile; handle: string; locale: string; search: Search }) {
  const t = await getTranslations("profile");
  const tsec = await getTranslations("sectors");
  const tp = await getTranslations("projects");
  const key = encodeURIComponent(handle);
  const tab: Tab = TABS.find((x) => x === search.tab) ?? "overview";
  const counts = p.listing_counts ?? {};
  const jobsCount = counts.jobs ?? 0;
  const listingsCount = Object.entries(counts).reduce((n, [s, c]) => (s === "jobs" ? n : n + c), 0);
  const sector = LISTING_SECTORS.find((s) => s === search.sector);
  const overview = tab === "overview";

  const team = overview || tab === "listings"
    ? await api<{ items: PublicTeamMember[] }>(`/v1/profiles/${key}/team`, { locale, revalidate: 60 })
        .then((r) => r.items).catch(() => [] as PublicTeamMember[])
    : [];
  // Only someone who chose to appear on the page can filter it; anything else shows every listing.
  const agent = tab === "listings" ? team.find((m) => m.user_id === search.agent) ?? null : null;
  const noListings: Page<Card> = { items: [], next_cursor: null };
  const noJobs: Page<Job> = { items: [], next_cursor: null };
  const noProjects = { items: [] as ProjectSummary[], total: 0 };
  const [listings, jobs, labels, projects] = await Promise.all([
    overview || tab === "listings"
      ? api<Page<Card>>(`/v1/profiles/${key}/listings`, {
          locale, revalidate: 60,
          query: { sector, exclude_sector: sector ? undefined : "jobs", agent: agent?.user_id, limit: overview ? 6 : 24 },
        }).catch(() => noListings)
      : Promise.resolve(noListings),
    overview || tab === "jobs"
      ? api<Page<Job>>(`/v1/profiles/${key}/jobs`, { locale, revalidate: 60, query: { limit: overview ? 3 : 50 } }).catch(() => noJobs)
      : Promise.resolve(noJobs),
    getCardLabels(),
    overview
      ? api<{ items: ProjectSummary[]; total: number }>("/v1/projects", { locale, query: { developer: p.handle ?? p.id, limit: 6 }, revalidate: 300 })
          .catch(() => noProjects)
      : Promise.resolve(noProjects),
  ]);
  const tabHref = (next: Tab, extra: Record<string, string> = {}): Href =>
    ({ pathname: `/u/${handle}`, query: { ...(next === "overview" ? {} : { tab: next }), ...extra } });
  const tabCount: Record<Tab, number | null> = { overview: null, listings: listingsCount, jobs: jobsCount, reviews: p.stats.review_count };

  return (
    <>
      <ProfileHeader p={p} actions={
        <div className="flex w-full flex-wrap items-start gap-3">
          <FollowButton handle={p.handle ?? p.id} next={`/u/${handle}`} followers={p.followers ?? 0} />
          <div className="min-w-[260px] flex-1">
            <RevealContact handle={p.handle ?? p.id} phone={p.contact.phone} whatsapp={p.contact.whatsapp} next={`/u/${handle}`} hint={p.phone_hint} />
          </div>
        </div>
      } />

      <nav aria-label={t("pageSections")} className="-mt-2 overflow-x-auto border-b border-line">
        <ul className="flex min-w-max gap-1">
          {TABS.map((x) => (
            <li key={x}>
              <Link href={tabHref(x)} scroll={false} aria-current={tab === x ? "page" : undefined}
                    className={`inline-flex h-12 items-center gap-2 border-b-2 px-4 text-[15px] font-semibold transition ${tab === x ? "border-cobalt text-ink" : "border-transparent text-ink-soft hover:text-ink"}`}>
                {t(`tab.${x}`)}
                {tabCount[x] != null && <span className="rounded-full bg-canvas px-2 py-0.5 text-xs tabular">{tabCount[x]}</span>}
              </Link>
            </li>
          ))}
        </ul>
      </nav>

      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_340px]">
        <section className="min-w-0 space-y-10">
          {overview && (
            <>
              <AboutCompany p={p} />
              {jobs.items.length > 0 && (
                <div>
                  <SectionTitle title={t("openJobs")}
                                more={jobsCount > jobs.items.length ? { href: tabHref("jobs"), label: t("seeAllJobs", { n: jobsCount }) } : undefined} />
                  <ul className="space-y-3">{jobs.items.map((j) => <JobRow key={j.id} job={j} locale={locale} />)}</ul>
                </div>
              )}
              {listings.items.length > 0 && (
                <div>
                  <SectionTitle title={t("latestListings")}
                                more={listingsCount > listings.items.length ? { href: tabHref("listings"), label: t("seeAllListings", { n: listingsCount }) } : undefined} />
                  <ListingGrid items={listings.items} locale={locale} labels={labels} />
                </div>
              )}
              {projects.items.length > 0 && (
                <div>
                  <SectionTitle title={tp("ourProjects")} more={projects.total > projects.items.length
                    ? { href: { pathname: "/projects", query: { developer: p.handle ?? p.id } }, label: tp("seeAllProjects", { n: projects.total }) } : undefined} />
                  <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
                    {projects.items.map((item) => <ProjectCard key={item.slug} p={item} locale={locale} showDeveloper={false} />)}
                  </div>
                </div>
              )}
              {team.length > 0 && <TeamList team={team} handle={handle} sector={undefined} agentId={null} />}
              {!jobs.items.length && !listings.items.length && <p className="panel p-8 text-center text-ink-soft">{t("nothingLiveYet")}</p>}
            </>
          )}

          {tab === "listings" && (
            <div className="space-y-8">
              {team.length > 0 && <TeamList team={team} handle={handle} sector={sector} agentId={agent?.user_id ?? null} />}
              <div>
                <div className="mb-4 flex flex-wrap items-center gap-2">
                  <h2 className="me-auto text-2xl font-bold">{t("listings")}</h2>
                  {[undefined, ...LISTING_SECTORS.filter((s) => counts[s])].map((s) => (
                    <Link key={s ?? "all"} scroll={false}
                          href={tabHref("listings", { ...(s ? { sector: s } : {}), ...(agent ? { agent: agent.user_id } : {}) })}
                          className={`chip ${sector === s ? "chip-on" : ""}`}>{s ? tsec(s) : t("all")}</Link>
                  ))}
                </div>
                {agent && (
                  <p className="mb-4 flex flex-wrap items-center gap-2 text-sm text-ink-soft">
                    {t("handledBy", { name: agent.name })}
                    <Link href={tabHref("listings", sector ? { sector } : {})} scroll={false} className="chip h-8"><X size={14} /> {t("showAll")}</Link>
                  </p>
                )}
                {listings.items.length ? <ListingGrid items={listings.items} locale={locale} labels={labels} />
                  : <p className="panel p-8 text-center text-ink-soft">{t("noListings")}</p>}
              </div>
            </div>
          )}

          {tab === "jobs" && (
            <div>
              <h2 className="mb-1 text-2xl font-bold">{t("openJobs")}</h2>
              <p className="mb-4 text-ink-soft" dir="auto">{t("jobsIntro", { name: p.name })}</p>
              {jobs.items.length ? <ul className="space-y-3">{jobs.items.map((j) => <JobRow key={j.id} job={j} locale={locale} />)}</ul>
                : <p className="panel p-8 text-center text-ink-soft">{t("noJobs")}</p>}
            </div>
          )}

          {tab === "reviews" && <ProfileReviews handle={p.handle ?? p.id} locale={locale} name={p.name} />}
        </section>

        <Aside p={p} showAbout={false} />
      </div>
    </>
  );
}

async function AboutCompany({ p }: { p: Profile }) {
  const t = await getTranslations("profile");
  const o = p.organization;
  const website = o?.website ?? null;
  const facts: { key: string; icon: ReactNode; label: string; value: ReactNode }[] = [];
  if (o?.industry) facts.push({ key: "industry", icon: <Factory size={16} />, label: t("industry"), value: o.industry });
  if (o?.employees_range) facts.push({ key: "size", icon: <UsersRound size={16} />, label: t("companySize"), value: t("employees", { range: o.employees_range }) });
  if (p.city) facts.push({ key: "city", icon: <MapPin size={16} />, label: t("headquarters"), value: p.city });
  if (o?.founded_year) facts.push({ key: "founded", icon: <CalendarDays size={16} />, label: t("founded"), value: String(o.founded_year) });
  if (website) {
    facts.push({ key: "web", icon: <Globe size={16} />, label: t("website"), value: (
      <a href={website} target="_blank" rel="noopener noreferrer nofollow" className="break-all font-semibold text-cobalt hover:underline" dir="ltr">
        {website.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "")}
      </a>
    ) });
  }
  if (o?.verified_domain) {
    facts.push({ key: "domain", icon: <BadgeCheck size={16} className="text-trust" />, label: t("verifiedDomain"), value: <span dir="ltr">{o.verified_domain}</span> });
  }
  if (o && o.team_size > 1) facts.push({ key: "team", icon: <Building2 size={16} />, label: t("team"), value: String(o.team_size) });
  if (p.languages.length) facts.push({ key: "lang", icon: <Languages size={16} />, label: t("languages"), value: p.languages.map((l) => l.toUpperCase()).join(", ") });
  if (o) facts.push({ key: "legal", icon: <IdCard size={16} />, label: t("legalName"), value: o.legal_name });
  return (
    <section aria-labelledby="about-title" className="panel space-y-5 p-5 sm:p-6">
      <h2 id="about-title" className="text-2xl font-bold">{t("about")}</h2>
      {p.bio ? <p className="whitespace-pre-line leading-relaxed text-ink-soft" dir="auto">{p.bio}</p>
        : <p className="text-ink-soft">{t("noAbout")}</p>}
      {facts.length > 0 && (
        <dl className="grid gap-x-6 gap-y-4 sm:grid-cols-2">
          {facts.map((f) => (
            <div key={f.key} className="flex gap-3">
              <span aria-hidden className="mt-0.5 text-ink-soft">{f.icon}</span>
              <div className="min-w-0">
                <dt className="text-sm text-ink-soft">{f.label}</dt>
                <dd className="font-medium" dir="auto">{f.value}</dd>
              </div>
            </div>
          ))}
        </dl>
      )}
    </section>
  );
}

function SectionTitle({ title, more }: { title: string; more?: { href: Href; label: string } }) {
  return (
    <div className="mb-3 flex flex-wrap items-baseline gap-2">
      <h2 className="me-auto text-2xl font-bold">{title}</h2>
      {more && <Link href={more.href} scroll={false} className="text-sm font-semibold text-cobalt hover:underline">{more.label}</Link>}
    </div>
  );
}

function ListingGrid({ items, locale, labels }: { items: Card[]; locale: string; labels: CardLabels }) {
  return (
    <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
      {items.map((item) => <div key={item.id} className={cardSpan(item)}><ListingCard item={item} locale={locale} labels={labels} /></div>)}
    </div>
  );
}

async function TeamList({ team, handle, sector, agentId }: {
  team: PublicTeamMember[]; handle: string; sector: string | undefined; agentId: string | null;
}) {
  const t = await getTranslations("profile");
  return (
    <div>
      <h2 className="mb-3 text-2xl font-bold">{t("ourTeam")}</h2>
      <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {team.map((m) => (
          <li key={m.user_id}>
            <Link href={{ pathname: `/u/${handle}`, query: { tab: "listings", ...(sector ? { sector } : {}), agent: m.user_id } }} scroll={false}
                  aria-current={agentId === m.user_id ? "true" : undefined}
                  className={`panel flex items-center gap-3 p-3 transition hover:border-ink/20 ${agentId === m.user_id ? "ring-2 ring-cobalt" : ""}`}>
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
  );
}

// --- a person (owner or broker): one page with their listings and reviews, as before ---------------------------

async function PersonPage({ p, handle, locale, search }: { p: Profile; handle: string; locale: string; search: Search }) {
  const t = await getTranslations("profile");
  const tsec = await getTranslations("sectors");
  const { sector } = search;
  const [listings, labels] = await Promise.all([
    api<Page<Card>>(`/v1/profiles/${encodeURIComponent(handle)}/listings`, { locale, query: { sector, limit: 24 }, revalidate: 60 })
      .catch((): Page<Card> => ({ items: [], next_cursor: null })),
    getCardLabels(),
  ]);
  return (
    <>
      <ProfileHeader p={p} actions={
        <div className="w-full min-w-[260px]">
          <RevealContact handle={p.handle ?? p.id} phone={p.contact.phone} whatsapp={p.contact.whatsapp} next={`/u/${handle}`} hint={p.phone_hint} />
        </div>
      } />
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_340px]">
        <section aria-labelledby="listings-title" className="min-w-0">
          <div className="mb-4 flex flex-wrap items-center gap-2">
            <h2 id="listings-title" className="me-auto text-2xl font-bold">{t("listings")}</h2>
            {[undefined, "real_estate", "vehicles", "jobs"].map((s) => (
              <Link key={s ?? "all"} href={{ pathname: `/u/${handle}`, query: s ? { sector: s } : {} }}
                    className={`chip ${sector === s ? "chip-on" : ""}`}>{s ? tsec(s) : t("all")}</Link>
            ))}
          </div>
          {listings.items.length ? <ListingGrid items={listings.items} locale={locale} labels={labels} />
            : <p className="panel p-8 text-center text-ink-soft">{t("noListings")}</p>}
          <div className="mt-10">
            <ProfileReviews handle={p.handle ?? p.id} locale={locale} name={p.name} />
          </div>
        </section>
        <Aside p={p} showAbout />
      </div>
    </>
  );
}

// --- the side column: about (people only; a business has it up front), licence, hours, map ---------------------

async function Aside({ p, showAbout }: { p: Profile; showAbout: boolean }) {
  const t = await getTranslations("profile");
  const hours = DAYS.filter((d) => p.opening_hours[d]?.length);
  return (
    <aside className="space-y-4">
      {showAbout && (p.bio || p.organization) && (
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
