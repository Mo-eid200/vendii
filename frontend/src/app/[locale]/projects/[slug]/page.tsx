import type { Metadata } from "next";
import { BadgeCheck, Building2, CalendarClock, Check, Hammer, Layers, MapPin } from "lucide-react";
import { notFound } from "next/navigation";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { MapView } from "@/components/MapView";
import { Gallery } from "@/components/listing/Gallery";
import { RevealContact } from "@/components/listing/ListingExtras";
import { Showcase } from "@/components/listing/Showcase";
import { Link, locales } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { formatMoney, intlLocale } from "@/lib/format";
import { bedroomsLabel, handoverQuarter, type ProjectPage } from "@/lib/projects";

const SITE = (process.env.NEXT_PUBLIC_SITE_URL || "").replace(/\/$/, "");
type Params = Promise<{ locale: string; slug: string }>;

async function load(slug: string, locale: string): Promise<ProjectPage> {
  if (!/^[a-z0-9]+(-[a-z0-9]+)*$/.test(slug) || slug.length > 80) notFound();
  try {
    return await api<ProjectPage>(`/v1/projects/${slug}`, { locale, revalidate: 120 });
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  }
}

export async function generateMetadata({ params }: { params: Params }): Promise<Metadata> {
  const { locale, slug } = await params;
  const p = await load(slug, locale);
  const t = await getTranslations({ locale, namespace: "projects" });
  const title = p.location ? t("metaProject", { name: p.name, place: p.location.name }) : p.name;
  const description = (p.summary ?? p.description ?? "").slice(0, 160) || t("metaDescription");
  const path = `/projects/${p.slug}`;
  return {
    title, description,
    alternates: {
      canonical: `/${locale}${path}`,
      languages: { ...Object.fromEntries(locales.map((l) => [l, `/${l}${path}`])), "x-default": `/sq${path}` },
    },
    openGraph: { title, description, type: "website", images: p.cover?.full ? [p.cover.full] : [] },
  };
}

export default async function ProjectDetail({ params }: { params: Params }) {
  const { locale, slug } = await params;
  setRequestLocale(locale);
  const p = await load(slug, locale);
  const t = await getTranslations("projects");
  const tp = await getTranslations("period");
  const q = handoverQuarter(p.handover_on);
  const price = p.price_from ? formatMoney(p.price_from, locale) : null;
  const beds = bedroomsLabel(p.bedrooms, t("studio"));
  const day = (iso: string) => new Intl.DateTimeFormat(intlLocale(locale), { day: "numeric", month: "long", year: "numeric" })
    .format(new Date(`${iso}T12:00:00Z`));
  const images = p.photos.filter((x) => x.card && x.full).map((x) => ({ id: x.id, card: x.card!, full: x.full! }));
  const facts: { label: string; value: string }[] = [
    { label: t("facts.stage"), value: t(`stage.${p.stage}`) },
    ...(p.stage === "completed" ? [] : q ? [{ label: t("facts.handover"), value: t("handoverQ", q) }] : []),
    ...(p.starts_on ? [{ label: t("facts.started"), value: day(p.starts_on) }] : []),
    ...(p.floors ? [{ label: t("facts.floors"), value: String(p.floors) }] : []),
    ...(p.units_total ? [{ label: t("facts.unitsTotal"), value: String(p.units_total) }] : []),
    ...(beds ? [{ label: t("facts.bedrooms"), value: beds }] : []),
  ];
  const kind = p.developer.kind === "developer" ? "developer" : "agency";

  const jsonLd = [
    {
      "@context": "https://schema.org", "@type": "ApartmentComplex", name: p.name,
      description: p.summary ?? undefined, url: `${SITE}/${locale}/projects/${p.slug}`,
      image: images.slice(0, 5).map((x) => x.full),
      address: p.address || p.location ? { "@type": "PostalAddress", streetAddress: p.address ?? undefined,
        addressLocality: p.location?.name, addressCountry: p.country_code } : undefined,
      geo: p.point ? { "@type": "GeoCoordinates", latitude: p.point.lat, longitude: p.point.lng } : undefined,
      numberOfAccommodationUnits: p.units_total ?? undefined,
      amenityFeature: p.amenities.map((a) => ({ "@type": "LocationFeatureSpecification", name: t(`amenity.${a}`), value: true })),
    },
    {
      "@context": "https://schema.org", "@type": "BreadcrumbList",
      itemListElement: [
        { "@type": "ListItem", position: 1, name: t("home"), item: `${SITE}/${locale}` },
        { "@type": "ListItem", position: 2, name: t("title"), item: `${SITE}/${locale}/projects` },
        { "@type": "ListItem", position: 3, name: p.name },
      ],
    },
  ];

  return (
    <div className="container-page py-6 sm:py-10">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }} />
      <nav aria-label={t("breadcrumb")} className="text-sm text-ink-soft">
        <ol className="flex flex-wrap items-center gap-1.5">
          <li><Link href="/" className="hover:text-ink">{t("home")}</Link></li>
          <li aria-hidden>›</li>
          <li><Link href="/projects" className="hover:text-ink">{t("title")}</Link></li>
          <li aria-hidden>›</li>
          <li aria-current="page" className="font-medium text-ink" dir="auto">{p.name}</li>
        </ol>
      </nav>

      <header className="mt-4 flex flex-wrap items-end gap-4">
        <div className="me-auto min-w-0">
          <span className={`inline-block rounded-full px-2.5 py-1 text-xs font-semibold ${
            p.stage === "completed" ? "bg-trust-tint text-trust" : p.stage === "planned" ? "bg-canvas text-ink" : "bg-cobalt-tint text-cobalt"}`}>
            {t(`stage.${p.stage}`)}
          </span>
          <h1 className="display mt-2 text-[30px] font-bold leading-tight sm:text-[42px]" dir="auto">{p.name}</h1>
          {(p.location || p.address) && (
            <p className="mt-1 flex items-center gap-1.5 text-ink-soft"><MapPin size={16} aria-hidden />
              <span dir="auto">{[p.address, p.location?.name].filter(Boolean).join(", ")}</span></p>
          )}
        </div>
        <div className="text-end">
          {price ? <p className="text-sm text-ink-soft">{t("from")} <span className="block text-3xl font-bold tabular text-ink">{price}</span></p>
            : <p className="text-ink-soft">{t("priceOnRequest")}</p>}
          {p.units_available > 0 && <a href="#units" className="text-sm font-semibold text-cobalt hover:underline">{t("unitsAvailable", { n: p.units_available })}</a>}
        </div>
      </header>

      {images.length > 0 && <div className="mt-6"><Gallery images={images} title={p.name} /></div>}

      <div className="mt-8 grid gap-10 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="min-w-0 space-y-10">
          <section aria-labelledby="facts">
            <h2 id="facts" className="sr-only">{t("factsTitle")}</h2>
            {p.stage !== "planned" && (
              <div className="panel mb-4 p-4">
                <div className="mb-2 flex items-center gap-2 text-sm font-semibold"><Hammer size={16} aria-hidden />
                  <span className="me-auto">{p.stage === "completed" ? t("built") : t("construction")}</span>
                  <span className="tabular">{p.progress}%</span></div>
                <div className="h-2.5 overflow-hidden rounded-full bg-canvas" role="progressbar" aria-valuenow={p.progress} aria-valuemin={0} aria-valuemax={100}
                     aria-label={t("progressLabel", { n: p.progress })}>
                  <div className="h-full rounded-full bg-cobalt" style={{ width: `${p.progress}%` }} />
                </div>
              </div>
            )}
            <dl className="grid gap-3 sm:grid-cols-3">
              {facts.map((f) => (
                <div key={f.label} className="panel p-4">
                  <dt className="text-sm text-ink-soft">{f.label}</dt>
                  <dd className="mt-1 text-lg font-semibold">{f.value}</dd>
                </div>
              ))}
            </dl>
          </section>

          {(p.summary || p.description) && (
            <section aria-labelledby="about">
              <h2 id="about" className="mb-3 text-xl font-bold">{t("about")}</h2>
              {p.summary && <p className="text-lg" dir="auto">{p.summary}</p>}
              {p.description && <p className="mt-3 whitespace-pre-line text-ink-soft" dir="auto" lang={p.original_locale}>{p.description}</p>}
            </section>
          )}

          {p.payment_plan.length > 0 && (
            <section aria-labelledby="plan">
              <h2 id="plan" className="mb-1 text-xl font-bold">{t("paymentPlan")}</h2>
              <p className="mb-4 text-sm text-ink-soft">{t("paymentPlanNote")}</p>
              <div className="flex h-3 overflow-hidden rounded-full" aria-hidden>
                {p.payment_plan.map((s, i) => (
                  <span key={i} style={{ width: `${s.percent}%`, opacity: 1 - i * (0.6 / Math.max(1, p.payment_plan.length - 1)) }}
                        className="h-full bg-cobalt first:rounded-s-full last:rounded-e-full [&:not(:last-child)]:border-e-2 [&:not(:last-child)]:border-surface" />
                ))}
              </div>
              <ol className="mt-4 divide-y divide-line">
                {p.payment_plan.map((s, i) => (
                  <li key={i} className="flex items-baseline gap-3 py-2.5">
                    <span className="w-14 shrink-0 text-xl font-bold tabular text-cobalt">{s.percent}%</span>
                    <span className="me-auto font-medium" dir="auto">{s.label}</span>
                    {s.when && <span className="text-sm text-ink-soft" dir="auto">{s.when}</span>}
                  </li>
                ))}
              </ol>
            </section>
          )}

          {p.amenities.length > 0 && (
            <section aria-labelledby="amenities">
              <h2 id="amenities" className="mb-3 text-xl font-bold">{t("amenities")}</h2>
              <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {p.amenities.map((a) => (
                  <li key={a} className="flex items-center gap-2"><Check size={16} className="text-trust" aria-hidden />{t(`amenity.${a}`)}</li>
                ))}
              </ul>
            </section>
          )}

          <Showcase showcase={{ video: p.video, tour: p.tour, floor_plans: [], viewings: { enabled: false, virtual: false } }} title={p.name} />

          <section aria-labelledby="units-title" id="units" className="scroll-mt-24">
            <h2 id="units-title" className="mb-3 text-xl font-bold">{t("units")}</h2>
            {p.units.length === 0 ? (
              <div className="panel p-6 text-center text-ink-soft">{t("noUnits")}</div>
            ) : (
              <ul className="panel divide-y divide-line overflow-hidden">
                {p.units.map((u) => (
                  <li key={u.code}>
                    <Link href={`/l/${u.code}`} className="flex items-center gap-3 p-3 transition hover:bg-ink/5">
                      <span className="h-14 w-20 shrink-0 overflow-hidden rounded-lg bg-canvas">
                        {/* eslint-disable-next-line @next/next/no-img-element -- sized variant from the media CDN */}
                        {u.photo ? <img src={u.photo} alt="" className="h-full w-full object-cover" loading="lazy" />
                          : <span className="flex h-full items-center justify-center text-ink-faint"><Building2 size={20} aria-hidden /></span>}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate font-semibold" dir="auto">{u.title}</span>
                        <span className="block text-sm text-ink-soft">
                          {[u.bedrooms != null ? (u.bedrooms === 0 ? t("studio") : t("bedroomsN", { n: u.bedrooms })) : null,
                            u.area_m2 != null ? `${u.area_m2} m²` : null].filter(Boolean).join(" · ")}
                        </span>
                      </span>
                      <span className="text-end">
                        <span className="block font-bold tabular">
                          {u.price ? formatMoney(u.price, locale) : t("priceOnRequest")}
                          {u.price?.period && u.price.period !== "once" ? <span className="text-sm font-medium text-ink-soft"> {tp(u.price.period)}</span> : null}
                        </span>
                        {u.status !== "active" && <span className="text-xs font-semibold text-signal">{t(`unitStatus.${u.status}`)}</span>}
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {p.updates.length > 0 && (
            <section aria-labelledby="updates">
              <h2 id="updates" className="mb-4 text-xl font-bold">{t("updates")}</h2>
              <ol className="relative space-y-6 border-s-2 border-line ps-6">
                {p.updates.map((u) => (
                  <li key={u.id} className="relative">
                    <span className="absolute -start-[31px] top-1 h-3.5 w-3.5 rounded-full border-2 border-surface bg-cobalt" aria-hidden />
                    <p className="text-sm text-ink-soft"><time dateTime={u.happened_on}>{day(u.happened_on)}</time>
                      {u.progress != null && <> · <span className="font-semibold text-ink">{u.progress}%</span></>}</p>
                    <h3 className="mt-0.5 font-semibold" dir="auto">{u.title}</h3>
                    {u.body && <p className="mt-1 whitespace-pre-line text-ink-soft" dir="auto">{u.body}</p>}
                    {u.photos.length > 0 && (
                      <div className="mt-2 flex gap-2 overflow-x-auto">
                        {u.photos.map((ph) => (
                          <a key={ph.id} href={ph.full ?? ph.card ?? "#"} target="_blank" rel="noopener noreferrer"
                             className="h-20 w-28 shrink-0 overflow-hidden rounded-lg bg-canvas">
                            {/* eslint-disable-next-line @next/next/no-img-element -- sized variant from the media CDN */}
                            <img src={ph.thumb ?? ph.card ?? ""} alt="" className="h-full w-full object-cover" loading="lazy" />
                          </a>
                        ))}
                      </div>
                    )}
                  </li>
                ))}
              </ol>
            </section>
          )}

          {p.point && (
            <section aria-labelledby="where">
              <h2 id="where" className="mb-3 text-xl font-bold">{t("where")}</h2>
              <MapView points={[{ lat: p.point.lat, lng: p.point.lng, precision: "exact", label: p.name }]} height={340} ariaLabel={t("mapOf", { name: p.name })} />
            </section>
          )}
        </div>

        <aside className="space-y-4 lg:sticky lg:top-24 lg:self-start">
          <div className="panel space-y-4 p-5">
            <p className="text-xs font-semibold uppercase tracking-wide text-ink-faint">{t(`by.${kind}`)}</p>
            <div className="flex items-center gap-3">
              <span className="flex h-14 w-14 shrink-0 items-center justify-center overflow-hidden rounded-xl bg-cobalt-tint text-xl font-bold text-cobalt">
                {/* eslint-disable-next-line @next/next/no-img-element -- sized variant from the media CDN */}
                {p.developer.logo ? <img src={p.developer.logo} alt="" className="h-full w-full object-cover" /> : p.developer.name[0]?.toUpperCase()}
              </span>
              <div className="min-w-0">
                <p className="flex items-center gap-1.5 font-bold"><span className="truncate" dir="auto">{p.developer.name}</span>
                  {p.developer.verified && <BadgeCheck size={16} className="shrink-0 text-trust" aria-label={t("verifiedDeveloper")} />}</p>
                {!!p.developer.other_projects && <p className="text-sm text-ink-soft">{t("otherProjects", { n: p.developer.other_projects })}</p>}
              </div>
            </div>
            {p.developer.handle && (
              <>
                <RevealContact handle={p.developer.handle} phone={!!p.developer.has_phone} whatsapp={!!p.developer.has_whatsapp}
                               next={`/projects/${p.slug}`} />
                <Link href={`/u/${p.developer.handle}`} className="btn-outline w-full">{t("seeProfile")}</Link>
              </>
            )}
          </div>
          <div className="panel space-y-2 p-5 text-sm">
            {p.stage !== "completed" && q && <p className="flex items-center gap-2"><CalendarClock size={16} className="text-ink-soft" aria-hidden />{t("handoverQ", q)}</p>}
            {p.floors && <p className="flex items-center gap-2"><Layers size={16} className="text-ink-soft" aria-hidden />{t("floorsN", { n: p.floors })}</p>}
            <p className="text-xs text-ink-faint">{t("disclaimer")}</p>
          </div>
        </aside>
      </div>
    </div>
  );
}
