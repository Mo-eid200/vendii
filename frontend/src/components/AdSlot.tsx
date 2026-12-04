"use client";

import { ArrowUpRight, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";
import { API_URL } from "@/lib/api";

export interface SlotBanner {
  id: string;
  title: string;
  body: string;
  cta: string;
  image_url: string | null;
  tone: "cobalt" | "night" | "signal" | "violet" | "teal" | "rose";
  sponsor: string | null;
  href: string;        // /v1/ads/c/{id} — counts the click, then redirects
  internal: boolean;
}

export interface Slot {
  key: string;
  format: "banner_wide" | "banner_square" | "native_card" | "listing_card";
  every_n: number;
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

/**
 * One ad slot, designed to sit quietly in the page: clearly labelled, dismissable for a day, loaded
 * only when it scrolls near, impressions counted once. House banners render natively; Google AdSense
 * fills the slot when the owner chose it (Dashboard → Ads → Ad placements).
 */
export function AdSlot({ slot, index = 0, className = "" }: { slot: Slot; index?: number; className?: string }) {
  const t = useTranslations("ads");
  const banner = slot.banners.length ? slot.banners[index % slot.banners.length] : undefined;
  const box = useRef<HTMLDivElement>(null);
  const [near, setNear] = useState(false);
  const [hidden, setHidden] = useState(false);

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
      if (!e?.isIntersecting) return;
      setNear(true);
      io.disconnect();
    }, { rootMargin: "300px" });
    io.observe(el);
    return () => io.disconnect();
  }, []);

  useEffect(() => {
    if (!near || !banner) return;
    void fetch(`${API_URL}/v1/ads/seen`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ids: [banner.id] }), keepalive: true }).catch(() => undefined);
  }, [near, banner]);

  useEffect(() => {
    if (!near || banner || !slot.google) return;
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
  }, [near, banner, slot.google]);

  function hide() {
    setHidden(true);
    try {
      const map = JSON.parse(localStorage.getItem(HIDE_KEY) ?? "{}");
      map[slot.key] = Date.now() + 24 * 3600_000;
      localStorage.setItem(HIDE_KEY, JSON.stringify(map));
    } catch { /* ignore */ }
  }

  if (hidden || (!banner && !slot.google)) return null;
  const label = (
    <span className="rounded-full bg-black/25 px-2 py-0.5 text-[11px] font-semibold text-white backdrop-blur">
      {banner?.sponsor ? t("sponsoredBy", { name: banner.sponsor }) : t("sponsored")}
    </span>
  );
  const close = (
    <button type="button" onClick={(e) => { e.preventDefault(); hide(); }} aria-label={t("hide")}
            className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-black/25 text-white backdrop-blur hover:bg-black/40">
      <X size={14} />
    </button>
  );

  if (!banner && slot.google) {
    return (
      <div ref={box} className={`relative overflow-hidden rounded-[var(--radius-card)] bg-surface p-2 shadow-[var(--shadow-card)] ${className}`}>
        <div className="mb-1 flex items-center justify-between px-1 text-[11px] text-ink-faint"><span>{t("sponsored")}</span>
          <button type="button" onClick={hide} aria-label={t("hide")} className="hover:text-ink"><X size={13} /></button></div>
        {near && <ins className="adsbygoogle block" style={{ display: "block" }} data-ad-client={slot.google.client}
                      data-ad-slot={slot.google.slot} data-ad-format="auto" data-full-width-responsive="true" />}
      </div>
    );
  }

  const b = banner!;
  const tone = TONES[b.tone];
  const external = !b.internal;
  const href = `${API_URL}${b.href}`;
  const wide = slot.format === "banner_wide";
  return (
    <div ref={box} className={className}>
      <a href={href} target={external ? "_blank" : undefined} rel={external ? "sponsored noopener" : "sponsored"}
         className={`group relative flex overflow-hidden rounded-[var(--radius-card)] shadow-[var(--shadow-card)] transition-shadow hover:shadow-[var(--shadow-float)] ${tone.bg} ${tone.fg} ${wide ? "min-h-[180px] flex-col justify-end p-6 sm:flex-row sm:items-center sm:gap-8 sm:p-8" : "h-full min-h-[320px] flex-col justify-end p-6"}`}>
        {b.image_url && (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={b.image_url} alt="" loading="lazy" className="absolute inset-0 h-full w-full object-cover opacity-35 transition-transform duration-700 group-hover:scale-105" />
        )}
        <div aria-hidden className="pointer-events-none absolute -end-16 -top-16 h-56 w-56 rounded-full bg-white/10" />
        <div aria-hidden className="pointer-events-none absolute -bottom-20 end-24 h-40 w-40 rounded-full bg-white/5" />
        <div className="absolute inset-x-4 top-4 flex items-center justify-between">{label}{close}</div>
        <div className="relative min-w-0 flex-1">
          <p className={`display font-bold leading-tight ${wide ? "text-2xl sm:text-[28px]" : "text-[22px]"}`}>{b.title}</p>
          {b.body && <p className={`mt-2 max-w-xl text-[15px] ${tone.sub}`}>{b.body}</p>}
        </div>
        {b.cta && (
          <span className={`relative mt-4 inline-flex h-11 shrink-0 items-center gap-1.5 self-start rounded-[var(--radius-control)] px-5 text-[15px] font-semibold sm:mt-0 sm:self-auto ${tone.cta}`}>
            {b.cta} <ArrowUpRight size={16} className="rtl:-scale-x-100" />
          </span>
        )}
      </a>
    </div>
  );
}
