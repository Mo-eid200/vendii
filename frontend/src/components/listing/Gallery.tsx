"use client";

import { ChevronLeft, ChevronRight, Grid2x2, Play, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { FadeImg } from "@/components/motion/FadeImg";
import { usePresence } from "@/lib/motion";

export interface GalleryImage {
  id: string;
  card: string;
  full: string;
  /** The listing's video (MP4): card and full are then its poster frame. */
  video?: string;
  seconds?: number | null;
}

function clock(s: number | null | undefined): string {
  if (s == null || !Number.isFinite(s)) return "";
  const t = Math.round(s);
  return `${Math.floor(t / 60)}:${String(t % 60).padStart(2, "0")}`;
}

/**
 * Mosaic on the page; on click a photo box centred on the screen: arrows on both sides, close button, counter,
 * thumbnails, swipe that follows the finger, Esc, and a click outside the box closes it.
 * The viewer fades in and out; photos slide in from the side you moved toward. The listing's video (if any) comes after
 * the photos: a tile with a play button on the mosaic, and it plays in the same viewer.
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
  const videoAt = images.findIndex((m) => m.video);
  const photoCount = images.filter((m) => !m.video).length;
  // Up to 4 small tiles; when there is a video, the last one is the video.
  const tiles = (videoAt > 0
    ? [...rest.map((m, i) => ({ m, i: i + 1 })).filter((x) => !x.m.video).slice(0, 3), { m: images[videoAt]!, i: videoAt }]
    : rest.slice(0, 4).map((m, i) => ({ m, i: i + 1 })));
  // The side tiles always fill the right half: one photo takes it all, two stack, three put the last one across.
  const tileSpan = (count: number, k: number) =>
    count === 1 ? "col-span-2 row-span-2" : count === 2 ? "col-span-2" : count === 3 && k === 2 ? "col-span-2" : "";
  return (
    <>
      <div className="relative grid h-[min(62vh,560px)] grid-cols-4 grid-rows-2 gap-2 overflow-hidden rounded-[var(--radius-page)]">
        <button type="button" onClick={() => setOpen(0)} className={`group col-span-4 row-span-2 overflow-hidden ${tiles.length ? "sm:col-span-2" : ""}`} aria-label={t("openPhoto", { n: 1 })}>
          <FadeImg src={first!.full} alt={title} fetchPriority="high" className="drift h-full w-full object-cover" />
        </button>
        {tiles.map(({ m, i }, k) => (
          <button key={m.id} type="button" onClick={() => setOpen(i)} className={`group relative hidden overflow-hidden sm:block ${tileSpan(tiles.length, k)}`}
                  aria-label={m.video ? t("playVideo") : t("openPhoto", { n: i + 1 })}>
            <FadeImg src={m.card} alt="" loading="lazy" className="drift h-full w-full object-cover" />
            {m.video && <VideoBadge seconds={m.seconds} />}
          </button>
        ))}
        {videoAt > 0 && (
          <button type="button" onClick={() => setOpen(videoAt)} className="btn absolute bottom-4 start-4 h-10 bg-surface px-4 text-sm text-ink shadow-[var(--shadow-float)] sm:hidden">
            <Play size={16} fill="currentColor" /> {t("playVideo")}
          </button>
        )}
        {photoCount > 1 && (
          <button type="button" onClick={() => setOpen(0)} className="btn absolute bottom-4 end-4 h-10 bg-surface px-4 text-sm text-ink shadow-[var(--shadow-float)]">
            <Grid2x2 size={16} /> {t("allPhotos", { count: photoCount })}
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
              {images[shown]!.video ? (
                <video key={shown} src={images[shown]!.video} poster={images[shown]!.full || undefined} controls autoPlay playsInline
                       preload="metadata" aria-label={`${title} — ${t("playVideo")}`}
                       className={`max-h-full max-w-full bg-black ${pres.state === "open" ? (dir > 0 ? "slide-next" : "slide-prev") : ""}`} />
              ) : (
                // eslint-disable-next-line @next/next/no-img-element -- full-size variant from the media CDN
                <img key={shown} src={images[shown]!.full} alt={`${title} — ${shown + 1}`}
                     className={`max-h-full max-w-full select-none object-contain ${pres.state === "open" ? (dir > 0 ? "slide-next" : "slide-prev") : ""}`}
                     style={drag ? { transform: `translateX(${drag}px)`, transition: "none" } : undefined} draggable={false} />
              )}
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
                  <button key={m.id} type="button" data-i={i} onClick={() => { setDir(i >= shown ? 1 : -1); setOpen(i); }}
                          aria-label={m.video ? t("playVideo") : t("openPhoto", { n: i + 1 })}
                          className={`relative h-14 w-20 shrink-0 overflow-hidden rounded-md ring-2 transition duration-[var(--d-base)] ${i === shown ? "ring-white" : "opacity-60 ring-transparent hover:opacity-100"}`}>
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={m.card} alt="" loading="lazy" className="h-full w-full object-cover" />
                    {m.video && (
                      <span className="absolute inset-0 m-auto flex h-6 w-6 items-center justify-center rounded-full bg-black/60 text-white">
                        <Play size={12} fill="currentColor" aria-hidden />
                      </span>
                    )}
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

function VideoBadge({ seconds }: { seconds?: number | null }) {
  return (
    <>
      <span className="absolute inset-0 m-auto flex h-14 w-14 items-center justify-center rounded-full bg-black/55 text-white shadow-lg transition-transform duration-[var(--d-base)] group-hover:scale-110">
        <Play size={26} fill="currentColor" aria-hidden />
      </span>
      {seconds != null && (
        <span className="tabular absolute bottom-2 start-2 rounded-full bg-black/60 px-2 py-0.5 text-xs font-semibold text-white">{clock(seconds)}</span>
      )}
    </>
  );
}
