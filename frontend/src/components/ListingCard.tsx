"use client";

import { BedDouble, Fuel, Gauge, Heart, Maximize2, Settings2 } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "@/i18n/routing";
import { formatMeasure, formatMoney, pick } from "@/lib/format";
import { mediaUrl } from "@/lib/media";
import type { ListingCard as Card } from "@/lib/types";
import { Avatar } from "./Avatar";

export interface CardLabels {
  tx: Record<string, string>;
  period: Record<string, string>;
  priceOnRequest: string;
  promoted?: string;
  photoOf?: string;          // "Photo {n} of {total}"
  verified?: string;
  sellerType?: Record<string, string>;
}

const ROTATE_MS = 3200;

/**
 * Listing card. Photos rotate on their own only while the card is on screen, stop on hover/focus
 * (so people can look), never run for reduced-motion users, and can be stepped by tapping the dots.
 * Each card starts at a different moment so a rail never flips in lockstep.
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

  useEffect(() => {
    const el = ref.current;
    if (!el || images.length < 2) return;
    const io = new IntersectionObserver(([e]) => setVisible(Boolean(e?.isIntersecting && e.intersectionRatio > 0.6)),
      { threshold: [0, 0.6, 1] });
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
      timer = setTimeout(tick, ROTATE_MS);
    };
    timer = setTimeout(tick, offset);
    return () => clearTimeout(timer);
  }, [visible, paused, images.length, item.id]);

  const price = formatMoney(item.price, locale);
  const a = item.attributes;
  const facts: { icon: ReactNode; text: string }[] = [];
  if (typeof a.area_m2 === "number") facts.push({ icon: <Maximize2 size={14} />, text: formatMeasure(a.area_m2, "m2", locale) });
  if (typeof a.bedrooms === "number") facts.push({ icon: <BedDouble size={14} />, text: String(a.bedrooms) });
  if (typeof a.year === "number") facts.push({ icon: null, text: String(a.year) });
  if (typeof a.mileage_km === "number") facts.push({ icon: <Gauge size={14} />, text: formatMeasure(a.mileage_km, "km", locale) });
  if (typeof a.fuel_type === "string") facts.push({ icon: <Fuel size={14} />, text: cap(a.fuel_type) });
  if (typeof a.transmission === "string") facts.push({ icon: <Settings2 size={14} />, text: cap(a.transmission) });
  const s = item.seller;
  const promoted = item.promotion_level >= 2;
  const verified = Boolean(s?.badges?.some((b) => b === "business_verified" || b === "id_verified" || b === "trusted_seller"));

  return (
    <Link
      ref={ref}
      href={`/l/${item.code}`}
      className="group block overflow-hidden rounded-[var(--radius-card)] bg-surface shadow-[var(--shadow-card)] outline-offset-4 transition-shadow hover:shadow-[var(--shadow-float)]"
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
      onFocus={() => setPaused(true)}
      onBlur={() => setPaused(false)}
    >
      <div className="relative aspect-[4/3] overflow-hidden bg-line">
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
        <div className="pointer-events-none absolute inset-x-0 bottom-0 h-16 bg-gradient-to-t from-black/35 to-transparent" />
        <span className="absolute start-3 top-3 rounded-full bg-white/95 px-2.5 py-1 text-xs font-semibold text-ink">
          {labels.tx[item.transaction_type]}
        </span>
        {promoted && <span className="badge-promo absolute end-3 top-3 h-6 px-2 text-xs">{labels.promoted ?? "Ad"}</span>}
        {images.length > 1 && (
          <div className="absolute inset-x-0 bottom-2.5 flex justify-center gap-1.5" role="group"
               aria-label={labels.photoOf?.replace("{n}", String(index + 1)).replace("{total}", String(images.length))}>
            {images.slice(0, 6).map((_, i) => (
              <button
                key={i}
                type="button"
                tabIndex={-1}
                aria-hidden
                onClick={(e) => {
                  e.preventDefault();
                  setLoaded((s) => new Set(s).add(i));
                  setIndex(i);
                }}
                className={`h-1.5 rounded-full bg-white transition-all ${i === index ? "w-5 opacity-100" : "w-1.5 opacity-60"}`}
              />
            ))}
          </div>
        )}
      </div>
      <div className="space-y-1.5 p-4">
        <div className="flex items-baseline gap-1">
          <span className="text-[19px] font-bold tabular">{price ?? labels.priceOnRequest}</span>
          {price && item.price.period && item.price.period !== "once" && (
            <span className="text-sm text-ink-soft">{labels.period[item.price.period]}</span>
          )}
          <Heart size={18} className="ms-auto text-ink-faint transition-colors group-hover:text-ink-soft" aria-hidden />
        </div>
        <h3 className="line-clamp-2 text-[15px] font-medium leading-snug">{item.title}</h3>
        {item.location?.name && <p className="truncate text-sm text-ink-soft">{pick(item.location.name, locale)}</p>}
        {facts.length > 0 && (
          <ul className="flex flex-wrap gap-x-3 gap-y-1 pt-0.5 text-[13px] text-ink-soft">
            {facts.slice(0, 4).map((f, i) => (
              <li key={i} className="inline-flex items-center gap-1">{f.icon}{f.text}</li>
            ))}
          </ul>
        )}
        {s && (
          <div className="flex items-center gap-2 border-t border-line pt-3 mt-2">
            <Avatar name={s.name} images={{ small: mediaUrl(s.avatar_key) }} type={s.type} size="xs" verified={verified} />
            <span className="min-w-0 truncate text-[13px] font-medium">{s.name}</span>
            {s.type && s.type !== "private" && labels.sellerType?.[s.type] && (
              <span className="ms-auto shrink-0 text-[12px] text-ink-soft">{labels.sellerType[s.type]}</span>
            )}
          </div>
        )}
      </div>
    </Link>
  );
}

function cap(s: string): string {
  return s.charAt(0).toUpperCase() + s.slice(1).replace(/_/g, " ");
}

function hash(s: string): number {
  let h = 0;
  for (const c of s) h = (h * 33 + c.charCodeAt(0)) >>> 0;
  return h;
}
