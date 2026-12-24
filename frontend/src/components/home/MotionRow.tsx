"use client";

import { ChevronLeft, ChevronRight, Plus } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "@/i18n/routing";
import type { ListingCard as Card } from "@/lib/types";
import { ListingCard, type CardLabels } from "../ListingCard";

const IDLE_PX_S = 28;      // gentle drift when nobody is pointing at the row
const MAX_PX_S = 980;      // speed at the very edge of the row
const DEADZONE = 0.16;     // pointer near the middle holds the row still so a card can be read

/**
 * A row of listings that keeps moving on its own and is steered by the mouse without clicking:
 * point towards the right edge and it runs that way, towards the left and it runs back, the middle
 * holds it still. Click a card to open it. Touch screens scroll it natively; reduced-motion users get
 * a still, scrollable row. Paid listings come first, highest level first (the API's order).
 */
export function MotionRow({ id, title, subtitle, accent, items, locale, labels, moreHref, moreLabel, rtl, empty }: {
  id: string; title: string; subtitle?: string; accent?: ReactNode; items: Card[]; locale: string; labels: CardLabels;
  moreHref: { pathname: string; query?: Record<string, string> }; moreLabel: string; rtl: boolean;
  /** Shown while the section has no listings yet, so every section keeps its row. */
  empty?: { title: string; body: string; cta: string; href: string };
}) {
  const box = useRef<HTMLDivElement>(null);
  const speed = useRef(IDLE_PX_S);
  const hovering = useRef(false);
  const held = useRef(0);            // timestamp until which auto-motion is paused (touch, keyboard, wheel)
  const [loop, setLoop] = useState(false);

  // A short row is repeated until it fills the width, then doubled so it can run forever without a jump.
  useEffect(() => { setLoop(items.length >= 2); }, [items.length]);

  useEffect(() => {
    const el = box.current;
    if (!el || items.length < 2) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let raf = 0;
    let last = performance.now();
    let visible = true;
    const io = new IntersectionObserver(([e]) => { visible = Boolean(e?.isIntersecting); });
    io.observe(el);
    const tick = (now: number) => {
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      if (visible && now > held.current) {
        const v = hovering.current ? speed.current : IDLE_PX_S;
        if (v !== 0) {
          el.scrollLeft += v * dt;
          const half = el.scrollWidth / 2;
          if (loop && half > el.clientWidth) {
            if (el.scrollLeft >= half) el.scrollLeft -= half;
            else if (el.scrollLeft <= 0 && v < 0) el.scrollLeft += half;
          }
        }
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => { cancelAnimationFrame(raf); io.disconnect(); };
  }, [items.length, loop]);

  const onMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.pointerType !== "mouse") return;
    const r = e.currentTarget.getBoundingClientRect();
    const rel = (e.clientX - r.left) / r.width;          // 0 … 1, always left → right on screen
    const v = (rel - 0.5) * 2;                            // -1 … 1
    const mag = Math.max(0, (Math.abs(v) - DEADZONE) / (1 - DEADZONE));
    speed.current = Math.sign(v) * MAX_PX_S * mag ** 1.6;
  };
  const hold = (ms: number) => { held.current = performance.now() + ms; };
  const nudge = (dir: 1 | -1) => {
    const el = box.current;
    if (!el) return;
    hold(1600);
    el.scrollBy({ left: dir * Math.max(280, el.clientWidth * 0.8), behavior: "smooth" });
  };

  const seq = loop ? Array.from({ length: Math.max(1, Math.ceil(8 / items.length)) }, () => items).flat() : items;
  const shown = loop ? [...seq, ...seq] : seq;

  return (
    <section aria-labelledby={`${id}-title`} className="py-10 sm:py-12">
      <div className="container-page mb-5 flex items-end gap-4">
        {accent}
        <div className="me-auto min-w-0">
          <h2 id={`${id}-title`} className="section-title">{title}</h2>
          {subtitle && <p className="mt-1 text-ink-soft">{subtitle}</p>}
        </div>
        <div className={`hidden gap-2 ${items.length > 1 ? "sm:flex" : ""}`}>
          <button type="button" aria-label="‹" onClick={() => nudge(-1)} className="flex h-10 w-10 items-center justify-center rounded-full border border-line-strong bg-surface hover:border-cobalt hover:text-cobalt">
            <ChevronLeft size={18} />
          </button>
          <button type="button" aria-label="›" onClick={() => nudge(1)} className="flex h-10 w-10 items-center justify-center rounded-full border border-line-strong bg-surface hover:border-cobalt hover:text-cobalt">
            <ChevronRight size={18} />
          </button>
        </div>
        <Link href={moreHref} className="btn-outline h-10 shrink-0 px-4 text-sm">
          {moreLabel}
          <ChevronRight size={16} className="rtl:hidden" aria-hidden />
          <ChevronLeft size={16} className="hidden rtl:block" aria-hidden />
        </Link>
      </div>
      {!items.length ? (
        <div className="container-page">
          <Link href={empty?.href ?? moreHref} className="group flex flex-col items-start gap-4 rounded-[var(--radius-card)] border-2 border-dashed border-line-strong bg-surface p-6 transition-colors hover:border-cobalt sm:flex-row sm:items-center sm:p-8">
            <span className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl bg-cobalt-tint text-cobalt"><Plus size={26} /></span>
            <span className="min-w-0 flex-1">
              <span className="block text-lg font-bold">{empty?.title ?? title}</span>
              {empty?.body && <span className="mt-1 block text-ink-soft">{empty.body}</span>}
            </span>
            {empty?.cta && <span className="btn-primary shrink-0">{empty.cta}</span>}
          </Link>
        </div>
      ) : (
      <div className="relative">
        <div aria-hidden className="pointer-events-none absolute inset-y-0 start-0 z-10 w-10 bg-gradient-to-r from-[var(--row-bg,var(--color-canvas))] to-transparent sm:w-20 rtl:bg-gradient-to-l" />
        <div aria-hidden className="pointer-events-none absolute inset-y-0 end-0 z-10 w-10 bg-gradient-to-l from-[var(--row-bg,var(--color-canvas))] to-transparent sm:w-20 rtl:bg-gradient-to-r" />
        <div
          ref={box}
          dir="ltr"
          className="flex gap-4 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden overflow-x-auto overscroll-x-contain px-4 pb-2 sm:gap-5 sm:px-[max(1rem,calc((100vw-1200px)/2))]"
          onPointerEnter={(e) => { if (e.pointerType === "mouse") hovering.current = true; }}
          onPointerMove={onMove}
          onPointerLeave={() => { hovering.current = false; speed.current = IDLE_PX_S; }}
          onTouchStart={() => hold(4000)}
          onWheel={() => hold(2500)}
          onFocusCapture={() => hold(6000)}
        >
          {shown.map((item, i) => (
            // The repeats that make the row endless are real links too: pointing at one shows the hand and a click
            // opens the listing (an `inert` copy ignored the mouse, and most cards on screen are copies). Screen
            // readers and Tab still meet each listing once.
            <div key={`${item.id}-${i}`} dir={rtl ? "rtl" : "ltr"} aria-hidden={i >= items.length || undefined}
                 className="w-[78vw] shrink-0 sm:w-[300px] lg:w-[320px]">
              <ListingCard item={item} locale={locale} labels={labels} priority={i < 2} tabbable={i < items.length} />
            </div>
          ))}
        </div>
      </div>
      )}
    </section>
  );
}
