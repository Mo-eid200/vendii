"use client";

import { Box, ChevronLeft, ChevronRight, ExternalLink, LayoutPanelTop, PlayCircle, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";
import type { Showcase as ShowcaseData, ShowcaseLink } from "@/lib/types";

/**
 * Only these hosts are ever framed. The API rebuilds every link from a provider and an id, so the embed address is
 * one it wrote; this check is a second lock in case a stored value is ever wrong.
 */
const EMBED_HOSTS = new Set([
  "www.youtube-nocookie.com", "player.vimeo.com", "my.matterport.com", "kuula.co", "www.klapty.com",
]);

function safeEmbed(link: ShowcaseLink | null): string | null {
  if (!link) return null;
  try {
    const u = new URL(link.embed);
    return u.protocol === "https:" && EMBED_HOSTS.has(u.hostname) ? u.toString() : null;
  } catch {
    return null;
  }
}

/** A player that loads only when asked: no third-party script or cookie until the visitor presses play. */
function Facade({ src, title, label, open, icon }: {
  src: string; title: string; label: string; open: string; icon: "video" | "tour";
}) {
  const [on, setOn] = useState(false);
  const Icon = icon === "tour" ? Box : PlayCircle;
  return (
    <div className="relative aspect-video overflow-hidden rounded-[var(--radius-card)] bg-[#12161f]">
      {on ? (
        <iframe src={src} title={title} className="absolute inset-0 h-full w-full border-0" loading="lazy"
                referrerPolicy="strict-origin-when-cross-origin"
                sandbox="allow-scripts allow-same-origin allow-popups allow-presentation"
                allow="autoplay; fullscreen; picture-in-picture; xr-spatial-tracking; gyroscope; accelerometer"
                allowFullScreen />
      ) : (
        <button type="button" onClick={() => setOn(true)}
                className="group absolute inset-0 flex flex-col items-center justify-center gap-3 text-white">
          <span className="flex h-16 w-16 items-center justify-center rounded-full bg-white/15 backdrop-blur-sm transition-transform group-hover:scale-105">
            <Icon size={32} aria-hidden />
          </span>
          <span className="text-base font-semibold">{label}</span>
          <span className="text-xs text-white/70">{open}</span>
        </button>
      )}
    </div>
  );
}

/** Property extras on the listing page: video, 3D tour and floor plans. Renders nothing when there are none. */
export function Showcase({ showcase, title }: { showcase: ShowcaseData | null | undefined; title: string }) {
  const t = useTranslations("showcase");
  const video = safeEmbed(showcase?.video ?? null);
  const tour = safeEmbed(showcase?.tour ?? null);
  const plans = (showcase?.floor_plans ?? []).filter((p) => p.urls.full_1600 || p.urls.card_640);
  const [plan, setPlan] = useState<number | null>(null);

  const close = useCallback(() => setPlan(null), []);
  const step = useCallback((d: number) => setPlan((i) => (i === null ? i : (i + d + plans.length) % plans.length)), [plans.length]);
  useEffect(() => {
    if (plan === null) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
      else if (e.key === "ArrowRight") step(document.dir === "rtl" ? -1 : 1);
      else if (e.key === "ArrowLeft") step(document.dir === "rtl" ? 1 : -1);
    };
    document.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => { document.removeEventListener("keydown", onKey); document.body.style.overflow = ""; };
  }, [plan, close, step]);

  if (!video && !tour && plans.length === 0) return null;
  const current = plan === null ? null : plans[plan];

  return (
    <section aria-labelledby="showcase" className="space-y-6">
      <h2 id="showcase" className="text-2xl font-bold">{t("title")}</h2>
      {tour && (
        <div className="space-y-2">
          <h3 className="inline-flex items-center gap-2 text-base font-semibold"><Box size={18} className="text-cobalt" aria-hidden /> {t("tour")}</h3>
          <Facade src={tour} title={`${t("tour")}: ${title}`} label={t("startTour")} open={t("loadsFrom", { provider: showcase!.tour!.provider })} icon="tour" />
          <a href={showcase!.tour!.url} target="_blank" rel="noopener noreferrer nofollow" className="inline-flex items-center gap-1 text-sm text-ink-soft hover:text-ink">
            <ExternalLink size={14} aria-hidden /> {t("openFull")}
          </a>
        </div>
      )}
      {video && (
        <div className="space-y-2">
          <h3 className="inline-flex items-center gap-2 text-base font-semibold"><PlayCircle size={18} className="text-cobalt" aria-hidden /> {t("video")}</h3>
          <Facade src={video} title={`${t("video")}: ${title}`} label={t("playVideo")} open={t("loadsFrom", { provider: showcase!.video!.provider })} icon="video" />
        </div>
      )}
      {plans.length > 0 && (
        <div className="space-y-2">
          <h3 className="inline-flex items-center gap-2 text-base font-semibold"><LayoutPanelTop size={18} className="text-cobalt" aria-hidden /> {t("plans")}</h3>
          <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            {plans.map((p, i) => (
              <li key={p.asset_id}>
                <button type="button" onClick={() => setPlan(i)} className="group block w-full text-start">
                  <span className="block aspect-[4/3] overflow-hidden rounded-[var(--radius-card)] border border-line bg-white">
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={p.urls.card_640 ?? p.urls.full_1600} alt={p.label ?? t("planN", { n: i + 1 })} loading="lazy"
                         className="h-full w-full object-contain transition-transform group-hover:scale-[1.02]" />
                  </span>
                  <span className="mt-1 block truncate text-sm text-ink-soft" dir="auto">{p.label ?? t("planN", { n: i + 1 })}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

      {current && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/85 p-4" role="dialog" aria-modal="true"
             aria-label={current.label ?? t("planN", { n: (plan ?? 0) + 1 })}
             onMouseDown={(e) => { if (e.target === e.currentTarget) close(); }}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={current.urls.full_1600 ?? current.urls.card_640} alt={current.label ?? t("planN", { n: (plan ?? 0) + 1 })}
               className="max-h-[88vh] max-w-full rounded-lg bg-white object-contain" />
          <button type="button" className="absolute end-4 top-4 flex h-10 w-10 items-center justify-center rounded-full bg-white/15 text-white hover:bg-white/25"
                  onClick={close} aria-label={t("close")}><X size={20} /></button>
          {plans.length > 1 && (
            <>
              <button type="button" className="absolute start-3 top-1/2 flex h-11 w-11 -translate-y-1/2 items-center justify-center rounded-full bg-white/15 text-white hover:bg-white/25"
                      onClick={() => step(-1)} aria-label={t("previous")}><ChevronLeft size={22} className="rtl:rotate-180" /></button>
              <button type="button" className="absolute end-3 top-1/2 flex h-11 w-11 -translate-y-1/2 items-center justify-center rounded-full bg-white/15 text-white hover:bg-white/25"
                      onClick={() => step(1)} aria-label={t("next")}><ChevronRight size={22} className="rtl:rotate-180" /></button>
            </>
          )}
          {current.label && <p className="absolute inset-x-0 bottom-4 text-center text-sm text-white" dir="auto">{current.label}</p>}
        </div>
      )}
    </section>
  );
}
