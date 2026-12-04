"use client";

import { BedDouble, Fuel, Gauge, Heart, Maximize2, Settings2, Sparkles, Zap } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "@/i18n/routing";
import { formatMeasure, formatMoney, pick } from "@/lib/format";
import { mediaUrl } from "@/lib/media";
import type { ListingCard as Card, Tone } from "@/lib/types";
import { Avatar } from "./Avatar";
import { Countdown } from "./Countdown";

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
}

const ROTATE_MS = 3200;

/** Background colour of a tier sash or an add-on strip. Same in every theme so a level always looks like itself. */
export const TONE_BG: Record<Tone, string> = {
  blue: "bg-tier-blue", orange: "bg-tier-orange", red: "bg-tier-red", halo: "bg-ribbon-ink",
  ink: "bg-ribbon-ink", signal: "bg-signal", violet: "bg-ribbon-violet", teal: "bg-ribbon-teal", rose: "bg-ribbon-rose",
};
const TIER_RING: Record<string, string> = {
  blue: "ring-1 ring-tier-blue/35", orange: "ring-2 ring-tier-orange/55", red: "ring-2 ring-tier-red/65",
};

/** Halo listings take two columns in grids and a wider slot in rails. */
export function cardSpan(item: Card): string {
  return item.promo?.tier?.key === "halo" ? "sm:col-span-2" : "";
}

/**
 * Listing card. Photos rotate only while the card is on screen, pause on hover/focus, never run for
 * reduced-motion users. Paid levels show a corner sash (blue, orange, red); Halo gets the living
 * frame, a wide layout and its own seal. Add-on ribbons sit on the photo's edge; a flash deal shows
 * the new price, the old one struck through, and a live countdown.
 */
export function ListingCard({ item, locale, labels, priority = false }: {
  item: Card; locale: string; labels: CardLabels; priority?: boolean;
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
  const a = item.attributes;
  const facts: { icon: ReactNode; text: string }[] = [];
  if (typeof a.area_m2 === "number") facts.push({ icon: <Maximize2 size={14} />, text: formatMeasure(a.area_m2, "m2", locale) });
  if (typeof a.bedrooms === "number") facts.push({ icon: <BedDouble size={14} />, text: String(a.bedrooms) });
  if (typeof a.year === "number") facts.push({ icon: null, text: String(a.year) });
  if (typeof a.mileage_km === "number") facts.push({ icon: <Gauge size={14} />, text: formatMeasure(a.mileage_km, "km", locale) });
  if (typeof a.fuel_type === "string") facts.push({ icon: <Fuel size={14} />, text: cap(a.fuel_type) });
  if (typeof a.transmission === "string") facts.push({ icon: <Settings2 size={14} />, text: cap(a.transmission) });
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
                 className={`absolute inset-0 h-full w-full object-cover transition-opacity duration-700 ${i === index ? "opacity-100" : "opacity-0"}`} />
          ) : null,
        )
      ) : (
        <div className="flex h-full items-center justify-center font-[family-name:var(--font-display)] text-3xl font-bold text-ink/10">VENDII</div>
      )}
      <div className="pointer-events-none absolute inset-x-0 bottom-0 h-20 bg-gradient-to-t from-black/45 to-transparent" />

      {/* tier: a corner sash for Featured / Premium / Top; Halo has its own seal */}
      {tier && !halo && (
        <span className={`pointer-events-none absolute -start-10 top-5 w-40 -rotate-45 py-1 text-center text-[11px] font-bold tracking-wide text-white shadow-lg rtl:rotate-45 ${TONE_BG[tier.tone]}`}>
          {pick(tier.text, locale)}
        </span>
      )}
      {halo && (
        <span className="absolute start-3 top-3 inline-flex items-center gap-1.5 rounded-full bg-black/55 px-3 py-1.5 text-xs font-bold text-white backdrop-blur-md">
          <Sparkles size={14} className="text-signal" /> <span className="halo-text-on-dark">{labels.halo ?? "VENDII Halo"}</span>
        </span>
      )}
      <span className="absolute end-3 top-3 rounded-full bg-white/95 px-2.5 py-1 text-xs font-semibold text-[#182033]">
        {labels.tx[item.transaction_type]}
      </span>

      {/* add-on ribbons: strips that start at the photo's edge */}
      {ribbons.length > 0 && (
        <div className="absolute start-0 bottom-9 flex flex-col items-start gap-1">
          {ribbons.map((r) => (
            <span key={r.key} className={`rounded-e-full py-1 ps-3 pe-3.5 text-[12px] font-bold shadow-md ${TONE_BG[r.tone]} ${r.tone === "signal" ? "text-[#182033]" : "text-white"}`}>
              {pick(r.text, locale)}
            </span>
          ))}
        </div>
      )}

      {images.length > 1 && (
        <div className="absolute inset-x-0 bottom-2.5 flex justify-center gap-1.5" role="group"
             aria-label={labels.photoOf?.replace("{n}", String(index + 1)).replace("{total}", String(images.length))}>
          {images.slice(0, 6).map((_, i) => (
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
      <h3 className={`line-clamp-2 font-medium leading-snug ${halo ? "display text-[22px]" : "text-[15px]"}`}>{item.title}</h3>
      {item.location?.name && <p className="truncate text-sm text-ink-soft">{pick(item.location.name, locale)}</p>}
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
            <span className="ms-auto shrink-0 text-[12px] text-ink-soft">{labels.sellerType[s.type]}</span>
          )}
        </div>
      )}
    </div>
  );

  const card = (
    <Link
      ref={ref}
      href={`/l/${item.code}`}
      className={`group block h-full overflow-hidden rounded-[var(--radius-card)] bg-surface shadow-[var(--shadow-card)] outline-offset-4 transition-shadow hover:shadow-[var(--shadow-float)] ${tier && !halo ? TIER_RING[tier.tone] ?? "" : ""} ${halo ? "sm:grid sm:grid-cols-[1.35fr_1fr]" : ""}`}
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
      onFocus={() => setPaused(true)}
      onBlur={() => setPaused(false)}
    >
      {photo}
      {body}
    </Link>
  );
  return halo ? <div className="halo-frame h-full">{card}</div> : card;
}

function cap(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1).replace(/_/g, " ");
}

function hash(s: string): number {
  let h = 0;
  for (const c of s) h = (h * 33 + c.charCodeAt(0)) >>> 0;
  return h;
}
