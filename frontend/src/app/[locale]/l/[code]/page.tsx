import type { Metadata } from "next";
import { Check, Eye, KeyRound, MapPin, ShieldAlert, X, Zap } from "lucide-react";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { AdSlot, type Slot } from "@/components/AdSlot";
import { SUPERSEDED } from "@/lib/attributes";
import { Countdown } from "@/components/Countdown";
import { ListingActions } from "@/components/ListingActions";
import { RibbonTag, TierPill } from "@/components/PromoBadges";
import { Rail } from "@/components/Rail";
import { MapView } from "@/components/MapView";
import { Gallery } from "@/components/listing/Gallery";
import { ReportButton, RevealContact, ShareButton, ViewBeacon } from "@/components/listing/ListingExtras";
import { MapLinks, Nearby } from "@/components/listing/Nearby";
import { MortgageCalculator } from "@/components/listing/MortgageCalculator";
import { PriceHistory } from "@/components/listing/PriceHistory";
import { PriceInsight } from "@/components/listing/PriceInsight";
import { SellerCard } from "@/components/listing/SellerCard";
import { Showcase } from "@/components/listing/Showcase";
import { MediationPanel } from "@/components/listing/MediationPanel";
import { CarRentalPanel } from "@/components/listing/CarRentalPanel";
import { RentalPanel } from "@/components/listing/RentalPanel";
import { StayBox, StayPolicies, StayRooms } from "@/components/listing/StayPanel";
import { ViewingRequest } from "@/components/listing/ViewingRequest";
import { TrustBadges } from "@/components/TrustBadges";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { displayCode, formatMeasure, formatMoney, pick } from "@/lib/format";
import { crumbLabel, vehicleCrumbLabel } from "@/lib/landing";
import { perSquareMeter } from "@/lib/realEstate";
import type { ListingProject } from "@/lib/projects";
import { ProjectBanner } from "@/components/projects/ProjectBanner";
import type { PropertyPage } from "@/lib/stays";
import type { CategorySchema, Listing, ListingCard } from "@/lib/types";
import { getCardLabels } from "../../search/labels";

const SITE = process.env.NEXT_PUBLIC_SITE_URL ?? "";

async function load(code: string, locale: string): Promise<Listing> {
  try {
    return await api<Listing>(`/v1/l/${encodeURIComponent(code)}`, { locale, revalidate: 30 });
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  }
}

export async function generateMetadata({ params }: { params: Promise<{ locale: string; code: string }> }): Promise<Metadata> {
  const { locale, code } = await params;
  const l = await load(code, locale);
  const cover = l.media.find((m) => m.is_cover)?.urls.full_1600 ?? l.media[0]?.urls.full_1600;
  const description = (l.translated?.description ?? l.description).slice(0, 160);
  return {
    title: l.translated?.title ?? l.title,
    description,
    alternates: { canonical: `/${locale}/l/${l.public_code}` },
    openGraph: { title: l.title, description, images: cover ? [cover] : [], type: "website" },
  };
}

/** True when the seller picked only "No parking" (a single choice or a list holding just that). */
function noParking(v: unknown): boolean {
  return v === "none" || (Array.isArray(v) && v.length > 0 && v.every((x) => x === "none"));
}

export default async function ListingPage({ params }: { params: Promise<{ locale: string; code: string }> }) {
  const { locale, code } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("listing");
  const ttx = await getTranslations("tx");
  const tp = await getTranslations("period");
  const tg = await getTranslations("groups");
  const l = await load(code, locale);
  // All at once: one round trip to the API instead of two in a row.
  const [schema, similar, labels, detailSlots, project, stayPage] = await Promise.all([
    api<CategorySchema>(`/v1/catalog/categories/${l.category_id}/schema`, {
      query: { version: l.schema_version, transaction_type: l.transaction_type }, locale, revalidate: 3600,
    }).catch(() => null),
    api<{ items: ListingCard[] }>(`/v1/listings/${l.id}/similar`, { locale, revalidate: 300 }).catch(() => ({ items: [] })),
    getCardLabels(),
    api<{ slots: Slot[] }>("/v1/site/ads", { query: { page: "listing_detail", sector: l.sector_key }, locale, revalidate: 60 })
      .then((r) => r.slots).catch(() => [] as Slot[]),
    l.sector_key === "real_estate"
      ? api<{ project: ListingProject | null }>(`/v1/projects/by-listing/${l.public_code}`, { locale, revalidate: 300 })
          .then((r) => r.project).catch(() => null)
      : Promise.resolve(null),
    // A place to stay by the night with rooms set up books through Stays (rooms, rates, availability).
    l.sector_key === "real_estate" && l.transaction_type === "rent_short"
      ? api<PropertyPage>(`/v1/stays/${l.id}`, { locale, revalidate: 0 })
          .then((p) => (p.rooms.length > 0 ? p : null)).catch(() => null)
      : Promise.resolve(null),
  ]);
  const sidebarAd = detailSlots.find((x) => x.key === "listing.sidebar");
  const belowAd = detailSlots.find((x) => x.key === "listing.below_details");
  const tc = await getTranslations("card");
  const flash = l.promo?.flash && new Date(l.promo.flash.until).getTime() > Date.now() ? l.promo.flash : null;
  const tier = l.promo?.tier ?? null;
  const groups = schema?.ui_schema.by_transaction_type[l.transaction_type]?.groups ?? [];
  const price = formatMoney(l.price, locale);
  const title = l.translated?.title ?? l.title;
  const description = l.translated?.description ?? l.description;
  const vehicles = l.sector_key === "vehicles";
  const realEstate = l.sector_key === "real_estate";
  const url = `${SITE}/${locale}/l/${l.public_code}`;
  const tl = await getTranslations("landing");
  // Landing pages: /property/… for homes, /vehicles/… for vehicles.
  const crumbs = realEstate || vehicles ? l.breadcrumbs ?? [] : [];
  const crumbRoot = vehicles ? "vehicles" : "property";
  const tvl = await getTranslations("vehicleLanding");
  const crumbText = (c: (typeof crumbs)[number]) => (vehicles ? vehicleCrumbLabel(tvl, c) : crumbLabel(tl, c));
  const perM2 = flash ? null : perSquareMeter(l.price, l.attributes, l.category_path, l.transaction_type);
  const now = Date.now();

  const specGroups = groups
    .map((g) => ({
      key: g.key,
      rows: g.fields
        .filter((f) => l.attributes[f.key] !== undefined && l.attributes[f.key] !== null && !f.pii)
        // "Parking ✓" next to "Parking: Street parking" says the same thing twice: keep the richer one.
        .filter((f) => !(SUPERSEDED[f.key] && l.attributes[SUPERSEDED[f.key]!] != null))
        // "No parking" beside "Parking spaces: 1" contradicts itself: with no parking, the count isn't shown.
        .filter((f) => !(f.key === "parking_spaces" && noParking(l.attributes.parking_type)))
        .map((f) => {
          const v = l.attributes[f.key];
          let text: string | boolean;
          if (f.widget === "measure" && typeof v === "number") text = formatMeasure(v, f.unit ?? "", locale);
          else if (typeof v === "boolean") text = v;
          else if (Array.isArray(v)) text = v.map((x) => pick(f.options?.find((o) => o.value === x)?.label, locale) || String(x)).join(", ");
          else if (f.options) text = pick(f.options.find((o) => o.value === v)?.label, locale) || String(v);
          // A date field shows as a date in the reader's language ("5 Dec 2026"), never as 2026-12-05.
          else if (f.widget === "date" && typeof v === "string" && /^\d{4}-\d{2}-\d{2}$/.test(v))
            text = new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" }).format(new Date(`${v}T00:00:00Z`));
          else text = String(v);
          return { key: f.key, label: pick(f.label, locale), text };
        }),
    }))
    .filter((g) => g.rows.length);

  const photos = l.media
    .filter((m) => m.kind !== "video" && (m.status === "ready" || m.urls.card_640))
    .sort((a, b) => Number(b.is_cover) - Number(a.is_cover))
    .map((m) => ({ id: m.asset_id, card: m.urls.card_640 ?? m.urls.full_1600 ?? "", full: m.urls.full_1600 ?? m.urls.card_640 ?? "" }))
    .filter((m) => m.full);
  // The listing's own video plays after the photos (a linked YouTube/Vimeo tour stays in the showcase section).
  const clip = l.media.find((m) => m.kind === "video" && m.status === "ready" && m.urls.video);
  const images = clip && photos.length
    ? [...photos, { id: clip.asset_id, card: clip.urls.poster ?? photos[0]!.card, full: clip.urls.poster ?? "", video: clip.urls.video,
                    seconds: clip.duration_ms ? clip.duration_ms / 1000 : null }]
    : photos;

  // Structured data for search engines (never exact coordinates).
  const leaf = l.category_path.split(".").at(-1) ?? "";
  const homeType: Record<string, string> = {
    apartments: "Apartment", condos: "Apartment", studios: "Apartment", houses: "SingleFamilyResidence",
    villas: "SingleFamilyResidence", rooms: "Room",
  };
  const n = (k: string) => (typeof l.attributes[k] === "number" ? (l.attributes[k] as number) : undefined);
  const area = n("area_m2") ?? n("land_area_m2");
  const city = crumbs.find((c) => c.kind === "city")?.name;
  const jsonLd = {
    "@context": "https://schema.org",
    "@type": vehicles ? "Car" : realEstate ? homeType[leaf] ?? "Residence" : "Residence",
    name: l.title,
    description: l.description.slice(0, 500),
    url,
    image: photos.slice(0, 5).map((i) => i.full),
    offers: price ? { "@type": "Offer", price: (l.price.amount ?? 0) / 100, priceCurrency: l.price.currency, url } : undefined,
    ...(realEstate ? {
      floorSize: area ? { "@type": "QuantitativeValue", value: area, unitCode: "MTK" } : undefined,
      numberOfRooms: n("rooms") ?? n("bedrooms"),
      numberOfBedrooms: n("bedrooms"),
      numberOfBathroomsTotal: n("bathrooms"),
      address: { "@type": "PostalAddress", addressLocality: city ?? l.location?.name, addressCountry: l.location?.path?.split(".")[0]?.toUpperCase() || undefined },
    } : {}),
  };
  const breadcrumbLd = crumbs.length ? {
    "@context": "https://schema.org", "@type": "BreadcrumbList",
    itemListElement: [
      ...crumbs.map((c, i) => ({ "@type": "ListItem", position: i + 1, name: crumbText(c), item: `${SITE}/${locale}/${crumbRoot}/${c.path}` })),
      { "@type": "ListItem", position: crumbs.length + 1, name: title, item: url },
    ],
  } : null;

  return (
    <article className="container-page py-5 sm:py-8">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(breadcrumbLd ? [jsonLd, breadcrumbLd] : jsonLd).replace(/</g, "\\u003c") }} />
      {crumbs.length > 0 && (
        <nav aria-label={tl("breadcrumb")} className="mb-4 text-sm text-ink-soft">
          <ol className="flex flex-wrap items-center gap-x-1.5 gap-y-1">
            {crumbs.map((c, i) => (
              <li key={c.path} className="inline-flex items-center gap-1.5">
                {i > 0 && <span aria-hidden>›</span>}
                <Link href={`/${crumbRoot}/${c.path}`} className="hover:text-ink">{crumbText(c)}</Link>
              </li>
            ))}
          </ol>
        </nav>
      )}
      <ViewBeacon listingId={l.id} isOwner={l.is_owner} />
      <Gallery images={images} title={title} />

      <div className="mt-6 grid gap-8 lg:mt-8 lg:grid-cols-[minmax(0,1fr)_380px] lg:gap-12">
        <div className="min-w-0 space-y-10">
          <header>
            <div className="flex flex-wrap items-center gap-2">
              <span className="badge-quiet">{ttx(l.transaction_type)}</span>
              {tier && <TierPill tierKey={tier.key} tone={tier.tone} size="md" label={tier.key === "halo" ? tc("halo") : pick(tier.text, locale)} />}
              {(l.promo?.ribbons ?? []).map((r) => <RibbonTag key={r.key} tone={r.tone} label={pick(r.text, locale)} />)}
              <TrustBadges badges={l.listing_badges ?? []} compact />
              {l.views != null && l.views > 0 && (
                <span className="ms-auto inline-flex items-center gap-1.5 text-sm text-ink-soft"><Eye size={15} /> {t("views", { count: l.views })}</span>
              )}
            </div>
            <h1 className="mt-3 text-[30px] font-bold sm:text-[40px]">{title}</h1>
            <div className="mt-2 flex flex-wrap items-center gap-x-5 gap-y-1 text-ink-soft">
              {l.location && <p className="inline-flex items-center gap-1.5"><MapPin size={16} /> {l.location.name}</p>}
              <p className="inline-flex items-center gap-1.5 tabular" title={t("code")}>
                <KeyRound size={16} aria-hidden /> <span className="sr-only">{t("code")}</span>
                <span className="font-semibold text-ink">{displayCode(l.public_code)}</span>
              </p>
            </div>
            {l.translated && <p className="mt-2 text-xs text-ink-faint">{t("translated")}</p>}
            {project && <ProjectBanner project={project} />}
          </header>

          {specGroups.length > 0 && (
            <section aria-labelledby="specs" className="space-y-6">
              <h2 id="specs" className="text-2xl font-bold">{t("details")}</h2>
              {specGroups.map((g) => (
                <div key={g.key}>
                  {specGroups.length > 1 && <h3 className="mb-2 text-base font-semibold text-ink-soft">{g.key === "details" ? t("otherDetails") : tg.has(g.key) ? tg(g.key) : g.key}</h3>}
                  <dl className="grid grid-cols-1 gap-x-8 sm:grid-cols-2">
                    {g.rows.map((r) => (
                      <div key={r.key} className="flex items-center justify-between gap-4 border-b border-line py-3">
                        <dt className="text-ink-soft">{r.label}</dt>
                        <dd className="text-end font-semibold">
                          {typeof r.text === "boolean"
                            ? r.text ? <Check size={18} className="inline text-trust" aria-label={t("yes")} /> : <X size={18} className="inline text-ink-faint" aria-label={t("no")} />
                            : r.text}
                        </dd>
                      </div>
                    ))}
                  </dl>
                </div>
              ))}
            </section>
          )}

          {description && (
            <section aria-labelledby="desc">
              <h2 id="desc" className="mb-3 text-2xl font-bold">{t("description")}</h2>
              <p className="max-w-[70ch] whitespace-pre-line leading-relaxed text-ink" dir="auto">{description}</p>
            </section>
          )}

          {stayPage && <div className="go-stay space-y-10"><Suspense fallback={<div className="skeleton h-96" />}><StayRooms page={stayPage} isOwner={l.is_owner} /></Suspense><StayPolicies page={stayPage} /></div>}

          {(realEstate || vehicles) && <Showcase showcase={l.showcase} title={title} />}

          {l.location?.lat != null && l.location.lng != null && (
            <section aria-labelledby="where">
              <h2 id="where" className="mb-1 text-2xl font-bold">{vehicles ? t("inspectionLocation") : t("location")}</h2>
              <p className="mb-4 text-sm text-ink-soft">
                {l.location.precision === "exact" ? l.location.name : vehicles ? t("inspectionApprox") : t("approximate")}
              </p>
              {l.location.precision === "exact" && (l.location.address?.street || l.location.address?.building) && (
                <p className="mb-3 inline-flex items-center gap-1.5 text-sm font-medium" dir="auto">
                  <MapPin size={15} className="text-cobalt" />
                  {[l.location.address?.street, l.location.address?.building].filter(Boolean).join(", ")}
                </p>
              )}
              <MapView ariaLabel={vehicles ? t("inspectionLocation") : t("location")}
                       points={[{ lat: l.location.lat, lng: l.location.lng, precision: l.location.precision }]} />
              <MapLinks lat={l.location.lat} lng={l.location.lng} />
              {l.sector_key === "real_estate" && <Nearby listingId={l.id} />}
            </section>
          )}

          {belowAd && <AdSlot slot={belowAd} />}
          {/* Kept out of the sticky price card's column, so nothing slides over it while scrolling. */}
          <div className="flex gap-3 rounded-[var(--radius-card)] bg-signal-tint p-4 text-sm leading-relaxed">
            <ShieldAlert size={20} className="shrink-0 text-ink" aria-hidden />
            <p>{t(`safetyFor.${l.sector_key === "jobs" ? "jobs" : vehicles ? "vehicles" : "homes"}`)}</p>
          </div>
          <div className="px-1"><ReportButton listingId={l.id} /></div>
          {sidebarAd && <div className="max-w-md"><AdSlot slot={sidebarAd} /></div>}
          {(realEstate || vehicles) && l.price_history && <PriceHistory history={l.price_history} locale={locale} now={now} />}
          <PriceInsight listingId={l.id} />
          {(realEstate || vehicles) && l.transaction_type === "sale" && l.price.amount && l.price.currency && (
            <MortgageCalculator price={l.price.amount} currency={l.price.currency} kind={vehicles ? "car" : "home"} />
          )}
        </div>

        <aside className="space-y-4">
          <div className="card space-y-5 p-6 lg:sticky lg:top-24 lg:z-10">
            <div>
              {flash && (
                <p className="mb-2 inline-flex items-center gap-1.5 rounded-full bg-signal px-3 py-1 text-sm font-bold text-[#182033]">
                  <Zap size={14} fill="currentColor" /> {tc("flash")} <span className="font-semibold opacity-80">{tc("endsIn")}</span>
                  <Countdown until={flash.until} />
                </p>
              )}
              {flash && <p className="text-lg text-ink-faint tabular"><s>{price}</s></p>}
              <p className={`display text-[34px] font-bold tabular ${flash ? "text-danger" : ""}`}>{flash ? formatMoney({ amount: flash.price_amount, currency: flash.currency }, locale) : price ?? t("priceOnRequest")}
                {price && l.price.period && l.price.period !== "once" && <span className="text-lg font-medium text-ink-soft"> {tp(l.price.period)}</span>}
              </p>
              {perM2 && <p className="text-sm text-ink-soft tabular">{t("perM2", { v: formatMoney({ amount: perM2, currency: l.price.currency }, locale) ?? "" })}</p>}
              {l.price.negotiable && price && <p className="text-sm text-ink-soft">{t("negotiable")}</p>}
            </div>
            <ListingActions listing={l} />
            {stayPage && <div className="go-stay"><Suspense fallback={<div className="skeleton h-64" />}><StayBox page={stayPage} isOwner={l.is_owner} /></Suspense></div>}
            {realEstate && l.transaction_type.startsWith("rent") && !stayPage && <RentalPanel listingId={l.id} code={l.public_code} />}
            {vehicles && l.transaction_type.startsWith("rent") && <div className="go-car"><CarRentalPanel listingId={l.id} code={l.public_code} /></div>}
            {(realEstate || vehicles) && !stayPage && l.showcase?.viewings.enabled !== false && (
              <ViewingRequest listingId={l.id} code={l.public_code} vehicle={vehicles} />
            )}
            {realEstate && (l.transaction_type === "sale" || l.transaction_type === "rent_long") && <MediationPanel listingId={l.id} code={l.public_code} />}
            {!l.is_owner && (
              <RevealContact handle={l.seller.handle ?? l.seller.id} phone={l.contact_options.phone}
                             whatsapp={l.contact_options.whatsapp} next={`/l/${l.public_code}`} hint={l.phone_hint} />
            )}
            <div className="border-t border-line pt-5"><SellerCard seller={l.seller} /></div>
            <ShareButton title={title} url={url} />
          </div>
        </aside>
      </div>

      <Rail id="similar" bare title={t("similar")} items={similar.items} locale={locale} labels={labels} />
    </article>
  );
}
