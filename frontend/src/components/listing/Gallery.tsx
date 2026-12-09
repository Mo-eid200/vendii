"use client";

import { ChevronLeft, ChevronRight, Grid2x2, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { FadeImg } from "@/components/motion/FadeImg";
import { usePresence } from "@/lib/motion";

export interface GalleryImage {
  id: string;
  card: string;
  full: string;
}

/**
 * Mosaic on the page; on click a photo box centred on the screen: arrows on both sides, close button, counter,
 * thumbnails, swipe that follows the finger, Esc, and a click outside the box closes it.
 * The viewer fades in and out; photos slide in from the side you moved toward.
 */
export function Gallery({ images, title }: { images: GalleryImage[]; title: string }) {
  const t = useTranslations("listing");
  const [open, setOpen] = useState<number | null>(null);
  const [dir, setDir] = useState<1 | -1>(1);
  const [drag, setDrag] = useState(0);
  const last = useRef(0);
  const dialog = useRef<HTMLDivElement>(null);
  const strip = useRef<HTMLDivElement>(null);
  const touch = useRef<number | null>(null);
  const n = images.length;
  const pres = usePresence(open !== null, 200);
  if (open !== null) last.current = open;
  const shown = open ?? last.current;
  const go = useCallback((d: number) => {
    setDir(d > 0 ? 1 : -1);
    setOpen((i) => (i === null ? i : (i + d + n) % n));
  }, [n]);

  useEffect(() => {
    if (open === null) return;
    strip.current?.querySelector<HTMLElement>(`[data-i="${open}"]`)?.scrollIntoView({ behavior: "smooth", inline: "center", block: "nearest" });
  }, [open]);

  useEffect(() => {
    if (open === null) return;
    const prev = document.activeElement as HTMLElement | null;
    dialog.current?.focus();
    document.body.style.overflow = "hidden";
    const onKey = (e: KeyboardEvent) => {
      const rtl = document.dir === "rtl";
      if (e.key === "Escape") setOpen(null);
      if (e.key === "ArrowRight") go(rtl ? -1 : 1);
      if (e.key === "ArrowLeft") go(rtl ? 1 : -1);
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
      prev?.focus();
    };
  }, [open, go]);

  if (!n) return <div className="aspect-[16/7] rounded-[var(--radius-page)] bg-line" />;
  const [first, ...rest] = images;
  return (
    <>
      <div className="relative grid h-[min(62vh,560px)] grid-cols-4 grid-rows-2 gap-2 overflow-hidden rounded-[var(--radius-page)]">
        <button type="button" onClick={() => setOpen(0)} className="group col-span-4 row-span-2 overflow-hidden sm:col-span-2" aria-label={t("openPhoto", { n: 1 })}>
          <FadeImg src={first!.full} alt={title} fetchPriority="high" className="drift h-full w-full object-cover" />
        </button>
        {rest.slice(0, 4).map((m, i) => (
          <button key={m.id} type="button" onClick={() => setOpen(i + 1)} className="group hidden overflow-hidden sm:block" aria-label={t("openPhoto", { n: i + 2 })}>
            <FadeImg src={m.card} alt="" loading="lazy" className="drift h-full w-full object-cover" />
          </button>
        ))}
        {n > 1 && (
          <button type="button" onClick={() => setOpen(0)} className="btn absolute bottom-4 end-4 h-10 bg-surface px-4 text-sm text-ink shadow-[var(--shadow-float)]">
            <Grid2x2 size={16} /> {t("allPhotos", { count: n })}
          </button>
        )}
      </div>

      {pres.mounted && createPortal(
        // Rendered on <body>: nothing on the page can shift it. A click outside the photo box closes the viewer.
        <div ref={dialog} role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} data-state={pres.state}
             onClick={(e) => { if (e.target === e.currentTarget) setOpen(null); }}
             className="motion-fade fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-3 text-white outline-none backdrop-blur-sm sm:p-8"
             onTouchStart={(e) => { touch.current = e.touches[0]?.clientX ?? null; }}
             onTouchMove={(e) => {
               const start = touch.current;
               const x = e.touches[0]?.clientX;
               if (start != null && x != null) setDrag(x - start);
             }}
             onTouchEnd={(e) => {
               const start = touch.current;
               const end = e.changedTouches[0]?.clientX;
               if (start != null && end != null && Math.abs(end - start) > 50) go((end < start) !== (document.dir === "rtl") ? 1 : -1);
               touch.current = null;
               setDrag(0);
             }}>
          {/* The photo box, centred: photo, arrows on both sides, close button and counter inside it. */}
          <div className="relative flex max-h-full w-full max-w-[1100px] flex-col overflow-hidden rounded-2xl bg-night shadow-2xl ring-1 ring-white/10">
            <div className="relative flex h-[min(78vh,760px)] items-center justify-center bg-black">
              {/* eslint-disable-next-line @next/next/no-img-element -- full-size variant from the media CDN */}
              <img key={shown} src={images[shown]!.full} alt={`${title} — ${shown + 1}`}
                   className={`max-h-full max-w-full select-none object-contain ${pres.state === "open" ? (dir > 0 ? "slide-next" : "slide-prev") : ""}`}
                   style={drag ? { transform: `translateX(${drag}px)`, transition: "none" } : undefined} draggable={false} />
              <span className="tabular absolute start-3 top-3 rounded-full bg-black/60 px-3 py-1 text-sm">{shown + 1} / {n}</span>
              <button type="button" onClick={() => setOpen(null)} aria-label={t("close")}
                      className="btn-icon absolute end-3 top-3 h-10 w-10 bg-black/60 text-white hover:bg-black/80">
                <X size={20} />
              </button>
              {n > 1 && (
                <>
                  <button type="button" onClick={() => go(-1)} aria-label={t("previous")}
                          className="btn-icon absolute start-3 top-1/2 h-12 w-12 -translate-y-1/2 bg-black/55 text-white hover:bg-black/80">
                    <ChevronLeft className="rtl:rotate-180" />
                  </button>
                  <button type="button" onClick={() => go(1)} aria-label={t("next")}
                          className="btn-icon absolute end-3 top-1/2 h-12 w-12 -translate-y-1/2 bg-black/55 text-white hover:bg-black/80">
                    <ChevronRight className="rtl:rotate-180" />
                  </button>
                </>
              )}
            </div>
            {n > 1 && (
              <div ref={strip} className="scroller justify-center gap-2 bg-night px-3 py-3">
                {images.map((m, i) => (
                  <button key={m.id} type="button" data-i={i} onClick={() => { setDir(i >= shown ? 1 : -1); setOpen(i); }} aria-label={t("openPhoto", { n: i + 1 })}
                          className={`h-14 w-20 shrink-0 overflow-hidden rounded-md ring-2 transition duration-[var(--d-base)] ${i === shown ? "ring-white" : "opacity-60 ring-transparent hover:opacity-100"}`}>
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={m.card} alt="" loading="lazy" className="h-full w-full object-cover" />
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>,
        document.body,
      )}
    </>
  );
}
