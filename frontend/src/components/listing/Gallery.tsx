"use client";

import { ChevronLeft, ChevronRight, Grid2x2, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useRef, useState } from "react";

export interface GalleryImage {
  id: string;
  card: string;
  full: string;
}

/** Mosaic on the page, full-screen viewer on click: arrows, swipe, Esc, focus kept inside. */
export function Gallery({ images, title }: { images: GalleryImage[]; title: string }) {
  const t = useTranslations("listing");
  const [open, setOpen] = useState<number | null>(null);
  const dialog = useRef<HTMLDivElement>(null);
  const touch = useRef<number | null>(null);
  const n = images.length;
  const go = useCallback((d: number) => setOpen((i) => (i === null ? i : (i + d + n) % n)), [n]);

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
        <button type="button" onClick={() => setOpen(0)} className="col-span-4 row-span-2 sm:col-span-2" aria-label={t("openPhoto", { n: 1 })}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={first!.full} alt={title} fetchPriority="high" className="h-full w-full object-cover transition-opacity hover:opacity-95" />
        </button>
        {rest.slice(0, 4).map((m, i) => (
          <button key={m.id} type="button" onClick={() => setOpen(i + 1)} className="hidden sm:block" aria-label={t("openPhoto", { n: i + 2 })}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={m.card} alt="" loading="lazy" className="h-full w-full object-cover transition-opacity hover:opacity-90" />
          </button>
        ))}
        {n > 1 && (
          <button type="button" onClick={() => setOpen(0)} className="btn absolute bottom-4 end-4 h-10 bg-surface px-4 text-sm text-ink shadow-[var(--shadow-float)]">
            <Grid2x2 size={16} /> {t("allPhotos", { count: n })}
          </button>
        )}
      </div>

      {open !== null && (
        <div ref={dialog} role="dialog" aria-modal="true" aria-label={title} tabIndex={-1}
             className="fixed inset-0 z-50 flex flex-col bg-night/97 text-white outline-none"
             onTouchStart={(e) => { touch.current = e.touches[0]?.clientX ?? null; }}
             onTouchEnd={(e) => {
               const start = touch.current;
               const end = e.changedTouches[0]?.clientX;
               if (start != null && end != null && Math.abs(end - start) > 50) go(end < start ? 1 : -1);
               touch.current = null;
             }}>
          <div className="flex items-center gap-3 p-4">
            <span className="tabular text-sm text-white/75">{open + 1} / {n}</span>
            <button type="button" onClick={() => setOpen(null)} className="btn-icon ms-auto text-white hover:bg-white/10" aria-label={t("close")}>
              <X size={22} />
            </button>
          </div>
          <div className="relative flex min-h-0 flex-1 items-center justify-center px-4 pb-6">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={images[open]!.full} alt={`${title} — ${open + 1}`} className="max-h-full max-w-full rounded-lg object-contain" />
            {n > 1 && (
              <>
                <button type="button" onClick={() => go(-1)} aria-label={t("previous")}
                        className="btn-icon absolute start-3 top-1/2 h-12 w-12 -translate-y-1/2 bg-white/10 text-white hover:bg-white/20">
                  <ChevronLeft className="rtl:rotate-180" />
                </button>
                <button type="button" onClick={() => go(1)} aria-label={t("next")}
                        className="btn-icon absolute end-3 top-1/2 h-12 w-12 -translate-y-1/2 bg-white/10 text-white hover:bg-white/20">
                  <ChevronRight className="rtl:rotate-180" />
                </button>
              </>
            )}
          </div>
          <div className="scroller justify-center px-4 pb-4">
            {images.map((m, i) => (
              <button key={m.id} type="button" onClick={() => setOpen(i)} aria-label={t("openPhoto", { n: i + 1 })}
                      className={`h-14 w-20 shrink-0 overflow-hidden rounded-md ring-2 transition ${i === open ? "ring-white" : "opacity-60 ring-transparent hover:opacity-100"}`}>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={m.card} alt="" loading="lazy" className="h-full w-full object-cover" />
              </button>
            ))}
          </div>
        </div>
      )}
    </>
  );
}
