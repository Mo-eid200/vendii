"use client";

import { useQuery } from "@tanstack/react-query";
import { ImagePlus, Loader2, Lock, RotateCcw, Sparkles, Star, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { Link } from "@/i18n/routing";
import { api, getActingAccount } from "@/lib/api";

export interface UploadedPhoto {
  assetId: string;
  previewUrl: string;
  status: "uploading" | "done" | "failed";
  file?: File;
}

export interface PhotoAllowance {
  limit: number; max: number; plan: string;
  /** One short video per listing on every plan (owner dashboard: listing.max_videos, listing.video_max_seconds). */
  videos?: number; video_seconds?: number; video_max_bytes?: number;
}

async function sha256Hex(file: File): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

/** How many photos the publishing account's plan allows on one listing (free plans: 8), and the video limits. */
export function usePhotoAllowance() {
  return useQuery({
    queryKey: ["photo-allowance", getActingAccount()],
    queryFn: () => api<PhotoAllowance>("/v1/me/photo-allowance"),
    staleTime: 60_000,
  });
}

/** One listing photo: browser → presigned PUT straight to object storage → tell the API it's there.
 *  The API never sees the bytes; the normal checks (EXIF strip, duplicates, reused photos) run after. */
export async function uploadListingPhoto(file: File): Promise<UploadedPhoto> {
  const previewUrl = URL.createObjectURL(file);
  try {
    const init = await api<{ asset_id: string; upload_url: string; headers: Record<string, string> }>("/v1/media/uploads", {
      method: "POST",
      body: { kind: "image", purpose: "listing", mime_type: file.type || "image/jpeg", bytes: file.size, sha256: await sha256Hex(file) },
    });
    const put = await fetch(init.upload_url, { method: "PUT", headers: init.headers, body: file });
    if (!put.ok) throw new Error(`upload ${put.status}`);
    await api(`/v1/media/${init.asset_id}/complete`, { method: "POST" });
    return { assetId: init.asset_id, previewUrl, status: "done" };
  } catch {
    return { assetId: `failed-${crypto.randomUUID()}`, previewUrl, status: "failed", file };
  }
}

/** Browser → presigned PUT straight to object storage → tell the API it's there. The API never sees the bytes. */
export function PhotoUploader({ photos, onChange, cover, onCover, fixedLimit }: {
  photos: UploadedPhoto[]; onChange(p: UploadedPhoto[]): void; cover: string | null; onCover?(id: string): void;
  /** A set number of photos (e.g. a project page), instead of the listing allowance of the account's plan. */
  fixedLimit?: number;
}) {
  const t = useTranslations("sell");
  const [busy, setBusy] = useState(0);
  const [skipped, setSkipped] = useState(0);
  const allowance = usePhotoAllowance();
  const limit = fixedLimit ?? allowance.data?.limit ?? 8;
  const max = fixedLimit ?? allowance.data?.max ?? limit;
  const kept = photos.filter((p) => p.status !== "failed").length;
  const full = kept >= limit;

  const upload = uploadListingPhoto;

  async function onFiles(list: FileList | null) {
    const images = [...(list ?? [])].filter((f) => f.type.startsWith("image/") || /\.(heic|heif)$/i.test(f.name));
    const room = Math.max(0, limit - kept);
    const files = images.slice(0, room);
    setSkipped(images.length - files.length);
    if (!files.length) return;
    setBusy((n) => n + files.length);
    let current = photos;
    // Three at a time: fast on good connections, gentle on mobile data.
    for (let i = 0; i < files.length; i += 3) {
      const done = await Promise.all(files.slice(i, i + 3).map(upload));
      current = [...current, ...done];
      onChange(current);
      setBusy((n) => n - done.length);
    }
  }

  async function retry(p: UploadedPhoto) {
    if (!p.file) return;
    setBusy((n) => n + 1);
    const again = await upload(p.file);
    onChange(photos.map((x) => (x.assetId === p.assetId ? again : x)));
    setBusy((n) => n - 1);
  }

  function remove(p: UploadedPhoto) {
    onChange(photos.filter((x) => x.assetId !== p.assetId));
    setSkipped(0);
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <p className="text-ink-soft">{t("photoHint")}</p>
        <span className={`rounded-full px-3 py-1 font-semibold tabular-nums ${full ? "bg-signal-tint text-ink" : "bg-line text-ink-soft"}`}
              aria-live="polite">
          {t("photoCount", { n: kept, limit })}
        </span>
      </div>

      <div className="grid grid-cols-3 gap-2 sm:grid-cols-5">
        {photos.map((p) => (
          <div key={p.assetId} className={`group relative aspect-square overflow-hidden rounded-xl border-2 ${cover === p.assetId ? "border-brand" : "border-transparent"}`}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={p.previewUrl} alt="" className={`h-full w-full object-cover ${p.status === "failed" ? "opacity-30" : ""}`} />
            {p.status === "done" && onCover && (
              <button type="button" onClick={() => onCover(p.assetId)} aria-label={t("cover")} aria-pressed={cover === p.assetId}
                      className="absolute start-1.5 top-1.5 rounded-full bg-white/90 p-1.5">
                <Star size={14} fill={cover === p.assetId ? "currentColor" : "none"} />
              </button>
            )}
            {cover === p.assetId && (
              <span className="absolute inset-x-0 bottom-0 bg-brand/90 py-0.5 text-center text-[11px] font-semibold text-white">{t("cover")}</span>
            )}
            {p.status === "failed" && (
              <button type="button" onClick={() => void retry(p)} disabled={!p.file}
                      className="absolute inset-0 m-auto flex h-10 w-fit items-center gap-1.5 rounded-full bg-surface px-3 text-xs font-semibold shadow">
                <RotateCcw size={14} /> {t("retry")}
              </button>
            )}
            <button type="button" aria-label={t("removePhoto")} onClick={() => remove(p)}
                    className="absolute end-1.5 top-1.5 rounded-full bg-white/90 p-1.5"><X size={14} /></button>
          </div>
        ))}
        {!full ? (
          <label className="flex aspect-square cursor-pointer flex-col items-center justify-center gap-1 rounded-xl border-2 border-dashed border-line text-center text-sm text-ink-soft hover:border-brand">
            {busy > 0 ? <Loader2 size={22} className="animate-spin" /> : <ImagePlus size={22} />}
            {busy > 0 ? t("uploading") : t("addPhotos")}
            <input type="file" accept="image/jpeg,image/png,image/webp,image/heic,image/heif,.heic,.heif" multiple className="sr-only"
                   onChange={(e) => { void onFiles(e.target.files); e.target.value = ""; }} />
          </label>
        ) : limit < max ? (
          <Link href="/account/plan"
                className="flex aspect-square flex-col items-center justify-center gap-1 rounded-xl border-2 border-dashed border-cobalt/40 bg-cobalt-tint/40 p-2 text-center text-[13px] font-semibold text-cobalt hover:border-cobalt">
            <Lock size={20} /> {t("morePhotos")}
          </Link>
        ) : null}
      </div>

      {(full || skipped > 0) && limit < max && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-[var(--radius-control)] bg-cobalt-tint/50 px-4 py-3 text-sm" role="status">
          <span className="flex items-center gap-2">
            <Sparkles size={16} className="shrink-0 text-cobalt" />
            {skipped > 0 ? t("photosSkipped", { n: skipped, limit }) : t("photoLimitReached", { limit })}
          </span>
          <Link href="/account/plan" className="btn-primary h-9 px-4 text-sm">{t("upgradeForPhotos")}</Link>
        </div>
      )}
    </div>
  );
}
