"use client";

import { BadgeCheck, BedDouble, Box, Building2, Eye, Fuel, Gauge, Heart, KeyRound, Maximize2, PlayCircle, Settings2, TrendingDown, Zap } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "@/i18n/routing";
import { displayCode, formatMeasure, formatMoney, pick } from "@/lib/format";
import { perSquareMeter, recentDrop } from "@/lib/realEstate";
import { mediaUrl } from "@/lib/media";
import type { ListingCard as Card } from "@/lib/types";
import { TONE_BG } from "@/lib/promo";
import { Avatar } from "./Avatar";
import { Countdown } from "./Countdown";
import { RibbonTag, TierPill, ToneRail } from "./PromoBadges";

export interface CardLabels {
  tx: Record<string, string>;
  period: Record<string, string>;
  priceOnRequest: string;
  promoted?: string;
  photoOf?: string;          // template: "Photo {n} of {total}"
  verified?: string;
  sellerType?: Record<string, string>;
  flash?: string;            // "Flash deal"
  endsIn?: string;           // "Ends in"
  halo?: string;             // "VENDII Halo"
  views?: string;            // template: "{n} views"
  viewsOne?: string;         // template for exactly one view
  also?: string;             // template: "+# more sellers"
  reduced?: string;          // template: "Reduced {pct}%"
  perM2?: string;            // template: "{v}/m²"
  tour?: string;             // "3D tour"
  video?: string;            // "Video"
  verifiedListing?: string;  // "Verified"
  rented?: string;           // "Rented"
  newBuild?: string;         // "New build"
  fuel?: Record<string, string>;     // fuel type values in the reader's language ("hybrid" → "هجين")
  gearbox?: Record<string, string>;  // transmission values in the reader's language
}

const ROTATE_MS = 3200;

const TIER_RING: Record<string, string> = {
  blue: "ring-1 ring-tier-blue/40", orange: "ring-1 ring-tier-orange/60", red: "ring-2 ring-tier-red/55",
};


/**
 * Listing card. Photos rotate only while the card is on screen, pause on hover/focus, never run for
 * reduced-motion users. Paid levels get a light-rail on the top edge and a glass pill (blue, orange, red);
 * Halo gets the living frame and a wide layout. Add-on tags glow in their own colour on the photo; a flash deal shows
 * the new price, the old one struck through, and a live countdown.
 */
export function ListingCard({ item, locale, labels, priority = false, copy = false }: {
  item: Card; locale: string; labels: CardLabels; priority?: boolean;
  /** A looping row's repeat of a card already on the page: still opens the listing on click, but is skipped by
   *  the keyboard (screen readers skip it through the row's aria-hidden). */
  copy?: boolean;
}) {
  const images = (item.images?.length ? item.images : item.cover ? [item.cover] : [])
    .map((i) => mediaUrl("url" in i && typeof i.url === "string" ? i.url : i.key))
    .filter((u): u is string => Boolean(u));
  const [index, setIndex] = useState(0);
  const [visible, setVisible] = useState(false);
  const [paused, setPaused] = useState(false);
  const [loaded, setLoaded] = useState<Set<number>>(new Set([0]));
  const ref = useRef<HTMLAnchorElement>(null);
  const promo = item.promo ?? null;
  const tier = promo?.tier ?? null;
  const halo = tier?.key === "halo";

  useEffect(() => {
    const el = ref.current;
    if (!el || images.length < 2) return;
    const io = new IntersectionObserver(([e]) => setVisible(Boolean(e?.isIntersecting && e.intersectionRatio > 0.5)),
      { threshold: [0, 0.5, 1] });
    io.observe(el);
    return () => io.disconnect();
  }, [images.length]);

  useEffect(() => {
    if (!visible || paused || images.length < 2) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const offset = (hash(item.id) % 1400) + 600;
    let timer: ReturnType<typeof setTimeout>;
    const tick = () => {
      setIndex((i) => {
        const next = (i + 1) % images.length;
        setLoaded((s) => (s.has(next) ? s : new Set(s).add(next)));
        return next;
      });
      timer = setTimeout(tick, halo ? ROTATE_MS - 600 : ROTATE_MS);
    };
    timer = setTimeout(tick, offset);
    return () => clearTimeout(timer);
  }, [visible, paused, images.length, item.id, halo]);

  const flash = promo?.flash && new Date(promo.flash.until).getTime() > Date.now() ? promo.flash : null;
  const price = flash
    ? formatMoney({ amount: flash.price_amount, currency: flash.currency }, locale)
    : formatMoney(item.price, locale);
  const was = flash ? formatMoney({ amount: flash.original_amount, currency: flash.currency }, locale) : null;
  // Rendered on the server and again in the browser: the 30-day window is judged from the listing's own date,
  // so both agree; a card that crosses the line between renders simply loses its chip on the next visit.
  const [now] = useState(() => Date.now());
  const drop = flash ? null : recentDrop(item.price_drop, now, item.price.amount);
  const perM2 = flash ? null : perSquareMeter(item.price, item.attributes, item.category_path ?? "", item.transaction_type);
  const perM2Text = perM2 ? formatMoney({ amount: perM2, currency: item.price.currency }, locale) : null;
  const a = item.attributes;
  const facts: { icon: ReactNode; text: string }[] = [];
  if (typeof a.area_m2 === "number") facts.push({ icon: <Maximize2 size={14} />, text: formatMeasure(a.area_m2, "m2", locale) });
  if (typeof a.bedrooms === "number") facts.push({ icon: <BedDouble size={14} />, text: String(a.bedrooms) });
  if (typeof a.year === "number") facts.push({ icon: null, text: String(a.year) });
  if (typeof a.mileage_km === "number") facts.push({ icon: <Gauge size={14} />, text: formatMeasure(a.mileage_km, "km", locale) });
  if (typeof a.fuel_type === "string") facts.push({ icon: <Fuel size={14} />, text: labels.fuel?.[a.fuel_type] ?? cap(a.fuel_type) });
  if (typeof a.transmission === "string") facts.push({ icon: <Settings2 size={14} />, text: labels.gearbox?.[a.transmission] ?? cap(a.transmission) });
  const s = item.seller;
  const verified = Boolean(s?.badges?.some((b) => b === "business_verified" || b === "id_verified" || b === "trusted_seller"));
  const ribbons = (promo?.ribbons ?? []).slice(0, 2);

  const photo = (
    <div className={`relative overflow-hidden bg-line ${halo ? "aspect-[4/3] sm:aspect-auto sm:h-full sm:min-h-[300px]" : "aspect-[4/3]"}`}>
      {images.length ? (
        images.map((src, i) =>
          loaded.has(i) ? (
            // eslint-disable-next-line @next/next/no-img-element -- sized webp variants from the media worker
            <img key={src} src={src} alt="" loading={priority && i === 0 ? "eager" : "lazy"} decoding="async"
                 className={`drift absolute inset-0 h-full w-full object-cover ${i === index ? "opacity-100" : "opacity-0"}`} />
          ) : null,
        )
      ) : (
        <div className="flex h-full items-center justify-center font-[family-name:var(--font-display)] text-3xl font-bold text-ink/10">VENDII</div>
      )}
      <div className="pointer-events-none absolute inset-x-0 bottom-0 h-20 bg-gradient-to-t from-black/45 to-transparent" />

      {/* level: frosted pill with a gradient icon chip (Halo included) */}
      {tier && (
        <span className="absolute start-3 top-3">
          <TierPill tierKey={tier.key} tone={tier.tone} label={halo ? (labels.halo ?? "VENDII Halo") : pick(tier.text, locale)} />
        </span>
      )}
      <span className="absolute end-3 top-3 rounded-full bg-white/95 px-2.5 py-1 text-xs font-semibold text-[#182033]">
        {labels.tx[item.transaction_type]}
      </span>

      {/* property extras: checked by our staff, a 3D tour or a video to watch before visiting */}
      {(item.showcase?.tour || item.showcase?.video || item.verified || item.project || item.rented_until) && (
        <div className="absolute end-3 top-11 flex flex-col items-end gap-1">
          {item.rented_until && (
            <span className="inline-flex items-center gap-1 rounded-full bg-signal px-2 py-0.5 text-[11px] font-bold text-[#182033]">
              <KeyRound size={12} aria-hidden /> {labels.rented ?? "Rented"}
            </span>
          )}
          {item.project && (
            <span className="inline-flex items-center gap-1 rounded-full bg-black/60 px-2 py-0.5 text-[11px] font-semibold text-white backdrop-blur-sm"
                  title={item.project.name}>
              <Building2 size={12} aria-hidden /> {labels.newBuild ?? "New build"}
            </span>
          )}
          {item.verified && (
            <span className="inline-flex items-center gap-1 rounded-full bg-black/60 px-2 py-0.5 text-[11px] font-semibold text-white backdrop-blur-sm">
              <BadgeCheck size={12} className="text-[#4ccaa2]" aria-hidden /> {labels.verifiedListing ?? "Verified"}
            </span>
          )}
          {item.showcase?.tour && (
            <span className="inline-flex items-center gap-1 rounded-full bg-black/60 px-2 py-0.5 text-[11px] font-semibold text-white backdrop-blur-sm">
              <Box size={12} aria-hidden /> {labels.tour ?? "3D"}
            </span>
          )}
          {item.showcase?.video && (
            <span className="inline-flex items-center gap-1 rounded-full bg-black/60 px-2 py-0.5 text-[11px] font-semibold text-white backdrop-blur-sm">
              <PlayCircle size={12} aria-hidden /> {labels.video ?? "Video"}
            </span>
          )}
        </div>
      )}

      {/* add-on tags: glowing gradient labels above the photo dots */}
      {ribbons.length > 0 && (
        <div className="absolute start-3 bottom-8 flex flex-wrap items-center gap-1.5">
          {ribbons.map((r) => <RibbonTag key={r.key} tone={r.tone} label={pick(r.text, locale)} />)}
        </div>
      )}

      {images.length > 1 && (
        <div className="absolute inset-x-0 bottom-2.5 flex justify-center gap-1.5" role="group"
             aria-label={labels.photoOf?.replace("{n}", String(index + 1)).replace("{total}", String(images.length))}>
          {images.slice(0, 8).map((_, i) => (
            <button key={i} type="button" tabIndex={-1} aria-hidden
                    onClick={(e) => { e.preventDefault(); setLoaded((st) => new Set(st).add(i)); setIndex(i); }}
                    className={`h-1.5 rounded-full bg-white transition-all ${i === index ? "w-5 opacity-100" : "w-1.5 opacity-60"}`} />
          ))}
        </div>
      )}
    </div>
  );

  const body = (
    <div className={`space-y-1.5 ${halo ? "p-5 sm:p-6 sm:flex sm:flex-col sm:justify-center" : "p-4"}`}>
      {flash && (
        <p className="inline-flex items-center gap-1.5 rounded-full bg-signal px-2.5 py-1 text-xs font-bold text-[#182033]">
          <Zap size={13} fill="currentColor" /> {labels.flash ?? "Flash"} <span className="font-semibold opacity-80">{labels.endsIn}</span>
          <Countdown until={flash.until} />
        </p>
      )}
      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
        <span className={`font-bold tabular ${halo ? "text-[26px]" : "text-[19px]"} ${flash ? "text-danger" : ""}`}>{price ?? labels.priceOnRequest}</span>
        {was && <s className="text-sm text-ink-faint tabular">{was}</s>}
        {!flash && price && item.price.period && item.price.period !== "once" && (
          <span className="text-sm text-ink-soft">{labels.period[item.price.period]}</span>
        )}
        <Heart size={18} className="ms-auto text-ink-faint transition-colors group-hover:text-ink-soft" aria-hidden />
      </div>
      {(drop || perM2Text) && (
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[12.5px] text-ink-soft">
          {drop && (
            <span className="inline-flex items-center gap-1 rounded-full bg-trust-tint px-2 py-0.5 font-semibold text-trust">
              <TrendingDown size={13} aria-hidden /> {labels.reduced?.replace("{pct}", String(drop)) ?? `-${drop}%`}
            </span>
          )}
          {perM2Text && <span className="tabular">{labels.perM2?.replace("{v}", perM2Text) ?? `${perM2Text}/m²`}</span>}
        </p>
      )}
      <h3 className={`line-clamp-2 font-medium leading-snug ${halo ? "display text-[22px]" : "text-[15px]"}`}>{item.title}</h3>
      {item.summary && <p className="line-clamp-2 text-[13px] leading-snug text-ink-soft" dir="auto">{item.summary}</p>}
      {(item.location?.name || item.code || item.also) && (
        <p className="flex items-center gap-2 text-sm text-ink-soft">
          {item.location?.name && <span className="min-w-0 truncate">{pick(item.location.name, locale)}</span>}
          {item.also ? <span className="shrink-0 rounded-md bg-cobalt-tint px-1.5 py-0.5 text-[11px] font-semibold text-cobalt">{labels.also?.replace("#", String(item.also)) ?? `+${item.also}`}</span> : null}
          {item.code && <span className="ms-auto shrink-0 rounded-md bg-canvas px-1.5 py-0.5 text-[11px] font-semibold tracking-wide text-ink-faint tabular">{displayCode(item.code)}</span>}
        </p>
      )}
      {facts.length > 0 && (
        <ul className="flex flex-wrap gap-x-3 gap-y-1 pt-0.5 text-[13px] text-ink-soft">
          {facts.slice(0, halo ? 6 : 4).map((f, i) => (
            <li key={i} className="inline-flex items-center gap-1">{f.icon}{f.text}</li>
          ))}
        </ul>
      )}
      {s && (
        <div className="mt-2 flex items-center gap-2 border-t border-line pt-3">
          <Avatar name={s.name} images={{ small: mediaUrl(s.avatar_key) }} type={s.type} size={halo ? "sm" : "xs"} verified={verified} />
          <span className="min-w-0 truncate text-[13px] font-medium">{s.name}</span>
          {s.type && s.type !== "private" && labels.sellerType?.[s.type] && (
            <span className="shrink-0 rounded-full bg-canvas px-2 py-0.5 text-[11px] font-medium text-ink-soft">{labels.sellerType[s.type]}</span>
          )}
          {typeof item.views === "number" && item.views > 0 && (
            <span className="ms-auto inline-flex shrink-0 items-center gap-1 text-[12px] tabular-nums text-ink-faint"
                  aria-label={(item.views === 1 ? labels.viewsOne ?? labels.views : labels.views)?.replace("{n}", String(item.views))}>
              <Eye size={13} aria-hidden /> {compact(item.views, locale)}
            </span>
          )}
        </div>
      )}
    </div>
  );

  const card = (
    <Link
      ref={ref}
      href={`/l/${item.code}`}
      tabIndex={copy ? -1 : undefined}
      className={`lift group relative block h-full cursor-pointer overflow-hidden rounded-[var(--radius-card)] bg-surface shadow-[var(--shadow-card)] outline-offset-4 ${tier && !halo ? TIER_RING[tier.tone] ?? "" : ""} ${halo ? "sm:grid sm:grid-cols-[1.35fr_1fr]" : ""}`}
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
      onFocus={() => setPaused(true)}
      onBlur={() => setPaused(false)}
    >
      {tier && !halo && <ToneRail tone={tier.tone} />}
      {photo}
      {body}
    </Link>
  );
  return halo ? <div className="halo-frame h-full">{card}</div> : card;
}

function compact(n: number, locale: string): string {
  try { return new Intl.NumberFormat(locale, { notation: "compact", maximumFractionDigits: 1 }).format(n); } catch { return String(n); }
}

function cap(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1).replace(/_/g, " ");
}

function hash(s: string): number {
  let h = 0;
  for (const c of s) h = (h * 33 + c.charCodeAt(0)) >>> 0;
  return h;
}
