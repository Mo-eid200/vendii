"use client";

import { ArrowUpRight, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useRef, useState } from "react";
import { API_URL } from "@/lib/api";

export interface SlotBanner {
  id: string;
  kind?: "native" | "creative";
  title: string;
  body: string;
  cta: string;
  image_url: string | null;
  image_mobile_url?: string | null;
  alt?: string;
  tone: "cobalt" | "night" | "signal" | "violet" | "teal" | "rose";
  sponsor: string | null;
  href: string;        // /v1/ads/c/{id} — counts the click, then redirects
  internal: boolean;
}

export interface Slot {
  key: string;
  format: "banner_wide" | "banner_square" | "native_card" | "listing_card";
  every_n: number;
  sizes?: { desktop?: { w: number; h: number }; mobile?: { w: number; h: number } };
  banners: SlotBanner[];
  google: { client: string; slot: string } | null;
}

const TONES: Record<SlotBanner["tone"], { bg: string; fg: string; sub: string; cta: string }> = {
  cobalt: { bg: "bg-brand-deep", fg: "text-white", sub: "text-white/75", cta: "bg-white text-[#182033]" },
  night: { bg: "bg-[#0f1626]", fg: "text-white", sub: "text-white/70", cta: "bg-signal text-[#182033]" },
  signal: { bg: "bg-signal", fg: "text-[#182033]", sub: "text-[#182033]/75", cta: "bg-[#182033] text-white" },
  violet: { bg: "bg-ribbon-violet", fg: "text-white", sub: "text-white/75", cta: "bg-white text-[#182033]" },
  teal: { bg: "bg-ribbon-teal", fg: "text-white", sub: "text-white/75", cta: "bg-white text-[#182033]" },
  rose: { bg: "bg-ribbon-rose", fg: "text-white", sub: "text-white/75", cta: "bg-white text-[#182033]" },
};

const HIDE_KEY = "vendii_ad_hidden";
let adsenseLoaded = false;

/** Each slot keeps its own calm rhythm (7–12 s), so neighbouring banners never change together. */
function rhythm(key: string): number {
  let h = 0;
  for (let i = 0; i < key.length; i++) h = (h * 31 + key.charCodeAt(i)) >>> 0;
  return 7000 + (h % 6) * 1000;
}

function seen(id: string) {
  void fetch(`${API_URL}/v1/ads/seen`, { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ids: [id] }), keepalive: true }).catch(() => undefined);
}

/**
 * One ad slot, designed to sit quietly in the page: clearly labelled, dismissable for a day, loaded
 * only when it scrolls near, each impression counted once. Several campaigns in one slot take turns
 * with a slow crossfade (paused on hover, off-screen or in a background tab). Creative banners show the
 * advertiser's artwork (desktop and mobile sizes); native ones are drawn from text. Google AdSense
 * fills the slot when the owner chose it (Dashboard → Ads → Ad placements).
 */
export function AdSlot({ slot, index = 0, className = "" }: { slot: Slot; index?: number; className?: string }) {
  const t = useTranslations("ads");
  const rotates = (slot.format === "banner_wide" || slot.format === "banner_square") && slot.banners.length > 1;
  const list = useMemo(() => (rotates ? slot.banners : slot.banners.length ? [slot.banners[index % slot.banners.length]!] : []),
    [rotates, slot.banners, index]);
  const box = useRef<HTMLDivElement>(null);
  const [near, setNear] = useState(false);
  const [visible, setVisible] = useState(false);
  const [hidden, setHidden] = useState(false);
  const [current, setCurrent] = useState(0);
  const [paused, setPaused] = useState(false);
  const counted = useRef(new Set<string>());

  useEffect(() => {
    try {
      const until = Number(JSON.parse(localStorage.getItem(HIDE_KEY) ?? "{}")[slot.key] ?? 0);
      if (until > Date.now()) setHidden(true);
    } catch { /* storage may be unavailable */ }
  }, [slot.key]);

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const io = new IntersectionObserver(([e]) => {
      if (e?.isIntersecting) setNear(true);
      setVisible(Boolean(e && e.intersectionRatio > 0.4));
    }, { rootMargin: "300px", threshold: [0, 0.4] });
    io.observe(el);
    return () => io.disconnect();
  }, []);

  // Count each banner once, when it is actually on screen.
  const shown = list[current];
  useEffect(() => {
    if (!near || !shown || counted.current.has(shown.id)) return;
    if (rotates && !visible) return;
    counted.current.add(shown.id);
    seen(shown.id);
  }, [near, visible, shown, rotates]);

  // Rotation: only while the slot is on screen, the tab is in front and nobody is reading it.
  useEffect(() => {
    if (!rotates || !visible || paused) return;
    const id = window.setInterval(() => {
      if (document.visibilityState === "visible") setCurrent((c) => (c + 1) % list.length);
    }, rhythm(slot.key));
    return () => window.clearInterval(id);
  }, [rotates, visible, paused, list.length, slot.key]);

  useEffect(() => {
    if (!near || list.length || !slot.google) return;
    if (!adsenseLoaded) {
      adsenseLoaded = true;
      const s = document.createElement("script");
      s.async = true;
      s.crossOrigin = "anonymous";
      s.src = `https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=${encodeURIComponent(slot.google.client)}`;
      document.head.appendChild(s);
    }
    try {
      ((window as unknown as { adsbygoogle?: unknown[] }).adsbygoogle ||= []).push({});
    } catch { /* blocked by the browser: the slot simply stays empty */ }
  }, [near, list.length, slot.google]);

  function hide() {
    setHidden(true);
    try {
      const map = JSON.parse(localStorage.getItem(HIDE_KEY) ?? "{}");
      map[slot.key] = Date.now() + 24 * 3600_000;
      localStorage.setItem(HIDE_KEY, JSON.stringify(map));
    } catch { /* ignore */ }
  }

  if (hidden || (!list.length && !slot.google)) return null;

  if (!list.length && slot.google) {
    return (
      <div ref={box} className={`relative overflow-hidden rounded-[var(--radius-card)] bg-surface p-2 shadow-[var(--shadow-card)] ${className}`}>
        <div className="mb-1 flex items-center justify-between px-1 text-[11px] text-ink-faint"><span>{t("sponsored")}</span>
          <button type="button" onClick={hide} aria-label={t("hide")} className="hover:text-ink"><X size={13} /></button></div>
        {near && <ins className="adsbygoogle block" style={{ display: "block" }} data-ad-client={slot.google.client}
                      data-ad-slot={slot.google.slot} data-ad-format="auto" data-full-width-responsive="true" />}
      </div>
    );
  }

  const wide = slot.format === "banner_wide";
  const creativeSlot = list.some((b) => b.kind === "creative");
  const d = slot.sizes?.desktop, m = slot.sizes?.mobile;
  const ratio = { "--ad-ratio-d": d ? `${d.w} / ${d.h}` : "6 / 1", "--ad-ratio-m": m ? `${m.w} / ${m.h}` : "9 / 5" } as React.CSSProperties;

  return (
    <div ref={box} className={className} onMouseEnter={() => setPaused(true)} onMouseLeave={() => setPaused(false)}
         onFocus={() => setPaused(true)} onBlur={() => setPaused(false)} aria-roledescription={rotates ? "carousel" : undefined}>
      <div className={`ad-stage relative ${creativeSlot ? "ad-creative" : wide ? "min-h-[180px]" : "min-h-[320px]"}`} style={ratio}>
        {list.map((b, i) => (
          <div key={b.id} className="ad-frame" data-on={i === current} aria-hidden={i !== current}>
            <Banner b={b} wide={wide} label={t} onHide={hide} tabbable={i === current} />
          </div>
        ))}
        {rotates && (
          <div className="pointer-events-none absolute inset-x-0 bottom-3 z-10 flex justify-center gap-1.5">
            {list.map((b, i) => (
              <button key={b.id} type="button" onClick={() => setCurrent(i)} aria-label={`${i + 1} / ${list.length}`}
                      className={`pointer-events-auto h-1.5 rounded-full transition-all duration-500 ${i === current ? "w-6 bg-white" : "w-1.5 bg-white/50 hover:bg-white/80"}`} />
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

function Banner({ b, wide, label: t, onHide, tabbable }: {
  b: SlotBanner; wide: boolean; label: ReturnType<typeof useTranslations>; onHide(): void; tabbable: boolean;
}) {
  const href = `${API_URL}${b.href}`;
  const external = !b.internal;
  const badge = (
    <span className="rounded-full bg-black/35 px-2 py-0.5 text-[11px] font-semibold text-white backdrop-blur">
      {b.sponsor ? t("sponsoredBy", { name: b.sponsor }) : t("sponsored")}
    </span>
  );
  const close = (
    <button type="button" onClick={(e) => { e.preventDefault(); onHide(); }} aria-label={t("hide")} tabIndex={tabbable ? 0 : -1}
            className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-black/35 text-white backdrop-blur hover:bg-black/50">
      <X size={14} />
    </button>
  );

  if (b.kind === "creative" && b.image_url) {
    return (
      <a href={href} target={external ? "_blank" : undefined} rel={external ? "sponsored noopener" : "sponsored"} tabIndex={tabbable ? 0 : -1}
         className="group relative block h-full w-full overflow-hidden rounded-[var(--radius-card)] bg-canvas shadow-[var(--shadow-card)] transition-shadow hover:shadow-[var(--shadow-float)]">
        <picture>
          {b.image_mobile_url && <source media="(max-width: 639px)" srcSet={b.image_mobile_url} />}
          { }
          <img src={b.image_url} alt={b.alt || b.sponsor || ""} loading="lazy"
               className="absolute inset-0 h-full w-full object-cover transition-transform duration-[1200ms] ease-out group-hover:scale-[1.02]" />
        </picture>
        <div className="absolute inset-x-3 top-3 flex items-center justify-between">{badge}{close}</div>
      </a>
    );
  }

  const tone = TONES[b.tone];
  return (
    <a href={href} target={external ? "_blank" : undefined} rel={external ? "sponsored noopener" : "sponsored"} tabIndex={tabbable ? 0 : -1}
       className={`group relative flex h-full overflow-hidden rounded-[var(--radius-card)] shadow-[var(--shadow-card)] transition-shadow hover:shadow-[var(--shadow-float)] ${tone.bg} ${tone.fg} ${wide ? "min-h-[180px] flex-col justify-end p-6 pt-14 sm:flex-row sm:items-center sm:gap-8 sm:p-8 sm:pt-14" : "min-h-[300px] flex-col justify-end p-6 pt-14"}`}>
      {b.image_url && (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={b.image_url} alt="" loading="lazy" className="absolute inset-0 h-full w-full object-cover opacity-35 transition-transform duration-700 group-hover:scale-105" />
      )}
      <div aria-hidden className="pointer-events-none absolute -end-16 -top-16 h-56 w-56 rounded-full bg-white/10" />
      <div aria-hidden className="pointer-events-none absolute -bottom-20 end-24 h-40 w-40 rounded-full bg-white/5" />
      <div className="absolute inset-x-4 top-4 flex items-center justify-between">{badge}{close}</div>
      <div className={`relative min-w-0 ${wide ? "flex-1" : ""}`}>
        <p className={`display font-bold leading-tight ${wide ? "text-2xl sm:text-[28px]" : "text-[22px]"}`}>{b.title}</p>
        {b.body && <p className={`mt-2 max-w-xl text-[15px] ${tone.sub}`}>{b.body}</p>}
      </div>
      {b.cta && (
        <span className={`relative mt-4 inline-flex h-11 shrink-0 items-center gap-1.5 self-start rounded-[var(--radius-control)] px-5 text-[15px] font-semibold sm:mt-0 sm:self-auto ${tone.cta}`}>
          {b.cta} <ArrowUpRight size={16} className="rtl:-scale-x-100" />
        </span>
      )}
    </a>
  );
}
