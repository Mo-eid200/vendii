"use client";

import { Download, FileText, MapPin, Pause, Play, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState, type MouseEvent } from "react";
import { formatMoney } from "@/lib/format";
import { Link } from "@/i18n/routing";
import { mediaUrl } from "@/lib/media";
import type { Attachment, Message, ThreadListing } from "@/lib/types";

/** Photos as a tight grid (1–4 visible, "+n" on the last), opening a full-screen viewer. */
export function PhotoGrid({ items, localPreview, mine }: { items: Attachment[]; localPreview?: string | null; mine: boolean }) {
  const [open, setOpen] = useState<number | null>(null);
  const srcs = items.length
    ? items.map((a) => a.variants.card_640 ?? a.variants.full_1600 ?? a.url ?? "")
    : localPreview ? [localPreview] : [];
  const full = items.map((a) => a.variants.full_1600 ?? a.url ?? "");
  const shown = srcs.slice(0, 4);
  const extra = srcs.length - shown.length;
  const single = shown.length === 1;
  const first = items[0];
  const ratio = single && first?.width && first?.height ? Math.min(Math.max(first.width / first.height, 0.6), 1.8) : 4 / 3;
  return (
    <>
      <div className={`grid gap-0.5 overflow-hidden rounded-xl ${single ? "" : "grid-cols-2"} ${mine ? "bg-on-cobalt/10" : "bg-ink/5"}`}
           style={single ? { aspectRatio: String(ratio), width: "min(320px, 62vw)" } : { width: "min(320px, 62vw)" }}>
        {shown.map((src, i) => (
          <button key={i} type="button" onClick={() => items.length && setOpen(i)}
                  className={`relative block overflow-hidden ${single ? "h-full" : "aspect-square"} ${shown.length === 3 && i === 0 ? "row-span-2 h-full" : ""}`}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={src} alt="" loading="lazy" className="h-full w-full object-cover transition-transform duration-[var(--d-slow)] hover:scale-[1.03]" />
            {i === shown.length - 1 && extra > 0 && (
              <span className="absolute inset-0 flex items-center justify-center bg-night/55 text-2xl font-bold text-white">+{extra}</span>
            )}
          </button>
        ))}
      </div>
      {open !== null && <Viewer srcs={full} start={open} onClose={() => setOpen(null)} />}
    </>
  );
}

function Viewer({ srcs, start, onClose }: { srcs: string[]; start: number; onClose(): void }) {
  const t = useTranslations("inbox");
  const [i, setI] = useState(start);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      if (e.key === "ArrowRight") setI((n) => Math.min(n + 1, srcs.length - 1));
      if (e.key === "ArrowLeft") setI((n) => Math.max(n - 1, 0));
    };
    document.addEventListener("keydown", key);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.removeEventListener("keydown", key); document.body.style.overflow = prev; };
  }, [onClose, srcs.length]);
  return (
    <div role="dialog" aria-modal className="fixed inset-0 z-[80] flex items-center justify-center bg-night/90 p-4 animate-[fade-in_160ms_ease-out]" onClick={onClose}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={srcs[i]} alt="" className="max-h-full max-w-full rounded-lg object-contain" onClick={(e) => e.stopPropagation()} />
      <button type="button" onClick={onClose} aria-label={t("close")} className="absolute end-4 top-4 rounded-full bg-white/10 p-2 text-white hover:bg-white/20"><X size={22} /></button>
      <a href={srcs[i]} download target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()} aria-label={t("download")}
         className="absolute end-16 top-4 rounded-full bg-white/10 p-2 text-white hover:bg-white/20"><Download size={22} /></a>
      {srcs.length > 1 && <span className="absolute bottom-5 rounded-full bg-white/10 px-3 py-1 text-sm text-white tabular">{i + 1} / {srcs.length}</span>}
    </div>
  );
}

/** Voice note: play/pause, a scrubbable bar, elapsed / total time. Bars are drawn from the message id so they
 * stay the same on every render and device. */
export function VoiceNote({ src, durationMs, seed, mine }: { src: string | null; durationMs: number | null; seed: string; mine: boolean }) {
  const t = useTranslations("inbox");
  const audio = useRef<HTMLAudioElement>(null);
  const [playing, setPlaying] = useState(false);
  const [pos, setPos] = useState(0);
  const [dur, setDur] = useState((durationMs ?? 0) / 1000);
  const bars = useBars(seed, 32);
  const progress = dur ? pos / dur : 0;

  const toggle = () => {
    const a = audio.current;
    if (!a) return;
    if (a.paused) void a.play(); else a.pause();
  };
  const seek = (e: MouseEvent<HTMLDivElement>) => {
    const a = audio.current;
    if (!a || !dur) return;
    const r = e.currentTarget.getBoundingClientRect();
    const x = (e.clientX - r.left) / r.width;
    a.currentTime = Math.max(0, Math.min(1, document.dir === "rtl" ? 1 - x : x)) * dur;
  };
  const tone = mine ? "bg-on-cobalt" : "bg-cobalt";
  return (
    <div className="flex w-[min(260px,60vw)] items-center gap-2.5 py-0.5">
      <button type="button" onClick={toggle} disabled={!src} aria-label={playing ? t("pause") : t("play")}
              className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-full ${mine ? "bg-on-cobalt/15 text-on-cobalt" : "bg-cobalt text-on-cobalt"}`}>
        {playing ? <Pause size={18} /> : <Play size={18} className="ms-0.5 rtl:-scale-x-100" />}
      </button>
      <div className="min-w-0 flex-1">
        <div className="flex h-7 cursor-pointer items-center gap-[2px]" onClick={seek} role="slider" aria-label={t("voiceNote")}
             aria-valuemin={0} aria-valuemax={Math.round(dur)} aria-valuenow={Math.round(pos)}>
          {bars.map((h, i) => (
            <span key={i} className={`w-[3px] flex-1 rounded-full transition-opacity ${tone} ${i / bars.length <= progress ? "opacity-100" : "opacity-35"}`}
                  style={{ height: `${h}%` }} />
          ))}
        </div>
        <span className={`text-[11px] tabular ${mine ? "text-on-cobalt/75" : "text-ink-faint"}`}>{clockOf(playing || pos ? pos : dur)}</span>
      </div>
      {src && (
        <audio ref={audio} src={src} preload="metadata" onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)}
               onEnded={() => { setPlaying(false); setPos(0); }} onTimeUpdate={(e) => setPos(e.currentTarget.currentTime)}
               onLoadedMetadata={(e) => Number.isFinite(e.currentTarget.duration) && setDur(e.currentTarget.duration)} />
      )}
    </div>
  );
}

function useBars(seed: string, n: number): number[] {
  const out: number[] = [];
  let h = 2166136261;
  for (let i = 0; i < seed.length; i++) h = Math.imul(h ^ seed.charCodeAt(i), 16777619);
  for (let i = 0; i < n; i++) {
    h = Math.imul(h ^ (h >>> 13), 1274126177);
    const v = ((h >>> 0) % 1000) / 1000;
    const envelope = Math.sin((Math.PI * (i + 1)) / (n + 1));
    out.push(22 + Math.round((0.35 + 0.65 * v) * envelope * 78));
  }
  return out;
}

export function clockOf(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

export function DocumentCard({ a, name, mine }: { a: Attachment; name: string | null; mine: boolean }) {
  const t = useTranslations("inbox");
  const ext = (a.mime_type.split("/").pop() ?? "").replace(/.*(sheet|excel).*/, "xlsx").replace(/.*word.*/, "docx").replace("plain", "txt").toUpperCase();
  return (
    <a href={a.url ?? undefined} target="_blank" rel="noreferrer" download
       className={`flex w-[min(280px,62vw)] items-center gap-3 rounded-xl p-2.5 ${mine ? "bg-on-cobalt/12 hover:bg-on-cobalt/20" : "bg-ink/[0.05] hover:bg-ink/[0.08]"}`}>
      <span className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-lg ${mine ? "bg-on-cobalt/15" : "bg-cobalt-tint text-cobalt"}`}><FileText size={20} /></span>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm font-semibold">{name ?? t("document")}</span>
        <span className={`text-xs ${mine ? "text-on-cobalt/75" : "text-ink-faint"}`}>{ext} · {fileSize(a.bytes)}</span>
      </span>
      <Download size={17} className="shrink-0 opacity-70" />
    </a>
  );
}

export function fileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function LocationCard({ lat, lng, label, mine }: { lat: number; lng: number; label?: string; mine: boolean }) {
  const t = useTranslations("inbox");
  const href = `https://www.openstreetmap.org/?mlat=${lat}&mlon=${lng}#map=17/${lat}/${lng}`;
  return (
    <a href={href} target="_blank" rel="noreferrer"
       className={`flex w-[min(280px,62vw)] items-center gap-3 rounded-xl p-2.5 ${mine ? "bg-on-cobalt/12 hover:bg-on-cobalt/20" : "bg-ink/[0.05] hover:bg-ink/[0.08]"}`}>
      <span className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-lg ${mine ? "bg-on-cobalt/15" : "bg-danger/10 text-danger"}`}><MapPin size={20} /></span>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm font-semibold">{label || t("sharedLocation")}</span>
        <span className={`text-xs tabular ${mine ? "text-on-cobalt/75" : "text-ink-faint"}`} dir="ltr">{lat.toFixed(5)}, {lng.toFixed(5)}</span>
      </span>
    </a>
  );
}

/** What a bubble holds besides text. */
export function MessageMedia({ m, mine }: { m: Message; mine: boolean }) {
  const files = m.attachments ?? [];
  if (m.kind === "image") return <PhotoGrid items={files.filter((f) => f.kind === "image")} localPreview={m.localPreview} mine={mine} />;
  if (m.kind === "voice") {
    const a = files[0];
    return <VoiceNote src={a?.url ?? m.localPreview ?? null} durationMs={a?.duration_ms ?? (m.payload?.duration_ms as number | undefined) ?? null} seed={m.id} mine={mine} />;
  }
  if (m.kind === "document") {
    return <div className="space-y-1.5">{files.map((a) => <DocumentCard key={a.id} a={a} name={(m.payload?.file_name as string | undefined) ?? null} mine={mine} />)}</div>;
  }
  if (m.kind === "location" && typeof m.payload?.lat === "number" && typeof m.payload?.lng === "number") {
    return <LocationCard lat={m.payload.lat} lng={m.payload.lng} label={m.payload.label as string | undefined} mine={mine} />;
  }
  return null;
}

/** The listing this conversation is about, pinned under the header: photo, title, price, status. */
export function ListingBar({ listing, locale }: { listing: ThreadListing; locale: string }) {
  const t = useTranslations("inbox");
  const tp = useTranslations("period");
  const cover = typeof listing.cover === "string" ? mediaUrl(listing.cover)
    : listing.cover ? mediaUrl(listing.cover.url ?? listing.cover.key ?? null) : null;
  const price = listing.price_amount !== null && listing.price_currency
    ? formatMoney({ amount: listing.price_amount, currency: listing.price_currency }, locale) : null;
  const active = listing.status === "active";
  return (
    <Link href={`/l/${listing.public_code}`} className="flex items-center gap-3 border-b border-line bg-surface/70 px-3 py-2 backdrop-blur-md hover:bg-surface sm:px-4">
      <span className="h-11 w-14 shrink-0 overflow-hidden rounded-lg bg-ink/5">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        {cover && <img src={cover} alt="" className="h-full w-full object-cover" />}
      </span>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm font-semibold">{listing.title}</span>
        <span className="flex items-center gap-2 text-sm">
          {price && <span className="font-bold tabular">{price}{listing.price_period && listing.price_period !== "once" ? <span className="font-normal text-ink-soft"> {tp(listing.price_period)}</span> : null}</span>}
          {!active && <span className="rounded-full bg-ink/5 px-2 text-xs font-semibold text-ink-soft">{t.has(`listingStatus.${listing.status}`) ? t(`listingStatus.${listing.status}`) : listing.status}</span>}
        </span>
      </span>
      <span className="hidden text-sm font-semibold text-cobalt sm:inline">{t("viewListing")}</span>
    </Link>
  );
}
